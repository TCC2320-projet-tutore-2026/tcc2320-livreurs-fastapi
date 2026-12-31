"""Tournées pour l'application Flutter : créées, calculées et terminées d'un bloc (SS2, SS7)."""

import math
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import AwareDatetime, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.base import SessionBase
from app.enumerations import (
    AccesPoint,
    EtatRoute,
    StatutLivraison,
    StatutTournee,
    TypeEngin,
    priorite_de,
)
from app.erreurs import ErreurApi, reponses_erreur
from app.geographie import Position, refuser_hors_de_lome
from app.modeles import Livreur, PointLivraison, Route, Signalement, Tournee
from app.moteur import Arret, Resultat, calculer, lire_terrain
from app.schemas import Texte, TexteFacultatif
from app.securite import LivreurConnecte, LivreurLocalise
from app.tournees import (
    POINTS_A_LIVRER_MAX,
    arrets_restants,
    enregistrer_l_itineraire,
    point_de,
    ranger_les_points,
    refuser_si_archivee,
    tournee_du_livreur,
)
from app.v1.rues import SANS_NOM
from app.v1.schemas import (
    Ligne,
    Page,
    Point,
    PositionLue,
    Probleme,
    SchemaV1,
    en_ligne,
    trace_de,
)

# Une route écartée se montre si elle passe à moins d'une ou deux cases du chemin.
CASE_DEG = 0.003
# Un colis ajouté deux fois en si peu de temps est une demande renvoyée.
DELAI_REPETITION = timedelta(minutes=2)
LIEU_EFFACE = "Lieu effacé"
NOTE_EMBOUTEILLAGE = "embouteillage probable traversé, plus rapide que le détour"

routeur = APIRouter(prefix="/tournees", tags=["Application Flutter : tournées"])

StatutArret = Literal["a_livrer", "livre", "client_absent"]


class Colis(Point):
    libelle: Annotated[Texte, Field(max_length=200)]
    quartier: Annotated[str, Field(max_length=100)] = ""
    description: Annotated[TexteFacultatif, Field(max_length=200)] = ""
    urgence: Annotated[int, Field(ge=1, le=5)]


class NouvelleTournee(SchemaV1):
    depart: PositionLue
    colis: Annotated[list[Colis], Field(max_length=200)]


class Recalcul(SchemaV1):
    cause: Literal["ecart", "ajout", "retrait"]
    position: PositionLue
    colis_ajoute: Colis | None = None
    arret_retire: uuid.UUID | None = None


class Marquage(SchemaV1):
    statut: StatutArret


class Fin(SchemaV1):
    """Ce que le téléphone a mesuré, jamais la suite des positions."""

    distance_km: Annotated[float, Field(ge=0, le=1000, allow_inf_nan=False)] | None = None
    fin: AwareDatetime | None = Field(
        default=None, description="Heure de la dernière livraison, si le réseau manquait"
    )


class ArretPrevu(SchemaV1):
    id: uuid.UUID
    rang: int
    libelle: str
    quartier: str
    description: str = Field(description="Ce que le livreur a noté du colis, ou vide")
    lat: float
    lng: float
    urgence: int
    statut: StatutArret
    distance_km: float = Field(description="Depuis l'arrêt précédent")


class RouteEcartee(SchemaV1):
    nom: str
    motif: str
    type: Probleme
    geometrie: Ligne


class Embouteillage(SchemaV1):
    nom: str
    note: str
    geometrie: Ligne


class TourneeDecrite(SchemaV1):
    id: uuid.UUID
    statut: Literal["en_cours", "terminee"]
    depart: Point
    arrets: list[ArretPrevu]
    distance_km: float
    duree_min: int
    geometrie: Ligne
    routes_ecartees: list[RouteEcartee]
    embouteillages_traverses: list[Embouteillage]
    debut: datetime
    fin: datetime | None
    signalements_envoyes: int


# --- Lecture


