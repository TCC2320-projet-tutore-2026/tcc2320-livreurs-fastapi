"""Lieux, rues et signalements pour l'application Flutter (SS4, SS5, SS6)."""

import uuid
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import AwareDatetime
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.base import SessionBase
from app.carte import points_a_exclure
from app.enumerations import (
    JOURS,
    EtatRoute,
    JourSemaine,
    StatutSignalement,
    TypeEngin,
    TypeSignalement,
)
from app.erreurs import ErreurApi, reponses_erreur
from app.geographie import (
    Position,
    distance_au_trace_m,
    distance_m,
    refuser_hors_de_lome,
)
from app.lieux import RESULTATS_MAX, chercher_lieux
from app.modeles import LieuRepere, Parametres, Route, Signalement
from app.routes.rues import trouver_la_rue
from app.schemas import Latitude, Longitude
from app.securite import LivreurConnecte, LivreurLocalise
from app.v1.schemas import (
    TYPES,
    TYPES_RECUS,
    Engin,
    Ligne,
    Plage,
    PositionLue,
    Probleme,
    SchemaV1,
    code_engin,
    trace_de,
)
from app.validation import (
    Sujet,
    en_minutes,
    enregistrer_signalement,
    est_connu,
    lire_les_signalements,
    praticables_depuis_validation,
    sujet_embouteillage,
    sujets,
)

# Plus large que le doigt : la position peut être celle du livreur, dans une cour.
RAYON_RUE_M = 150
RAYON_SIGNALEES_M = 3000
RUES_PROCHES_MAX = 5
# Au-delà, le quartier le plus proche n'est plus celui de la rue.
RAYON_QUARTIER_M = 2000
SANS_NOM = "Rue sans nom"
# Heures du graphique de l'application.
HEURES = range(6, 22)

routeur = APIRouter(tags=["Application Flutter : rues"])


class Lieu(SchemaV1):
    id: uuid.UUID
    nom: str
    quartier: str
    lat: float
    lng: float
    distance_km: float | None


class EtatRue(SchemaV1):
    type: Probleme
    statut: Literal["en_attente", "pris_en_compte"]
    confirmations: int
    seuil: int
    engin: Engin | None = None


class Rue(SchemaV1):
    id: uuid.UUID
    nom: str
    quartier: str
    geometrie: Ligne
    etats: list[EtatRue]
    interdictions: list[Engin]
    probabilites_embouteillage: list[float]
    plages_embouteillage: list[Plage]
    nb_signalements: int


class NouveauSignalement(SchemaV1):
    type: Probleme
    rue_id: uuid.UUID
    engin: Engin | None = None
    position: PositionLue
    horodatage: AwareDatetime | None = None


class Decompte(SchemaV1):
    confirmations: int
    seuil: int


def _maintenant() -> datetime:
    return datetime.now(UTC)


class Quartiers:
    """Les quartiers nommés d'OpenStreetMap, lus une fois par demande."""

    def __init__(self, session: Session) -> None:
        lieux = session.execute(
            select(LieuRepere.nom, LieuRepere.latitude, LieuRepere.longitude).where(
                LieuRepere.categorie == "Quartier", LieuRepere.nom_recherche != "lome"
            )
        )
        self._lieux = [(nom, (latitude, longitude)) for nom, latitude, longitude in lieux]

    def de(self, position: Position) -> str:
        nom, ecart = min(
            ((nom, distance_m(position, lieu)) for nom, lieu in self._lieux),
            key=lambda trouve: trouve[1],
            default=("", 0),
        )
        return nom if ecart <= RAYON_QUARTIER_M else ""


