"""Administration de l'application Flutter, réservée à notre groupe (SS9).

Aucune route ne permet de valider ou de supprimer un signalement à la main.
"""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.base import SessionBase
from app.enumerations import (
    JOURS,
    StatutCompte,
    StatutSignalement,
    TypeEngin,
    TypeSignalement,
)
from app.erreurs import ErreurApi, pannes_depuis, reponses_erreur
from app.lieux import normaliser
from app.modeles import (
    Itineraire,
    Livreur,
    Parametres,
    PlageEmbouteillage,
    Route,
    Signalement,
    Tournee,
)
from app.routes import administrateurs, administration
from app.routes.comptes import MotDePasse
from app.schemas import Email, Texte
from app.securite import AdministrateurConnecte, SessionAdministrateurOuverte
from app.v1.comptes import date_de_suspension
from app.v1.rues import SANS_NOM, Quartiers, milieu, plages_du_jour
from app.v1.schemas import (
    TYPES,
    TYPES_RECUS,
    Engin,
    Page,
    Plage,
    Point,
    Probleme,
    SchemaV1,
    code_engin,
)
from app.validation import Sujet, sujets

JOURS_AFFICHES = 14
RUES_AFFICHEES = 10
CONTREDITS_RECENTS = 3
# L'application suspend sans demander de motif, que le livreur doit pourtant lire (RG11).
MOTIF_CONTREDITS = "Signalements contredits par d'autres livreurs"
MOTIF_EQUIPE = "Décision de l'équipe"

routeur = APIRouter(prefix="/admin", tags=["Application Flutter : administration"])

StatutGroupe = Literal["en_attente", "pris_en_compte", "contredit"]
StatutAffiche = Literal["actif", "a_examiner", "suspendu"]

# LEVE n'y est pas : le problème est réglé, il n'y a plus rien à suivre.
STATUTS: dict[StatutSignalement, StatutGroupe] = {
    StatutSignalement.EN_ATTENTE: "en_attente",
    StatutSignalement.VALIDE: "pris_en_compte",
    StatutSignalement.CONTREDIT: "contredit",
}


class Identifiants(SchemaV1):
    email: Email
    mot_de_passe: MotDePasse


class Jeton(SchemaV1):
    jeton_acces: str


class TourneesDuJour(SchemaV1):
    date: date
    tournees: int


class PlagesDeRue(SchemaV1):
    rue: str
    plages: list[Plage]


class Statistiques(SchemaV1):
    livreurs_inscrits: int
    inscrits_semaine: int
    tournees_jour: int
    calcul_moyen_s: float
    signalements_24h: int
    valides_24h: int
    en_attente_24h: int
    budget_pourcent: int = Field(description="Toujours 0 : rien n'est encore payant")
    tournees_par_jour: list[TourneesDuJour]
    plages_embouteillage: list[PlagesDeRue]


class RueNommee(SchemaV1):
    nom: str
    quartier: str


class Avis(SchemaV1):
    compte: str
    avis: Literal["premier", "confirmation", "contradiction"]
    horodatage: datetime


class SignalementGroupe(SchemaV1):
    """Tous les signalements d'une rue qui disent la même chose, dans le même état."""

    id: uuid.UUID
    rue: RueNommee
    position: Point = Field(description="Milieu de la rue, jamais celle d'un livreur")
    type: Probleme
    statut: StatutGroupe
    engin: Engin | None
    confirmations: int
    seuil: int
    horodatage: datetime
    plage: Plage | None
    historique: list[Avis]


class SyntheseSignalements(SchemaV1):
    en_attente: int
    pris_en_compte: int
    routes_reintegrees: int
    contredits_30j: int


class PageSignalements(Page[SignalementGroupe]):
    synthese: SyntheseSignalements


class Contredit(SchemaV1):
    lieu: str
    detail: str
    horodatage: datetime


class Compte(SchemaV1):
    id: uuid.UUID
    numero: str
    nom: str
    telephone: str
    engin: Engin
    date_inscription: datetime
    tournees: int
    signalements: int
    contredits: int
    statut: StatutAffiche
    date_suspension: datetime | None
    contredits_recents: list[Contredit]