def _decrire(
    session: Session, tournee: Tournee, *, resume: bool = False
) -> TourneeDecrite:
    """Avec `resume`, sans le chemin : une page d'historique reste légère."""
    terminee = tournee.statut == StatutTournee.ARCHIVEE
    itineraire = tournee.itineraire
    # Les étapes d'une ancienne tournée n'ont plus de tracé.
    etapes = [
        etape
        for etape in (itineraire.trace_geo_json["features"] if itineraire else [])
        if etape["geometry"]
    ]
    chemin = en_ligne([etape["geometry"]["coordinates"] for etape in etapes])
    points = sorted(
        tournee.points,
        key=lambda p: (p.rang_passage is None, p.rang_passage or 0, p.ajoute_le),
    )
    arrets = [_arret(rang, point) for rang, point in enumerate(points, start=1)]
    if chemin.coordinates:
        longitude, latitude = chemin.coordinates[0]
        depart = Point(lat=latitude, lng=longitude)
    else:
        depart = (
            Point(lat=arrets[0].lat, lng=arrets[0].lng) if arrets else Point(lat=0, lng=0)
        )

    if terminee:
        fin = tournee.date_fin or tournee.date_creation
        duree = max(1, round((fin - tournee.date_creation).total_seconds() / 60))
        distance = tournee.distance_parcourue_km or 0
    else:
        duree = itineraire.duree_min if itineraire else 0
        distance = itineraire.distance_km if itineraire else 0
    return TourneeDecrite(
        id=tournee.id,
        statut="terminee" if terminee else "en_cours",
        depart=depart,
        arrets=arrets,
        distance_km=round(distance, 2),
        duree_min=duree,
        geometrie=Ligne() if resume else chemin,
        routes_ecartees=[]
        if resume or terminee
        else _acces_difficiles(tournee) + _routes_ecartees(session, tournee, chemin),
        embouteillages_traverses=[] if resume else _embouteillages(etapes),
        debut=tournee.date_creation,
        fin=tournee.date_fin,
        signalements_envoyes=session.scalar(
            select(func.count()).where(
                Signalement.livreur_id == tournee.livreur_id,
                Signalement.horodatage >= tournee.date_creation,
                Signalement.horodatage <= (tournee.date_fin or datetime.now(UTC)),
            )
        )
        or 0,
    )


def _arret(rang: int, point: PointLivraison) -> ArretPrevu:
    statuts: dict[StatutLivraison, StatutArret] = {
        StatutLivraison.A_LIVRER: "a_livrer",
        StatutLivraison.LIVRE: "livre",
        StatutLivraison.CLIENT_ABSENT: "client_absent",
    }
    return ArretPrevu(
        id=point.id,
        rang=rang,
        # Après douze mois, l'application doit encore pouvoir lire la tournée.
        libelle=point.libelle_repere or LIEU_EFFACE,
        quartier=point.quartier or "",
        description=point.description or "",
        lat=point.latitude or 0,
        lng=point.longitude or 0,
        urgence=point.urgence,
        statut=statuts[point.statut],
        distance_km=round(point.distance_km or 0, 2),
    )


def _motif_interdiction(engin: TypeEngin) -> str:
    return "interdit aux motos" if engin == TypeEngin.MOTO else "interdit aux voitures"


def _acces_difficiles(tournee: Tournee) -> list[RouteEcartee]:
    """L'application n'a pas d'avertissement par arrêt : il passe par cette liste."""
    interdit = _motif_interdiction(tournee.engin)
    return [
        RouteEcartee(
            nom=point.libelle_repere or LIEU_EFFACE,
            motif=f"inaccessible : seul accès {interdit}"
            if point.acces == AccesPoint.INACCESSIBLE
            else "accès seulement par une route dégradée",
            type="interdite" if point.acces == AccesPoint.INACCESSIBLE else "degradee",
            geometrie=Ligne(),
        )
        for point in tournee.points
        if point.statut == StatutLivraison.A_LIVRER
        and point.acces in (AccesPoint.INACCESSIBLE, AccesPoint.ROUTE_DEGRADEE)
    ]


def _cases(ligne: list[list[float]]) -> set[tuple[int, int]]:
    """Cases traversées par une ligne, prise tous les 300 m environ."""
    cases = set()
    for (x1, y1), (x2, y2) in zip(ligne, ligne[1:]):
        pas = max(1, math.ceil(math.hypot(x2 - x1, y2 - y1) / CASE_DEG))
        for n in range(pas + 1):
            x, y = x1 + (x2 - x1) * n / pas, y1 + (y2 - y1) * n / pas
            cases.add((math.floor(x / CASE_DEG), math.floor(y / CASE_DEG)))
    return cases


