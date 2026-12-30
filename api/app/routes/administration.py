"""Comptes repérés, paramètres et statistiques, réservés à notre groupe (SS9)."""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.base import SessionBase
from app.enumerations import (
    StatutCompte,
    StatutSignalement,
    TypeDecision,
    TypeEngin,
    TypeSignalement,
)
from app.erreurs import ErreurApi, reponses_erreur
from app.modeles import (
    Administrateur,
    DecisionCompte,
    Livreur,
    Parametres,
    Route,
    Signalement,
)
from app.routes.rues import Rue
from app.schemas import Schema, Texte
from app.securite import AdministrateurConnecte
from app.statistiques import Periode, Statistiques, calculer_statistiques
from app.validation import compter_les_contredits

routeur = APIRouter(prefix="/administration", tags=["Administration"])


class CompteRepere(Schema):
    id: uuid.UUID
    nom: str
    email: str
    engin: TypeEngin
    statut_compte: StatutCompte
    motif_suspension: str | None
    nombre_contredits: int
    nombre_signalements: int = Field(description="Tous, contredits compris")


class SignalementContredit(Schema):
    """Sans la position du livreur : la rue suffit pour juger."""

    id: uuid.UUID
    type: TypeSignalement
    engin_concerne: TypeEngin | None
    horodatage: datetime
    route: Rue


class Suspension(Schema):
    motif: Annotated[
        Texte, Field(max_length=500, description="Montré au livreur quand il se connecte")
    ]


class EtatCompte(Schema):
    id: uuid.UUID
    statut_compte: StatutCompte
    motif_suspension: str | None


class Decision(Schema):
    type: TypeDecision
    motif: str | None
    prise_le: datetime
    nom_administrateur: str


class Reglages(Schema):
    seuil_validation: Annotated[
        int,
        Field(ge=2, le=20, description="Livreurs différents pour valider un signalement"),
    ]
    seuil_reintegration: Annotated[
        int,
        Field(ge=1, le=3, description="Livreurs différents pour réintégrer une route"),
    ]
    facteur_penalite: Annotated[
        float,
        Field(
            ge=1, le=5, allow_inf_nan=False, description="Multiplie un trajet embouteillé"
        ),
    ]
    duree_arret_min: Annotated[int, Field(ge=0, le=60, description="Minutes par arrêt")]
    ecart_max_metres: Annotated[
        int, Field(ge=20, le=1000, description="Écart au chemin avant un recalcul")
    ]


@routeur.get("/comptes-reperes", responses=reponses_erreur(401))
def consulter_les_comptes_reperes(
    _: AdministrateurConnecte, session: SessionBase
) -> list[CompteRepere]:
    """Du plus au moins contredit, avec les comptes déjà suspendus."""
    return [
        CompteRepere(
            id=livreur.id,
            nom=livreur.nom or "",
            email=livreur.email or "",
            engin=livreur.engin,
            statut_compte=livreur.statut_compte,
            motif_suspension=livreur.motif_suspension,
            nombre_contredits=contredits,
            nombre_signalements=total,
        )
        for livreur, contredits, total in compter_les_contredits(session)
    ]


@routeur.get(
    "/livreurs/{livreur_id}/signalements-contredits",
    responses=reponses_erreur(401, 404),
)
def consulter_les_signalements_contredits(
    livreur_id: uuid.UUID, _: AdministrateurConnecte, session: SessionBase
) -> list[SignalementContredit]:
    """Du plus récent au plus ancien."""
    livreur = livreur_ouvert(session, livreur_id)
    lignes = session.execute(
        select(Signalement, Route)
        .join(Route, Route.id == Signalement.route_id)
        .where(
            Signalement.livreur_id == livreur.id,
            Signalement.statut == StatutSignalement.CONTREDIT,
        )
        .order_by(Signalement.horodatage.desc(), Signalement.id)
    )
    return [
        SignalementContredit(
            id=signalement.id,
            type=signalement.type,
            engin_concerne=signalement.engin_concerne,
            horodatage=signalement.horodatage,
            route=Rue.model_validate(route),
        )
        for signalement, route in lignes
    ]