class SyntheseComptes(SchemaV1):
    actifs: int
    a_examiner: int
    suspendus: int
    inscrits_mois: int


class PageComptes(Page[Compte]):
    synthese: SyntheseComptes


class Suspension(SchemaV1):
    motif: Annotated[Texte, Field(max_length=500)] | None = None


class ReglagesModifies(SchemaV1):
    seuil_obstacle: Annotated[int, Field(ge=1, le=20)]
    seuil_reintegration: Annotated[int, Field(ge=1, le=3)]
    tranche_horaire_min: Literal[30, 60, 120]
    penalite_embouteillage_min: Annotated[int, Field(ge=0, le=120)]
    ecart_recalcul_m: Annotated[int, Field(ge=20, le=1000)]
    seuil_methode_approchee: Annotated[int, Field(ge=2, le=100)]
    temps_calcul_max_s: Annotated[int, Field(ge=1, le=60)]
    # Facultatifs : une version de l'application qui ne les connaît pas n'y touche pas.
    facteur_penalite: Annotated[float, Field(ge=1, le=5, allow_inf_nan=False)] | None = (
        None
    )
    duree_arret_min: Annotated[int, Field(ge=0, le=60)] | None = None


class Reglages(ReglagesModifies):
    modifie_par: str | None
    modifie_le: datetime | None


class Maintenance(SchemaV1):
    version_publiee: str
    prochaine_version: str | None = None
    erreurs_24h: int = Field(description="Depuis le démarrage de l'API")
    hebergeur: str | None = None


# --- Session


@routeur.post("/auth/connexion", responses=reponses_erreur(401, 429))
def se_connecter(donnees: Identifiants, session: SessionBase) -> Jeton:
    identifiants = administrateurs.Identifiants(
        email=donnees.email, mot_de_passe=donnees.mot_de_passe
    )
    return Jeton(jeton_acces=administrateurs.se_connecter(identifiants, session).jeton)


@routeur.post("/auth/deconnexion", status_code=204, responses=reponses_erreur(401))
def se_deconnecter(ouverte: SessionAdministrateurOuverte, session: SessionBase) -> None:
    administrateurs.se_deconnecter(ouverte, session)


# --- Tableau de bord


@routeur.get("/statistiques", responses=reponses_erreur(401))
def consulter_les_statistiques(
    _: AdministrateurConnecte, session: SessionBase
) -> Statistiques:
    maintenant = datetime.now(UTC)
    inscrits, semaine = session.execute(
        select(
            func.count(),
            func.count().filter(
                Livreur.date_inscription >= maintenant - timedelta(days=7)
            ),
        ).where(Livreur.date_fermeture.is_(None))
    ).one()
    recus, valides, attente = session.execute(
        select(
            func.count(),
            func.count(Signalement.valide_le),
            func.count().filter(Signalement.statut == StatutSignalement.EN_ATTENTE),
        ).where(Signalement.horodatage >= maintenant - timedelta(days=1))
    ).one()
    calcul = session.scalar(
        select(func.avg(Itineraire.calcul_s)).where(
            Itineraire.calcule_le >= maintenant - timedelta(days=7)
        )
    )
    par_jour = _tournees_par_jour(session, maintenant.date())
    return Statistiques(
        livreurs_inscrits=inscrits,
        inscrits_semaine=semaine,
        tournees_jour=par_jour[-1].tournees,
        calcul_moyen_s=round(calcul or 0, 1),
        signalements_24h=recus,
        valides_24h=valides,
        en_attente_24h=attente,
        budget_pourcent=0,
        tournees_par_jour=par_jour,
        plages_embouteillage=_plages_d_aujourd_hui(session, maintenant),
    )


def _tournees_par_jour(session: Session, aujourd_hui: date) -> list[TourneesDuJour]:
    premier = aujourd_hui - timedelta(days=JOURS_AFFICHES - 1)
    jour = func.date(func.timezone("UTC", Tournee.date_creation))
    connues: dict[date, int] = dict(
        session.execute(
            select(jour, func.count(Tournee.id))
            .where(
                Tournee.date_creation >= datetime.combine(premier, time(), UTC),
                Tournee.points.any(),
            )
            .group_by(jour)
        ).all()
    )
    jours = [premier + timedelta(days=n) for n in range(JOURS_AFFICHES)]
    return [TourneesDuJour(date=j, tournees=connues.get(j, 0)) for j in jours]