def _routes_ecartees(
    session: Session, tournee: Tournee, chemin: Ligne
) -> list[RouteEcartee]:
    """EF4.5, le long du chemin seulement : la liste est affichée en entier."""
    autour = {
        (x + dx, y + dy)
        for x, y in _cases(chemin.coordinates)
        for dx in (-1, 0, 1)
        for dy in (-1, 0, 1)
    }
    moto = tournee.engin == TypeEngin.MOTO
    interdite = Route.interdite_moto if moto else Route.interdite_voiture
    routes = session.scalars(
        select(Route)
        .where(or_(interdite, Route.etat == EtatRoute.DEGRADEE))
        .order_by(Route.nom_voie, Route.identifiant_externe)
    )
    ecartees = []
    for route in routes:
        trace = trace_de(route.trace_geo_json)
        if autour.isdisjoint(_cases(trace.coordinates)):
            continue
        fermee = route.interdite_moto if moto else route.interdite_voiture
        ecartees.append(
            RouteEcartee(
                nom=route.nom_voie or SANS_NOM,
                motif=_motif_interdiction(tournee.engin) if fermee else "route dégradée",
                type="interdite" if fermee else "degradee",
                geometrie=trace,
            )
        )
    return ecartees


def _embouteillages(etapes: list[dict]) -> list[Embouteillage]:
    # Absent des chemins calculés avant l'arrivée de cette application.
    rues = [r for e in etapes for r in e["properties"].get("ruesEngorgees", [])]
    traverses = []
    for i, rue in enumerate(rues):
        if rue not in rues[:i]:
            traverses.append(
                Embouteillage(
                    nom=rue["nom"] or SANS_NOM,
                    note=NOTE_EMBOUTEILLAGE,
                    geometrie=trace_de(rue["trace"]),
                )
            )
    return traverses


# --- Calcul


def _nouveau_point(colis: Colis, instant: datetime) -> PointLivraison:
    refuser_hors_de_lome(colis.position)
    return PointLivraison(
        id=uuid.uuid4(),
        libelle_repere=colis.libelle,
        quartier=colis.quartier.strip() or None,
        description=colis.description or None,
        latitude=colis.lat,
        longitude=colis.lng,
        priorite=priorite_de(colis.urgence),
        urgence=colis.urgence,
        statut=StatutLivraison.A_LIVRER,
        # L'ordre de saisie départage deux temps égaux.
        ajoute_le=instant,
    )


def _refuser_si_trop(nombre: int) -> None:
    if nombre > POINTS_A_LIVRER_MAX:
        raise ErreurApi(
            422,
            "trop_de_points",
            f"Une tournée compte au plus {POINTS_A_LIVRER_MAX} colis à livrer.",
        )


def _lancer(
    session: Session, livreur: Livreur, depart: Position, arrets: list[Arret]
) -> tuple[Resultat, datetime, TypeEngin]:
    engin = livreur.engin
    terrain = lire_terrain(session, engin)
    # Le calcul dure quelques secondes : la base n'attend pas pendant ce temps.
    session.commit()
    debut = datetime.now(UTC)
    return calculer(depart, arrets, engin, terrain, debut), debut, engin


def _appliquer(
    tournee: Tournee, resultat: Resultat, debut: datetime, engin: TypeEngin
) -> None:
    tournee.statut = StatutTournee.EN_COURS
    tournee.engin = engin
    ranger_les_points(tournee, resultat)
    enregistrer_l_itineraire(tournee, resultat, debut)


def _non_terminee(session: Session, livreur: Livreur) -> Tournee | None:
    return session.scalar(
        select(Tournee).where(
            Tournee.livreur_id == livreur.id, Tournee.statut != StatutTournee.ARCHIVEE
        )
    )


def _refuser_si_commencee(tournee: Tournee | None) -> None:
    if tournee and any(p.statut != StatutLivraison.A_LIVRER for p in tournee.points):
        raise ErreurApi(409, "tournee_deja_ouverte", "Une tournée est déjà en cours.")


