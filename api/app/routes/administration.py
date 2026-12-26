"""Administration, réservée à notre groupe (SS9). Aucune route n'y crée de compte."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.base import SessionBase
from app.enumerations import (
    StatutCompte,
    StatutSignalement,
    TypeEngin,
    TypeSignalement,
)
from app.erreurs import ErreurApi, reponses_erreur
from app.modeles import Administrateur, Livreur, Parametres, Route, Signalement
from app.routes.comptes import Identifiants
from app.routes.rues import Rue
from app.schemas import Schema, Texte
from app.securite import (
    AdministrateurConnecte,
    SessionAdministrateurOuverte,
    mot_de_passe_correct,
    noter_echec,
    oublier_echecs,
    ouvrir_session_administrateur,
    refuser_si_trop_d_essais,
)
from app.statistiques import Statistiques, calculer_statistiques
from app.validation import compter_les_contredits

routeur = APIRouter(prefix="/administration", tags=["Administration"])


class ProfilAdministrateur(Schema):
    nom: str
    email: str


class ConnexionAdministrateur(Schema):
    jeton: str
    administrateur: ProfilAdministrateur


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
        int, Field(ge=20, le=500, description="Écart au chemin avant un recalcul")
    ]


@routeur.post("/connexion", responses=reponses_erreur(401, 429))
def se_connecter(donnees: Identifiants, session: SessionBase) -> ConnexionAdministrateur:
    # Compté à part : le livreur qui a la même adresse n'est pas bloqué.
    compteur = f"administrateur:{donnees.email}"
    refuser_si_trop_d_essais(session, compteur)
    administrateur = session.scalar(
        select(Administrateur).where(func.lower(Administrateur.email) == donnees.email)
    )
    hachage = administrateur.mot_de_passe_hache if administrateur else None
    if (
        not mot_de_passe_correct(hachage, donnees.mot_de_passe)
        or administrateur is None
    ):
        noter_echec(session, compteur)
        session.commit()
        raise ErreurApi(
            401, "identifiants_invalides", "Email ou mot de passe incorrect."
        )
    oublier_echecs(session, compteur)
    jeton = ouvrir_session_administrateur(session, administrateur)
    session.commit()
    return ConnexionAdministrateur(
        jeton=jeton, administrateur=ProfilAdministrateur.model_validate(administrateur)
    )


@routeur.post("/deconnexion", status_code=204, responses=reponses_erreur(401))
def se_deconnecter(ouverte: SessionAdministrateurOuverte, session: SessionBase) -> None:
    session.delete(ouverte)
    session.commit()


@routeur.get("/moi", responses=reponses_erreur(401))
def consulter_son_profil(administrateur: AdministrateurConnecte) -> ProfilAdministrateur:
    return ProfilAdministrateur.model_validate(administrateur)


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
    livreur = _livreur(session, livreur_id)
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


@routeur.put("/livreurs/{livreur_id}/suspension", responses=reponses_erreur(401, 404))
def suspendre(
    livreur_id: uuid.UUID,
    donnees: Suspension,
    _: AdministrateurConnecte,
    session: SessionBase,
) -> EtatCompte:
    """Prend effet dès la prochaine demande du livreur (EF9.2, RG11)."""
    livreur = _livreur(session, livreur_id)
    livreur.statut_compte = StatutCompte.SUSPENDU
    livreur.motif_suspension = donnees.motif
    session.commit()
    return EtatCompte.model_validate(livreur)


@routeur.delete(
    "/livreurs/{livreur_id}/suspension", responses=reponses_erreur(401, 404)
)
def reactiver(
    livreur_id: uuid.UUID, _: AdministrateurConnecte, session: SessionBase
) -> EtatCompte:
    livreur = _livreur(session, livreur_id)
    livreur.statut_compte = StatutCompte.ACTIF
    livreur.motif_suspension = None
    session.commit()
    return EtatCompte.model_validate(livreur)


def _livreur(session: Session, livreur_id: uuid.UUID) -> Livreur:
    livreur = session.scalar(
        select(Livreur).where(
            Livreur.id == livreur_id, Livreur.date_fermeture.is_(None)
        )
    )
    if livreur is None:
        raise ErreurApi(404, "livreur_introuvable", "Ce compte n'existe pas.")
    return livreur


@routeur.get("/parametres", responses=reponses_erreur(401))
def consulter_les_parametres(_: AdministrateurConnecte, session: SessionBase) -> Reglages:
    return Reglages.model_validate(session.get_one(Parametres, 1))


@routeur.put("/parametres", responses=reponses_erreur(401))
def modifier_les_parametres(
    donnees: Reglages, _: AdministrateurConnecte, session: SessionBase
) -> Reglages:
    """S'applique au prochain signalement et au prochain calcul (EF9.1, EF9.3)."""
    parametres = session.get_one(Parametres, 1)
    for nom, valeur in donnees.model_dump().items():
        setattr(parametres, nom, valeur)
    session.commit()
    return donnees


@routeur.get("/statistiques", responses=reponses_erreur(401))
def consulter_les_statistiques(
    _: AdministrateurConnecte,
    session: SessionBase,
    jours: Annotated[
        int | None,
        Query(ge=1, le=3650, description="Les derniers jours ; sans valeur, tout"),
    ] = None,
) -> Statistiques:
    depuis = datetime.now(UTC) - timedelta(days=jours) if jours else None
    return calculer_statistiques(session, depuis)