@routeur.get("/livreurs/{livreur_id}/decisions", responses=reponses_erreur(401, 404))
def consulter_les_decisions(
    livreur_id: uuid.UUID, _: AdministrateurConnecte, session: SessionBase
) -> list[Decision]:
    """Suspensions et réactivations du compte, de la plus récente à la plus ancienne."""
    livreur = livreur_ouvert(session, livreur_id)
    decisions = session.scalars(
        select(DecisionCompte)
        .where(DecisionCompte.livreur_id == livreur.id)
        .order_by(DecisionCompte.prise_le.desc(), DecisionCompte.id)
    )
    return [Decision.model_validate(decision) for decision in decisions]


@routeur.put("/livreurs/{livreur_id}/suspension", responses=reponses_erreur(401, 404))
def suspendre(
    livreur_id: uuid.UUID,
    donnees: Suspension,
    auteur: AdministrateurConnecte,
    session: SessionBase,
) -> EtatCompte:
    """Prend effet dès la prochaine demande du livreur (EF9.2, RG11)."""
    livreur = livreur_ouvert(session, livreur_id, modifier=True)
    if livreur.motif_suspension != donnees.motif:
        _noter(session, livreur, auteur, TypeDecision.SUSPENSION, donnees.motif)
    livreur.statut_compte = StatutCompte.SUSPENDU
    livreur.motif_suspension = donnees.motif
    session.commit()
    return EtatCompte.model_validate(livreur)


@routeur.delete(
    "/livreurs/{livreur_id}/suspension", responses=reponses_erreur(401, 404)
)
def reactiver(
    livreur_id: uuid.UUID, auteur: AdministrateurConnecte, session: SessionBase
) -> EtatCompte:
    livreur = livreur_ouvert(session, livreur_id, modifier=True)
    if livreur.statut_compte == StatutCompte.SUSPENDU:
        _noter(session, livreur, auteur, TypeDecision.REACTIVATION)
    livreur.statut_compte = StatutCompte.ACTIF
    livreur.motif_suspension = None
    session.commit()
    return EtatCompte.model_validate(livreur)


def _noter(
    session: Session,
    livreur: Livreur,
    auteur: Administrateur,
    decision: TypeDecision,
    motif: str | None = None,
) -> None:
    """Une demande renvoyée deux fois ne compte qu'une fois : à l'appelant de vérifier."""
    session.add(
        DecisionCompte(
            livreur_id=livreur.id,
            administrateur_id=auteur.id,
            nom_administrateur=auteur.nom,
            type=decision,
            motif=motif,
        )
    )


def livreur_ouvert(
    session: Session, livreur_id: uuid.UUID, *, modifier: bool = False
) -> Livreur:
    requete = select(Livreur).where(
        Livreur.id == livreur_id, Livreur.date_fermeture.is_(None)
    )
    livreur = session.scalar(requete.with_for_update() if modifier else requete)
    if livreur is None:
        raise ErreurApi(404, "livreur_introuvable", "Ce compte n'existe pas.")
    return livreur


@routeur.get("/parametres", responses=reponses_erreur(401))
def consulter_les_parametres(_: AdministrateurConnecte, session: SessionBase) -> Reglages:
    return Reglages.model_validate(session.get_one(Parametres, 1))


@routeur.put("/parametres", responses=reponses_erreur(401))
def modifier_les_parametres(
    donnees: Reglages, auteur: AdministrateurConnecte, session: SessionBase
) -> Reglages:
    """S'applique au prochain signalement et au prochain calcul (EF9.1, EF9.3)."""
    parametres = session.get_one(Parametres, 1)
    for nom, valeur in donnees.model_dump().items():
        setattr(parametres, nom, valeur)
    parametres.modifie_par = auteur.nom
    parametres.modifie_le = datetime.now(UTC)
    session.commit()
    return donnees


@routeur.get("/statistiques", responses=reponses_erreur(401))
def consulter_les_statistiques(
    _: AdministrateurConnecte,
    session: SessionBase,
    periode: Periode = Periode.TRENTE_JOURS,
) -> Statistiques:
    return calculer_statistiques(session, periode)