@routeur.post("", status_code=201, responses=reponses_erreur(401, 403, 409, 503))
def creer_une_tournee(
    donnees: NouvelleTournee, livreur: LivreurLocalise, session: SessionBase
) -> TourneeDecrite:
    """Calcule d'abord, enregistre ensuite : une panne de carte ne laisse rien derrière elle.

    Une tournée dont aucun colis n'est marqué est remplacée. C'est ce qui permet de
    renvoyer la même demande, ou de revenir changer les colis avant de partir.
    """
    depart = donnees.depart.position
    refuser_hors_de_lome(depart)
    if not donnees.colis:
        raise ErreurApi(422, "tournee_vide", "Ajoutez au moins un colis à livrer.")
    _refuser_si_trop(len(donnees.colis))
    _refuser_si_commencee(_non_terminee(session, livreur))
    maintenant = datetime.now(UTC)
    points = [
        _nouveau_point(colis, maintenant + timedelta(microseconds=n))
        for n, colis in enumerate(donnees.colis)
    ]
    arrets = [Arret(p.id, (p.latitude, p.longitude), p.urgence) for p in points]
    resultat, debut, engin = _lancer(session, livreur, depart, arrets)

    # Deux créations simultanées : la seconde attend, puis remplace la première.
    session.execute(select(Livreur.id).where(Livreur.id == livreur.id).with_for_update())
    tournee = _non_terminee(session, livreur)
    if tournee:
        session.refresh(tournee, with_for_update=True)
        _refuser_si_commencee(tournee)
        tournee.points.clear()
        tournee.itineraire = None
        session.flush()
        tournee.date_creation = maintenant
    else:
        tournee = Tournee(livreur_id=livreur.id, engin=engin, date_creation=maintenant)
        session.add(tournee)
    tournee.points.extend(points)
    _appliquer(tournee, resultat, debut, engin)
    session.commit()
    return _decrire(session, tournee)


@routeur.post(
    "/{tournee_id}/recalcul", responses=reponses_erreur(401, 403, 404, 409, 503)
)
def recalculer(
    tournee_id: uuid.UUID,
    donnees: Recalcul,
    livreur: LivreurLocalise,
    session: SessionBase,
) -> TourneeDecrite:
    """RG8. L'ajout ou le retrait n'est enregistré que si le calcul aboutit."""
    depart = donnees.position.position
    refuser_hors_de_lome(depart)
    tournee = tournee_du_livreur(session, livreur, tournee_id)
    refuser_si_archivee(tournee)
    avant = arrets_restants(tournee)
    ajoute = _colis_a_ajouter(tournee, donnees.colis_ajoute)
    retire = _arret_a_retirer(tournee, donnees.arret_retire)

    arrets = [arret for arret in avant if arret.id != retire]
    if ajoute:
        position = (ajoute.latitude, ajoute.longitude)
        arrets.append(Arret(ajoute.id, position, ajoute.urgence))
    _refuser_si_trop(len(arrets))
    if not arrets and len(avant) == len(tournee.points):
        raise ErreurApi(
            422, "tournee_vide", "Une tournée garde au moins un colis à livrer."
        )
    if arrets:
        resultat, debut, engin = _lancer(session, livreur, depart, arrets)
    else:
        # Tous les autres colis sont marqués : il ne reste qu'à terminer la tournée.
        session.commit()
        resultat, debut, engin = Resultat([], set(), 0), datetime.now(UTC), tournee.engin

    tournee = tournee_du_livreur(session, livreur, tournee_id, modifier=True)
    if tournee.statut == StatutTournee.ARCHIVEE or set(arrets_restants(tournee)) != set(
        avant
    ):
        raise ErreurApi(
            409, "tournee_modifiee", "La tournée a changé pendant le calcul. Réessayez."
        )
    if retire:
        tournee.points.remove(point_de(tournee, retire))
    if ajoute:
        tournee.points.append(ajoute)
    _appliquer(tournee, resultat, debut, engin)
    session.commit()
    return _decrire(session, tournee)


def _colis_a_ajouter(tournee: Tournee, colis: Colis | None) -> PointLivraison | None:
    if colis is None:
        return None
    maintenant = datetime.now(UTC)
    # Les colis de départ portent, à quelques microsecondes près, la date de la tournée.
    depuis = max(
        maintenant - DELAI_REPETITION, tournee.date_creation + timedelta(milliseconds=1)
    )
    voulu = (
        colis.libelle, colis.description, colis.lat, colis.lng, colis.urgence
    )
    if any(
        (p.libelle_repere, p.description or "", p.latitude, p.longitude, p.urgence)
        == voulu
        for p in tournee.points
        if p.ajoute_le > depuis
    ):
        # La réponse s'était perdue : ce colis est déjà dans la tournée.
        return None
    return _nouveau_point(colis, maintenant)


