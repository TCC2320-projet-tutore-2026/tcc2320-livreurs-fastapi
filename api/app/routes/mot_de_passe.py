"""Mot de passe oublié : un code envoyé par email permet d'en choisir un nouveau."""

import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks
from pydantic import Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.base import SessionBase
from app.courriels import envoyer
from app.erreurs import ErreurApi, reponses_erreur
from app.modeles import CodeOtp, Livreur
from app.schemas import Email, NouveauMotDePasse, Schema
from app.securite import (
    fermer_sessions,
    hacher_mot_de_passe,
    mot_de_passe_correct,
    oublier_echecs,
    verrouiller_email,
)

DUREE_CODE = timedelta(minutes=15)
ESSAIS_PAR_CODE = 5
DELAI_ENTRE_CODES = timedelta(minutes=1)
CODES_PAR_HEURE = 5

routeur = APIRouter(prefix="/mot-de-passe", tags=["Mot de passe oublié"])


class DemandeCode(Schema):
    email: Email


class Reinitialisation(Schema):
    email: Email
    code: Annotated[str, Field(pattern=r"^[0-9]{6}$")]
    mot_de_passe: NouveauMotDePasse


def _livreur(session: Session, email: str) -> Livreur | None:
    return session.scalar(select(Livreur).where(func.lower(Livreur.email) == email))


def _dernier_code(session: Session, livreur: Livreur) -> CodeOtp | None:
    return session.scalar(
        select(CodeOtp)
        .where(CodeOtp.livreur_id == livreur.id)
        .order_by(CodeOtp.cree_le.desc())
        .limit(1)
    )


def _peut_recevoir_un_code(
    session: Session, livreur: Livreur, maintenant: datetime
) -> bool:
    dernier = _dernier_code(session, livreur)
    if dernier and dernier.cree_le > maintenant - DELAI_ENTRE_CODES:
        return False
    recents = session.scalar(
        select(func.count())
        .select_from(CodeOtp)
        .where(CodeOtp.livreur_id == livreur.id)
    )
    return (recents or 0) < CODES_PAR_HEURE


@routeur.post("/code", status_code=204)
def demander_un_code(
    donnees: DemandeCode, session: SessionBase, taches: BackgroundTasks
) -> None:
    """Envoie un code à 6 chiffres, valable 15 minutes.

    La réponse est toujours la même, que l'email soit inconnu ou que la limite d'un
    code par minute et de cinq par heure soit atteinte.
    """
    verrouiller_email(session, donnees.email)
    maintenant = datetime.now(UTC)
    session.execute(
        delete(CodeOtp).where(CodeOtp.cree_le <= maintenant - timedelta(hours=1))
    )
    code = f"{secrets.randbelow(1_000_000):06}"
    # Haché même pour un email inconnu, pour que la durée ne trahisse rien.
    code_hache = hacher_mot_de_passe(code)
    livreur = _livreur(session, donnees.email)
    if livreur and _peut_recevoir_un_code(session, livreur, maintenant):
        session.add(
            CodeOtp(
                livreur_id=livreur.id,
                code_hache=code_hache,
                cree_le=maintenant,
                expire_le=maintenant + DUREE_CODE,
            )
        )
        # Sans le nom : n'importe qui peut inscrire l'adresse d'un autre avec un faux nom.
        taches.add_task(
            envoyer,
            donnees.email,
            "Votre code pour changer de mot de passe",
            f"Bonjour,\n\nVotre code est : {code}\n\n"
            f"Il est valable {DUREE_CODE.seconds // 60} minutes. "
            "Ne le donnez à personne.\n\n"
            "Si vous n'avez rien demandé, ignorez cet email : "
            "votre mot de passe ne change pas.\n",
        )
    session.commit()


@routeur.post("", status_code=204, responses=reponses_erreur(400))
def changer_le_mot_de_passe(donnees: Reinitialisation, session: SessionBase) -> None:
    """Change le mot de passe et déconnecte tous les téléphones du livreur."""
    verrouiller_email(session, donnees.email)
    maintenant = datetime.now(UTC)
    livreur = _livreur(session, donnees.email)
    # Seul le dernier code envoyé compte.
    code = _dernier_code(session, livreur) if livreur else None
    if code and (
        code.utilise_le or code.expire_le <= maintenant or code.essais >= ESSAIS_PAR_CODE
    ):
        code = None
    correct = mot_de_passe_correct(code.code_hache if code else None, donnees.code)
    if not correct or code is None or livreur is None:
        if code:
            code.essais += 1
        session.commit()
        raise ErreurApi(
            400, "code_invalide", "Code incorrect ou expiré. Demandez-en un nouveau."
        )
    code.utilise_le = maintenant
    livreur.mot_de_passe_hache = hacher_mot_de_passe(donnees.mot_de_passe)
    fermer_sessions(session, livreur)
    oublier_echecs(session, donnees.email)
    session.commit()