def _plages_d_aujourd_hui(session: Session, maintenant: datetime) -> list[PlagesDeRue]:
    jour = JOURS[maintenant.weekday()]
    routes = session.scalars(
        select(Route)
        .where(Route.plages.any(PlageEmbouteillage.jour == jour))
        .options(selectinload(Route.plages))
        .order_by(Route.nom_voie, Route.identifiant_externe)
        .limit(RUES_AFFICHEES)
    )
    return [
        PlagesDeRue(rue=r.nom_voie or SANS_NOM, plages=plages_du_jour(r, jour))
        for r in routes
    ]


# --- Signalements


@dataclass
class _Groupe:
    route_id: uuid.UUID
    sujet: Sujet
    statut: StatutSignalement
    signalements: list[Signalement] = field(default_factory=list)
    contraires: list[Signalement] = field(default_factory=list)

    @property
    def id(self) -> uuid.UUID:
        return self.signalements[0].id

    @property
    def dernier(self) -> datetime:
        return self.signalements[-1].horodatage

    @property
    def auteurs(self) -> set[uuid.UUID]:
        return {s.livreur_id for s in [*self.signalements, *self.contraires]}


def _lire_les_groupes(session: Session, tranche_min: int) -> list[_Groupe]:
    """Du plus récent au plus ancien. Relit tout : quelques milliers de lignes au plus."""
    groupes: dict[tuple[uuid.UUID, Sujet, StatutSignalement], _Groupe] = {}
    praticables: dict[uuid.UUID, list[Signalement]] = defaultdict(list)
    for s in session.scalars(
        select(Signalement).order_by(Signalement.horodatage, Signalement.id)
    ):
        if s.type == TypeSignalement.ROUTE_PRATICABLE:
            praticables[s.route_id].append(s)
            sujet = Sujet(s.type, engin=s.engin_concerne)
        else:
            (sujet,) = sujets(s, tranche_min)
        if s.statut in STATUTS:
            cle = (s.route_id, sujet, s.statut)
            groupes.setdefault(cle, _Groupe(*cle)).signalements.append(s)
    for groupe in groupes.values():
        groupe.contraires = [
            s
            for s in praticables[groupe.route_id]
            if s.horodatage > groupe.signalements[0].horodatage
            and groupe.sujet in sujets(s, tranche_min)
        ]
    return sorted(groupes.values(), key=lambda g: g.dernier, reverse=True)