def _arret_a_retirer(tournee: Tournee, arret: uuid.UUID | None) -> uuid.UUID | None:
    """Vide si l'arrêt n'y est plus : la réponse au premier retrait s'était perdue."""
    point = next((p for p in tournee.points if p.id == arret), None)
    if point is None:
        return None
    if point.statut != StatutLivraison.A_LIVRER:
        raise ErreurApi(
            422, "point_deja_marque", "Une livraison déjà marquée ne se retire pas."
        )
    return point.id


# --- Suivi


@routeur.get("/en-cours", responses=reponses_erreur(401, 403, 404))
def consulter_la_tournee_en_cours(
    livreur: LivreurConnecte, session: SessionBase
) -> TourneeDecrite:
    tournee = _non_terminee(session, livreur)
    # Ouverte par l'ancienne application, mais jamais calculée : rien à suivre.
    if tournee is None or tournee.statut != StatutTournee.EN_COURS:
        raise ErreurApi(
            404, "aucune_tournee_en_cours", "Vous n'avez pas de tournée en cours."
        )
    return _decrire(session, tournee)


@routeur.patch(
    "/{tournee_id}/arrets/{arret_id}",
    status_code=204,
    responses=reponses_erreur(401, 403, 404, 409),
)
def marquer_un_arret(
    tournee_id: uuid.UUID,
    arret_id: uuid.UUID,
    donnees: Marquage,
    livreur: LivreurConnecte,
    session: SessionBase,
) -> None:
    """Ne termine pas la tournée : l'application laisse d'abord le temps d'annuler."""
    tournee = tournee_du_livreur(session, livreur, tournee_id, modifier=True)
    point = point_de(tournee, arret_id)
    statut = StatutLivraison(donnees.statut.upper())
    if point.statut != statut:
        refuser_si_archivee(tournee)
        point.statut = statut
        session.commit()


@routeur.post("/{tournee_id}/terminer", responses=reponses_erreur(401, 403, 404))
def terminer(
    tournee_id: uuid.UUID,
    livreur: LivreurConnecte,
    session: SessionBase,
    donnees: Fin | None = None,
) -> TourneeDecrite:
    """Peut être renvoyé sans risque. Sans distance mesurée, on garde la somme des
    trajets prévus."""
    donnees = donnees or Fin()
    tournee = tournee_du_livreur(session, livreur, tournee_id, modifier=True)
    if tournee.statut != StatutTournee.ARCHIVEE:
        if not tournee.points or any(
            p.statut == StatutLivraison.A_LIVRER for p in tournee.points
        ):
            raise ErreurApi(
                422, "tournee_non_terminee", "Il reste des colis à livrer ou à marquer."
            )
        tournee.statut = StatutTournee.ARCHIVEE
        maintenant = datetime.now(UTC)
        fin = donnees.fin or maintenant
        # L'horloge du téléphone peut être fausse.
        tournee.date_fin = min(max(fin, tournee.date_creation), maintenant)
        tournee.distance_parcourue_km = donnees.distance_km
        if donnees.distance_km is None:
            prevues = (p.distance_km or 0 for p in tournee.points)
            tournee.distance_parcourue_km = sum(prevues)
        session.commit()
    return _decrire(session, tournee)


@routeur.get("", responses=reponses_erreur(401, 403))
def consulter_l_historique(
    livreur: LivreurConnecte,
    session: SessionBase,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    par_page: Annotated[int, Query(ge=1, le=50)] = 20,
) -> Page[TourneeDecrite]:
    """De la plus récente à la plus ancienne."""
    passees = (
        Tournee.livreur_id == livreur.id,
        Tournee.statut == StatutTournee.ARCHIVEE,
        Tournee.points.any(),
    )
    total = session.scalar(select(func.count(Tournee.id)).where(*passees)) or 0
    tournees = session.scalars(
        select(Tournee)
        .where(*passees)
        .order_by(Tournee.date_fin.desc(), Tournee.id)
        .limit(par_page)
        .offset((page - 1) * par_page)
    )
    return Page(
        elements=[_decrire(session, tournee, resume=True) for tournee in tournees],
        page=page,
        total=total,
    )


@routeur.get("/{tournee_id}", responses=reponses_erreur(401, 403, 404))
def consulter_une_tournee(
    tournee_id: uuid.UUID, livreur: LivreurConnecte, session: SessionBase
) -> TourneeDecrite:
    return _decrire(session, tournee_du_livreur(session, livreur, tournee_id))
