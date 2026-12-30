"""Comptes des livreurs : inscription, connexion, profil, consentement, fermeture (SS1)."""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.base import SessionBase
from app.conservation import effacer_les_lieux
from app.enumerations import StatutTournee, TypeEngin
from app.erreurs import ErreurApi, reponses_erreur
from app.modeles import CodeOtp, DecisionCompte, Livreur, Tournee
from app.schemas import Email, Nom, NouveauMotDePasse, Schema
from app.securite import (
    LivreurConnecte,
    SessionOuverte,
    fermer_sessions,
    hacher_mot_de_passe,
    mot_de_passe_correct,
    noter_echec,
    oublier_echecs,
    ouvrir_session,
    refuser_si_suspendu,
    refuser_si_trop_d_essais,
)

routeur = APIRouter(tags=["Comptes"])

MotDePasse = Annotated[str, Field(max_length=128)]


class Inscription(Schema):
    nom: Nom
    email: Email
    mot_de_passe: NouveauMotDePasse
    engin: TypeEngin
    consentement_gps: bool


class Identifiants(Schema):
    email: Email
    mot_de_passe: MotDePasse


class ProfilModifie(Schema):
    nom: Nom
    engin: TypeEngin


class Consentement(Schema):
    accord: bool


class Fermeture(Schema):
    mot_de_passe: MotDePasse


class Profil(Schema):
    id: uuid.UUID
    nom: str
    # Vide pour un compte ouvert avec un téléphone, depuis l'application Flutter.
    email: str | None
    engin: TypeEngin
    consentement_gps: bool
    date_consentement: datetime | None


class Connexion(Schema):
    jeton: str
    livreur: Profil


def noter_consentement(livreur: Livreur, accord: bool) -> None:
    if accord != livreur.consentement_gps:
        livreur.consentement_gps = accord
        livreur.date_consentement = datetime.now(UTC) if accord else None


@routeur.post("/inscription", status_code=201, responses=reponses_erreur(409))
def s_inscrire(donnees: Inscription, session: SessionBase) -> Connexion:
    livreur = Livreur(
        nom=donnees.nom,
        email=donnees.email,
        mot_de_passe_hache=hacher_mot_de_passe(donnees.mot_de_passe),
        engin=donnees.engin,
        consentement_gps=False,
    )
    noter_consentement(livreur, donnees.consentement_gps)
    session.add(livreur)
    try:
        session.flush()
    except IntegrityError as erreur:
        # La base tranche, même si deux inscriptions arrivent en même temps.
        session.rollback()
        raise ErreurApi(
            409, "email_deja_pris", "Un compte existe déjà avec cette adresse email."
        ) from erreur
    jeton = ouvrir_session(session, livreur)
    session.commit()
    return Connexion(jeton=jeton, livreur=Profil.model_validate(livreur))


@routeur.post("/connexion", responses=reponses_erreur(401, 403, 429))
def se_connecter(donnees: Identifiants, session: SessionBase) -> Connexion:
    refuser_si_trop_d_essais(session, donnees.email)
    livreur = session.scalar(
        select(Livreur).where(func.lower(Livreur.email) == donnees.email)
    )
    hachage = livreur.mot_de_passe_hache if livreur else None
    if not mot_de_passe_correct(hachage, donnees.mot_de_passe) or livreur is None:
        noter_echec(session, donnees.email)
        session.commit()
        raise ErreurApi(
            401, "identifiants_invalides", "Email ou mot de passe incorrect."
        )
    oublier_echecs(session, donnees.email)
    refuser_si_suspendu(livreur)
    jeton = ouvrir_session(session, livreur)
    session.commit()
    return Connexion(jeton=jeton, livreur=Profil.model_validate(livreur))


@routeur.post("/deconnexion", status_code=204, responses=reponses_erreur(401))
def se_deconnecter(ouverte: SessionOuverte, session: SessionBase) -> None:
    session.delete(ouverte)
    session.commit()


@routeur.get("/moi", responses=reponses_erreur(401, 403))
def consulter_profil(livreur: LivreurConnecte) -> Profil:
    return Profil.model_validate(livreur)


@routeur.put("/moi", responses=reponses_erreur(401, 403))
def modifier_profil(
    donnees: ProfilModifie, livreur: LivreurConnecte, session: SessionBase
) -> Profil:
    livreur.nom = donnees.nom
    livreur.engin = donnees.engin
    session.commit()
    return Profil.model_validate(livreur)


@routeur.put("/moi/consentement", responses=reponses_erreur(401, 403))
def modifier_consentement(
    donnees: Consentement, livreur: LivreurConnecte, session: SessionBase
) -> Profil:
    """Donne ou retire l'accord à la géolocalisation (EF1.4)."""
    noter_consentement(livreur, donnees.accord)
    session.commit()
    return Profil.model_validate(livreur)


@routeur.post("/moi/fermeture", status_code=204, responses=reponses_erreur(401, 403, 429))
def fermer_compte(
    donnees: Fermeture, livreur: LivreurConnecte, session: SessionBase
) -> None:
    email = livreur.email or livreur.telephone or ""
    refuser_si_trop_d_essais(session, email)
    if not mot_de_passe_correct(livreur.mot_de_passe_hache, donnees.mot_de_passe):
        noter_echec(session, email)
        session.commit()
        raise ErreurApi(403, "mot_de_passe_incorrect", "Mot de passe incorrect.")
    effacer_le_compte(session, livreur)
    session.commit()


def effacer_le_compte(session: Session, livreur: Livreur) -> None:
    """Efface l'identité du livreur, ses lieux et ses trajets.

    Restent ses signalements et les chiffres de ses tournées, sans lien avec elle.
    """
    maintenant = datetime.now(UTC)
    session.execute(
        update(Tournee)
        .where(
            Tournee.livreur_id == livreur.id, Tournee.statut != StatutTournee.ARCHIVEE
        )
        .values(statut=StatutTournee.ARCHIVEE, date_fin=maintenant)
    )
    effacer_les_lieux(session, Tournee.livreur_id == livreur.id)
    session.execute(
        update(DecisionCompte)
        .where(DecisionCompte.livreur_id == livreur.id)
        .values(motif=None)
    )
    session.execute(delete(CodeOtp).where(CodeOtp.livreur_id == livreur.id))
    for identifiant in filter(None, (livreur.email, livreur.telephone)):
        oublier_echecs(session, identifiant)
    fermer_sessions(session, livreur)
    livreur.nom = livreur.email = livreur.telephone = None
    livreur.mot_de_passe_hache = livreur.version_consentement = None
    livreur.date_fermeture = maintenant
    noter_consentement(livreur, False)