@routeur.get("/signalements", responses=reponses_erreur(401))
def consulter_les_signalements(
    _: AdministrateurConnecte,
    session: SessionBase,
    statut: StatutGroupe | None = None,
    type: Probleme | None = None,
    q: Annotated[str, Query(max_length=100, description="Rue ou quartier")] = "",
    compte: Annotated[str | None, Query(max_length=20, description="Numéro")] = None,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    par_page: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PageSignalements:
    parametres = session.get_one(Parametres, 1)
    tous = _lire_les_groupes(session, parametres.tranche_horaire_min)
    comptes = {
        identifiant: (_numero(numero), statut_compte == StatutCompte.SUSPENDU)
        for identifiant, numero, statut_compte in session.execute(
            select(Livreur.id, Livreur.numero, Livreur.statut_compte)
        )
    }
    quartiers = Quartiers(session)
    choisis = [
        g
        for g in tous
        if (statut is None or STATUTS[g.statut] == statut)
        and (type is None or g.sujet.type == TYPES_RECUS[type])
        and (compte is None or compte in {comptes[a][0] for a in g.auteurs})
    ]
    if cherche := normaliser(q):
        trouvees = {
            route.id
            for route in _routes(session, choisis).values()
            if cherche
            in normaliser(f"{route.nom_voie or SANS_NOM} {quartiers.de(milieu(route))}")
        }
        choisis = [g for g in choisis if g.route_id in trouvees]
    affiches = choisis[(page - 1) * par_page : page * par_page]
    routes = _routes(session, affiches)
    return PageSignalements(
        elements=[
            _signalement(g, routes[g.route_id], quartiers, comptes, parametres)
            for g in affiches
        ],
        page=page,
        total=len(choisis),
        synthese=_synthese_des_signalements(session, tous),
    )


def _routes(session: Session, groupes: Sequence[_Groupe]) -> dict[uuid.UUID, Route]:
    routes = session.scalars(
        select(Route).where(Route.id.in_({g.route_id for g in groupes}))
    )
    return {route.id: route for route in routes}


def _signalement(
    groupe: _Groupe,
    route: Route,
    quartiers: Quartiers,
    comptes: dict[uuid.UUID, tuple[str, bool]],
    parametres: Parametres,
) -> SignalementGroupe:
    sujet, position = groupe.sujet, milieu(route)
    premier = groupe.signalements[0]
    avis = [
        Avis(
            compte=comptes[s.livreur_id][0],
            avis="premier" if s is premier else "confirmation",
            horodatage=s.horodatage,
        )
        for s in groupe.signalements
    ] + [
        Avis(
            compte=comptes[s.livreur_id][0],
            avis="contradiction",
            horodatage=s.horodatage,
        )
        for s in groupe.contraires
    ]
    return SignalementGroupe(
        id=groupe.id,
        rue=RueNommee(nom=route.nom_voie or SANS_NOM, quartier=quartiers.de(position)),
        position=Point.de(position),
        type=TYPES[sujet.type],
        statut=STATUTS[groupe.statut],
        engin=code_engin(sujet.engin)
        if sujet.engin and sujet.type == TypeSignalement.VOIE_INTERDITE
        else None,
        # La parole d'un compte suspendu ne compte plus tant que rien n'est validé.
        confirmations=len(
            {
                s.livreur_id
                for s in groupe.signalements
                if groupe.statut != StatutSignalement.EN_ATTENTE
                or not comptes[s.livreur_id][1]
            }
        ),
        seuil=parametres.seuil_reintegration
        if sujet.type == TypeSignalement.ROUTE_PRATICABLE
        else parametres.seuil_validation,
        horodatage=groupe.dernier,
        plage=Plage(debut=sujet.debut / 60, fin=sujet.fin / 60) if sujet.jour else None,
        historique=sorted(avis, key=lambda a: a.horodatage, reverse=True),
    )


def _synthese_des_signalements(
    session: Session, groupes: list[_Groupe]
) -> SyntheseSignalements:
    il_y_a_30_jours = datetime.now(UTC) - timedelta(days=30)
    reintegrees = session.scalar(
        select(func.count(Signalement.route_id.distinct())).where(
            Signalement.statut == StatutSignalement.LEVE,
            # Retiré par son auteur avant toute validation, il n'avait rien écarté.
            Signalement.valide_le.is_not(None),
        )
    )
    return SyntheseSignalements(
        en_attente=sum(g.statut == StatutSignalement.EN_ATTENTE for g in groupes),
        pris_en_compte=sum(g.statut == StatutSignalement.VALIDE for g in groupes),
        routes_reintegrees=reintegrees or 0,
        contredits_30j=sum(
            s.horodatage >= il_y_a_30_jours
            for g in groupes
            if g.statut == StatutSignalement.CONTREDIT
            for s in g.signalements
        ),
    )


# --- Comptes


def _numero(numero: int) -> str:
    return f"{numero:04d}"


def _statut(livreur: Livreur, contredits: int) -> StatutAffiche:
    """Un compte « à examiner » a au moins un signalement contredit (EF6.4)."""
    if livreur.statut_compte == StatutCompte.SUSPENDU:
        return "suspendu"
    return "a_examiner" if contredits else "actif"


@routeur.get("/comptes", responses=reponses_erreur(401))
def consulter_les_comptes(
    _: AdministrateurConnecte,
    session: SessionBase,
    statut: StatutAffiche | None = None,
    q: Annotated[str, Query(max_length=100, description="Numéro, téléphone ou nom")] = "",
    signalement: Annotated[
        uuid.UUID | None, Query(description="Les auteurs de ce groupe de signalements")
    ] = None,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    par_page: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PageComptes:
    """Du plus au moins contredit, puis du plus récent au plus ancien."""
    contredits = (
        select(func.count())
        .where(
            Signalement.livreur_id == Livreur.id,
            Signalement.statut == StatutSignalement.CONTREDIT,
        )
        .scalar_subquery()
    )
    ouverts = session.execute(
        select(Livreur, contredits)
        .where(Livreur.date_fermeture.is_(None))
        .order_by(contredits.desc(), Livreur.date_inscription.desc(), Livreur.id)
    ).all()
    statuts = {livreur.id: _statut(livreur, nombre) for livreur, nombre in ouverts}
    choisis = [livreur for livreur, _ in ouverts]
    if statut:
        choisis = [livreur for livreur in choisis if statuts[livreur.id] == statut]
    if cherche := normaliser(q):
        # « 1002 » ou « 90 12 34 56 », mais pas le chiffre d'un nom.
        chiffres = cherche.replace(" ", "") if q.strip(" +0123456789") == "" else ""
        choisis = [
            livreur
            for livreur in choisis
            if cherche in normaliser(livreur.nom or "")
            or chiffres
            and (
                chiffres in _numero(livreur.numero)
                or chiffres in (livreur.telephone or "")
            )
        ]
    if signalement:
        tranche = session.get_one(Parametres, 1).tranche_horaire_min
        auteurs = next(
            (
                g.auteurs
                for g in _lire_les_groupes(session, tranche)
                if g.id == signalement
            ),
            set(),
        )
        choisis = [livreur for livreur in choisis if livreur.id in auteurs]
    valeurs = list(statuts.values())
    debut_du_mois = datetime.now(UTC).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0
    )
    return PageComptes(
        elements=[
            _compte(session, livreur)
            for livreur in choisis[(page - 1) * par_page : page * par_page]
        ],
        page=page,
        total=len(choisis),
        synthese=SyntheseComptes(
            actifs=valeurs.count("actif"),
            a_examiner=valeurs.count("a_examiner"),
            suspendus=valeurs.count("suspendu"),
            inscrits_mois=sum(
                livreur.date_inscription >= debut_du_mois for livreur, _ in ouverts
            ),
        ),
    )


def _compte(session: Session, livreur: Livreur) -> Compte:
    contredit = Signalement.statut == StatutSignalement.CONTREDIT
    signalements, contredits = session.execute(
        select(func.count(), func.count().filter(contredit)).where(
            Signalement.livreur_id == livreur.id
        )
    ).one()
    recents = (
        session.execute(
            select(Signalement, Route)
            .join(Route, Route.id == Signalement.route_id)
            .where(Signalement.livreur_id == livreur.id, contredit)
            .order_by(Signalement.horodatage.desc(), Signalement.id)
            .limit(CONTREDITS_RECENTS)
        ).all()
        if contredits
        else []
    )
    quartiers = Quartiers(session) if recents else None
    return Compte(
        id=livreur.id,
        numero=_numero(livreur.numero),
        nom=livreur.nom or "",
        telephone=livreur.telephone or "",
        engin=code_engin(livreur.engin),
        date_inscription=livreur.date_inscription,
        tournees=session.scalar(
            select(func.count(Tournee.id)).where(
                Tournee.livreur_id == livreur.id, Tournee.points.any()
            )
        )
        or 0,
        signalements=signalements,
        contredits=contredits,
        statut=_statut(livreur, contredits),
        date_suspension=date_de_suspension(session, livreur),
        contredits_recents=[
            Contredit(
                lieu=_lieu(route, quartiers),
                detail=f"{_libelle(signalement)} · déclarée praticable par d'autres",
                horodatage=signalement.horodatage,
            )
            for signalement, route in recents
            if quartiers
        ],
    )


def _lieu(route: Route, quartiers: Quartiers) -> str:
    quartier = quartiers.de(milieu(route))
    return " · ".join(filter(None, [route.nom_voie or SANS_NOM, quartier]))


def _libelle(signalement: Signalement) -> str:
    if signalement.type == TypeSignalement.VOIE_INTERDITE:
        moto = signalement.engin_concerne == TypeEngin.MOTO
        return f"Voie interdite aux {'motos' if moto else 'voitures'}"
    if signalement.type == TypeSignalement.EMBOUTEILLAGE:
        return f"Embouteillage de {signalement.horodatage.astimezone(UTC).hour} h"
    return "Route dégradée"


@routeur.post("/comptes/{compte_id}/suspension", responses=reponses_erreur(401, 404))
def suspendre(
    compte_id: uuid.UUID,
    auteur: AdministrateurConnecte,
    session: SessionBase,
    donnees: Suspension | None = None,
) -> Compte:
    """Prend effet dès la prochaine demande du livreur (EF9.2, RG11)."""
    livreur = administration.livreur_ouvert(session, compte_id)
    motif = donnees and donnees.motif
    if not motif:
        contredits = _compte(session, livreur).contredits
        # Suspendre deux fois ne remplace pas le motif déjà donné.
        motif = livreur.motif_suspension or (
            MOTIF_CONTREDITS if contredits else MOTIF_EQUIPE
        )
    administration.suspendre(
        compte_id, administration.Suspension(motif=motif), auteur, session
    )
    return _compte(session, livreur)


@routeur.delete("/comptes/{compte_id}/suspension", responses=reponses_erreur(401, 404))
def reactiver(
    compte_id: uuid.UUID, auteur: AdministrateurConnecte, session: SessionBase
) -> Compte:
    administration.reactiver(compte_id, auteur, session)
    return _compte(session, administration.livreur_ouvert(session, compte_id))


# --- Réglages


def _reglages(parametres: Parametres) -> Reglages:
    return Reglages(
        seuil_obstacle=parametres.seuil_validation,
        seuil_reintegration=parametres.seuil_reintegration,
        tranche_horaire_min=parametres.tranche_horaire_min,
        penalite_embouteillage_min=parametres.penalite_min,
        ecart_recalcul_m=parametres.ecart_max_metres,
        seuil_methode_approchee=parametres.seuil_methode_approchee,
        temps_calcul_max_s=parametres.temps_calcul_max_s,
        facteur_penalite=parametres.facteur_penalite,
        duree_arret_min=parametres.duree_arret_min,
        modifie_par=parametres.modifie_par,
        modifie_le=parametres.modifie_le,
    )


@routeur.get("/reglages", responses=reponses_erreur(401))
def consulter_les_reglages(_: AdministrateurConnecte, session: SessionBase) -> Reglages:
    return _reglages(session.get_one(Parametres, 1))


@routeur.put("/reglages", responses=reponses_erreur(401))
def modifier_les_reglages(
    donnees: ReglagesModifies, auteur: AdministrateurConnecte, session: SessionBase
) -> Reglages:
    """S'applique au prochain signalement et au prochain calcul (EF9.1, EF9.3)."""
    if donnees.seuil_obstacle < 2:
        # RG3 veut plusieurs livreurs ; l'application laisse pourtant choisir 1.
        message = "Il faut au moins 2 livreurs différents pour valider un signalement."
        raise ErreurApi(
            422, "donnees_invalides", message, champs={"seuil_obstacle": message}
        )
    parametres = session.get_one(Parametres, 1)
    parametres.seuil_validation = donnees.seuil_obstacle
    parametres.seuil_reintegration = donnees.seuil_reintegration
    parametres.tranche_horaire_min = donnees.tranche_horaire_min
    parametres.penalite_min = donnees.penalite_embouteillage_min
    parametres.ecart_max_metres = donnees.ecart_recalcul_m
    parametres.seuil_methode_approchee = donnees.seuil_methode_approchee
    parametres.temps_calcul_max_s = donnees.temps_calcul_max_s
    if donnees.facteur_penalite is not None:
        parametres.facteur_penalite = donnees.facteur_penalite
    if donnees.duree_arret_min is not None:
        parametres.duree_arret_min = donnees.duree_arret_min
    parametres.modifie_par = auteur.nom
    parametres.modifie_le = datetime.now(UTC)
    session.commit()
    return _reglages(parametres)


@routeur.get("/maintenance", responses=reponses_erreur(401))
def consulter_la_maintenance(_: AdministrateurConnecte, requete: Request) -> Maintenance:
    return Maintenance(
        version_publiee=requete.app.version,
        erreurs_24h=pannes_depuis(timedelta(days=1)),
    )