def milieu(route: Route) -> Position:
    points = points_a_exclure(route.trace_geo_json)
    return points[len(points) // 2]


def plages_du_jour(route: Route, jour: JourSemaine) -> list[Plage]:
    """Les tranches qui se suivent ne font qu'une plage."""
    plages: list[Plage] = []
    for debut, fin in sorted(en_minutes(p) for p in route.plages if p.jour == jour):
        if plages and plages[-1].fin >= debut / 60:
            plages[-1].fin = max(plages[-1].fin, fin / 60)
        else:
            plages.append(Plage(debut=debut / 60, fin=fin / 60))
    return plages


class _Dossier:
    """Une rue et ce que les livreurs en ont dit."""

    def __init__(self, session: Session, route: Route, parametres: Parametres) -> None:
        self.route = route
        self.parametres = parametres
        self.tranche = parametres.tranche_horaire_min
        self.tous, self.suspendus = lire_les_signalements(session, route)

    def _sur(self, sujet: Sujet) -> list[Signalement]:
        return [
            s
            for s in self.tous
            if s.livreur_id not in self.suspendus and sujet in sujets(s, self.tranche)
        ]

    def en_attente(self, sujet: Sujet) -> int:
        """Livreurs différents dont le signalement attend d'autres confirmations."""
        return len(
            {
                s.livreur_id
                for s in self._sur(sujet)
                if s.type == sujet.type and s.statut == StatutSignalement.EN_ATTENTE
            }
        )

    def praticables(self, sujet: Sujet) -> int:
        votes = self._sur(sujet)
        problemes = [s for s in votes if s.type == sujet.type]
        return len(praticables_depuis_validation(problemes, votes))

    def etats(self, maintenant: datetime) -> list[EtatRue]:
        etats = []
        for sujet in self._sujets(maintenant):
            seuil = self.parametres.seuil_validation
            connu = est_connu(self.route, sujet)
            nombre = seuil if connu else self.en_attente(sujet)
            if nombre:
                etats.append(
                    EtatRue(
                        type=TYPES[sujet.type],
                        statut="pris_en_compte" if connu else "en_attente",
                        confirmations=min(nombre, seuil),
                        seuil=seuil,
                        engin=code_engin(sujet.engin) if sujet.engin else None,
                    )
                )
        praticables = max(
            (
                self.praticables(sujet)
                for sujet in self._sujets(maintenant)
                if est_connu(self.route, sujet)
            ),
            default=0,
        )
        if praticables:
            etats.append(
                EtatRue(
                    type="praticable",
                    statut="en_attente",
                    confirmations=praticables,
                    seuil=self.parametres.seuil_reintegration,
                )
            )
        return etats

    def _sujets(self, maintenant: datetime) -> list[Sujet]:
        """Un seul embouteillage : le retenu du jour, sinon le plus signalé."""
        creneaux = self.creneaux(maintenant)
        bouchon = max(
            creneaux, key=lambda s: (est_connu(self.route, s), self.en_attente(s))
        )
        return [
            bouchon,
            Sujet(TypeSignalement.ROUTE_DEGRADEE),
            *(Sujet(TypeSignalement.VOIE_INTERDITE, engin=e) for e in TypeEngin),
        ]

    def creneaux(self, maintenant: datetime) -> list[Sujet]:
        minuit = maintenant.astimezone(UTC).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        return [
            sujet_embouteillage(minuit + timedelta(minutes=debut), self.tranche)
            for debut in range(0, 24 * 60, self.tranche)
        ]

    def probabilites(self, maintenant: datetime) -> list[float]:
        """Part des confirmations déjà reçues, heure par heure : 1 si c'est validé."""
        seuil = self.parametres.seuil_validation
        creneaux = [
            (s, 1 if est_connu(self.route, s) else min(1, self.en_attente(s) / seuil))
            for s in self.creneaux(maintenant)
        ]
        valeurs = [
            round(
                max(p for s, p in creneaux if s.debut < (h + 1) * 60 and h * 60 < s.fin),
                2,
            )
            for h in HEURES
        ]
        return valeurs if any(valeurs) else []


def _decrire(
    session: Session, route: Route, quartiers: Quartiers, parametres: Parametres
) -> Rue:
    maintenant = _maintenant()
    jour = JOURS[maintenant.weekday()]
    dossier = _Dossier(session, route, parametres)
    interdictions: list[Engin] = []
    if route.interdite_moto:
        interdictions.append("moto")
    if route.interdite_voiture:
        interdictions.append("voiture")
    return Rue(
        id=route.id,
        nom=route.nom_voie or SANS_NOM,
        quartier=quartiers.de(milieu(route)),
        geometrie=trace_de(route.trace_geo_json),
        etats=dossier.etats(maintenant),
        interdictions=interdictions,
        probabilites_embouteillage=dossier.probabilites(maintenant),
        plages_embouteillage=plages_du_jour(route, jour),
        nb_signalements=sum(
            s.type == TypeSignalement.EMBOUTEILLAGE
            and JOURS[s.horodatage.astimezone(UTC).weekday()] == jour
            and s.statut in (StatutSignalement.EN_ATTENTE, StatutSignalement.VALIDE)
            for s in dossier.tous
        ),
    )


@routeur.get("/lieux", responses=reponses_erreur(401, 403))
def chercher_un_lieu(
    _: LivreurConnecte,
    session: SessionBase,
    q: Annotated[str, Query(max_length=100)] = "",
    lat: Latitude | None = None,
    lng: Longitude | None = None,
) -> list[Lieu]:
    """Dix lieux au plus : les plus ressemblants, ou les plus proches sans recherche."""
    autour = None if lat is None or lng is None else (lat, lng)
    if q.strip():
        lieux: Iterable[LieuRepere] = chercher_lieux(session, q)
    elif autour:
        lieux = _lieux_proches(session, autour)
    else:
        return []
    quartiers = Quartiers(session)
    return [
        Lieu(
            id=lieu.id,
            nom=lieu.nom,
            quartier=quartiers.de((lieu.latitude, lieu.longitude)),
            lat=lieu.latitude,
            lng=lieu.longitude,
            distance_km=autour
            and round(distance_m(autour, (lieu.latitude, lieu.longitude)) / 1000, 2),
        )
        for lieu in lieux
    ]


def _lieux_proches(session: Session, autour: Position) -> Sequence[LieuRepere]:
    latitude, longitude = autour
    est = (LieuRepere.longitude - longitude) * func.cos(func.radians(latitude))
    nord = LieuRepere.latitude - latitude
    return session.scalars(
        select(LieuRepere)
        .order_by(est * est + nord * nord, LieuRepere.id)
        .limit(RESULTATS_MAX)
    ).all()


@routeur.get("/rues/proches", responses=reponses_erreur(401, 403, 404, 503))
def trouver_les_rues_proches(
    livreur: LivreurLocalise, session: SessionBase, lat: Latitude, lng: Longitude
) -> list[Rue]:
    """D'abord la rue à cet endroit, puis les rues signalées les plus proches."""
    position = (lat, lng)
    refuser_hors_de_lome(position)
    ici = trouver_la_rue(session, position, livreur.engin, RAYON_RUE_M)
    signalees = session.scalars(
        select(Route).where(
            Route.id != ici.id,
            or_(
                Route.etat == EtatRoute.DEGRADEE,
                Route.interdite_moto,
                Route.interdite_voiture,
                Route.plages.any(),
            ),
        )
    )
    ecarts = sorted(
        (
            (distance_au_trace_m(position, route.trace_geo_json), route)
            for route in signalees
        ),
        key=lambda ecart: ecart[0],
    )
    proches = [route for ecart, route in ecarts if ecart <= RAYON_SIGNALEES_M]
    quartiers = Quartiers(session)
    parametres = session.get_one(Parametres, 1)
    return [
        _decrire(session, route, quartiers, parametres)
        for route in [ici, *proches[: RUES_PROCHES_MAX - 1]]
    ]


@routeur.get("/rues/{rue_id}", responses=reponses_erreur(401, 403, 404))
def consulter_une_rue(rue_id: uuid.UUID, _: LivreurConnecte, session: SessionBase) -> Rue:
    route = session.get(Route, rue_id)
    if route is None:
        raise ErreurApi(404, "route_introuvable", "Cette rue n'existe pas.")
    return _decrire(session, route, Quartiers(session), session.get_one(Parametres, 1))


@routeur.post("/signalements", status_code=201, responses=reponses_erreur(401, 403, 404))
def signaler(
    donnees: NouveauSignalement,
    livreur: LivreurLocalise,
    session: SessionBase,
) -> Decompte:
    """Peut être renvoyé sans risque : le même signalement n'est compté qu'une fois."""
    refuser_hors_de_lome(donnees.position.position)
    if donnees.engin and donnees.type != "interdite":
        raise ErreurApi(
            422, "donnees_invalides", "L'engin ne se précise que pour une voie interdite."
        )
    route = session.scalar(
        select(Route).where(Route.id == donnees.rue_id).with_for_update()
    )
    if route is None:
        raise ErreurApi(404, "route_introuvable", "Cette rue n'existe pas.")
    type_ = TYPES_RECUS[donnees.type]
    engin = None
    if donnees.type in ("interdite", "praticable"):
        engin = TypeEngin(donnees.engin.upper()) if donnees.engin else livreur.engin
    parametres = session.get_one(Parametres, 1)
    maintenant = _maintenant()
    connus = _problemes_connus(
        route, engin or livreur.engin, maintenant, parametres.tranche_horaire_min
    )
    signalement = enregistrer_signalement(
        session, livreur, route, type_, engin, donnees.position.position, maintenant
    )
    decompte = _compter(session, route, signalement, connus, parametres)
    session.commit()
    return decompte


def _problemes_connus(
    route: Route, engin: TypeEngin, instant: datetime, tranche_min: int
) -> list[Sujet]:
    """Ce que « praticable » peut lever à cet instant."""
    possibles = [
        Sujet(TypeSignalement.ROUTE_DEGRADEE),
        Sujet(TypeSignalement.VOIE_INTERDITE, engin=engin),
        sujet_embouteillage(instant, tranche_min),
    ]
    return [sujet for sujet in possibles if est_connu(route, sujet)]


def _compter(
    session: Session,
    route: Route,
    signalement: Signalement,
    connus: list[Sujet],
    parametres: Parametres,
) -> Decompte:
    """Où en est le problème, ou sa réparation, après ce signalement."""
    praticable = signalement.type == TypeSignalement.ROUTE_PRATICABLE
    seuil = (
        parametres.seuil_reintegration
        if praticable and connus
        else parametres.seuil_validation
    )
    if signalement.statut == StatutSignalement.VALIDE:
        return Decompte(confirmations=seuil, seuil=seuil)
    dossier = _Dossier(session, route, parametres)
    if praticable:
        nombre = max((dossier.praticables(sujet) for sujet in connus), default=1)
    else:
        (sujet,) = sujets(signalement, parametres.tranche_horaire_min)
        nombre = dossier.en_attente(sujet)
    return Decompte(confirmations=min(nombre, seuil), seuil=seuil)
