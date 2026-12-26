"""Mot de passe oublié : un code envoyé par email permet d'en choisir un nouveau."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.base import SessionBase
from app.codes import creer_un_code, texte_du_code, utiliser_le_code
from app.courriels import envoyer
from app.erreurs import reponses_erreur
from app.modeles import Livreur
from app.schemas import Email, NouveauMotDePasse, Schema
from app.securite import (
    fermer_sessions,
    hacher_mot_de_passe,
    oublier_echecs,
    verrouiller_email,
)

SUJET = "Votre code pour changer de mot de passe"

routeur = APIRouter(prefix="/mot-de-passe", tags=["Mot de passe oublié"])


class DemandeCode(Schema):
    email: Email


class Reinitialisation(Schema):
    email: Email
    code: Annotated[str, Field(pattern=r"^[0-9]{6}$")]
    mot_de_passe: NouveauMotDePasse


def _livreur(session: Session, email: str) -> Livreur | None:
    return session.scalar(select(Livreur).where(func.lower(Livreur.email) == email))


@routeur.post("/code", status_code=204)
def demander_un_code(
    donnees: DemandeCode, session: SessionBase, taches: BackgroundTasks
) -> None:
    """Envoie un code à 6 chiffres, valable 15 minutes.

    La réponse est toujours la même, que l'email soit inconnu ou que la limite d'un
    code par minute et de cinq par heure soit atteinte.
    """
    verrouiller_email(session, donnees.email)
    if code := creer_un_code(session, _livreur(session, donnees.email)):
        # Sans le nom : n'importe qui peut inscrire l'adresse d'un autre avec un faux nom.
        taches.add_task(envoyer, donnees.email, SUJET, texte_du_code(code))
    session.commit()


@routeur.post("", status_code=204, responses=reponses_erreur(400))
def changer_le_mot_de_passe(donnees: Reinitialisation, session: SessionBase) -> None:
    """Change le mot de passe et déconnecte tous les téléphones du livreur."""
    verrouiller_email(session, donnees.email)
    livreur = utiliser_le_code(session, _livreur(session, donnees.email), donnees.code)
    livreur.mot_de_passe_hache = hacher_mot_de_passe(donnees.mot_de_passe)
    fermer_sessions(session, livreur)
    oublier_echecs(session, donnees.email)
    session.commit()
