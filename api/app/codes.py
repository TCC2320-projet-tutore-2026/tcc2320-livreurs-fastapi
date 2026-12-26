"""Codes à 6 chiffres envoyés par email pour choisir un mot de passe.

Communs aux livreurs et aux administrateurs. L'email doit être verrouillé avant l'appel.
"""

import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.orm import Session

from app.erreurs import ErreurApi
from app.modeles import Administrateur, CodeOtp, Livreur
from app.securite import hacher_mot_de_passe, mot_de_passe_correct

DUREE_CODE = timedelta(minutes=15)
ESSAIS_PAR_CODE = 5
DELAI_ENTRE_CODES = timedelta(minutes=1)
CODES_PAR_HEURE = 5

type Compte = Livreur | Administrateur


def _du_compte(compte: Compte) -> ColumnElement[bool]:
    if isinstance(compte, Livreur):
        return CodeOtp.livreur_id == compte.id
    return CodeOtp.administrateur_id == compte.id


def _dernier_code(session: Session, compte: Compte) -> CodeOtp | None:
    return session.scalar(
        select(CodeOtp)
        .where(_du_compte(compte))
        .order_by(CodeOtp.cree_le.desc())
        .limit(1)
    )


def _peut_recevoir_un_code(
    session: Session, compte: Compte, maintenant: datetime
) -> bool:
    dernier = _dernier_code(session, compte)
    if dernier and dernier.cree_le > maintenant - DELAI_ENTRE_CODES:
        return False
    recents = session.scalar(
        select(func.count())
        .select_from(CodeOtp)
        .where(_du_compte(compte), CodeOtp.cree_le > maintenant - timedelta(hours=1))
    )
    return (recents or 0) < CODES_PAR_HEURE


def creer_un_code(
    session: Session, compte: Compte | None, duree: timedelta = DUREE_CODE
) -> str | None:
    """Rien si le compte n'existe pas ou si la limite d'envois est atteinte."""
    maintenant = datetime.now(UTC)
    session.execute(
        delete(CodeOtp).where(
            CodeOtp.cree_le <= maintenant - timedelta(hours=1),
            CodeOtp.expire_le <= maintenant,
        )
    )
    code = f"{secrets.randbelow(1_000_000):06}"
    # Haché même sans compte, pour que la durée ne trahisse rien.
    code_hache = hacher_mot_de_passe(code)
    if compte is None or not _peut_recevoir_un_code(session, compte, maintenant):
        return None
    session.add(
        CodeOtp(
            livreur_id=compte.id if isinstance(compte, Livreur) else None,
            administrateur_id=compte.id if isinstance(compte, Administrateur) else None,
            code_hache=code_hache,
            cree_le=maintenant,
            expire_le=maintenant + duree,
        )
    )
    return code


def utiliser_le_code[C: (Livreur, Administrateur)](
    session: Session, compte: C | None, saisi: str
) -> C:
    """Renvoie le compte si le code est bon. Seul le dernier code envoyé compte."""
    maintenant = datetime.now(UTC)
    code = _dernier_code(session, compte) if compte else None
    if code and (
        code.utilise_le or code.expire_le <= maintenant or code.essais >= ESSAIS_PAR_CODE
    ):
        code = None
    correct = mot_de_passe_correct(code.code_hache if code else None, saisi)
    if not correct or code is None or compte is None:
        if code:
            code.essais += 1
        session.commit()
        raise ErreurApi(
            400, "code_invalide", "Code incorrect ou expiré. Demandez-en un nouveau."
        )
    code.utilise_le = maintenant
    return compte


def texte_du_code(code: str) -> str:
    return (
        f"Bonjour,\n\nVotre code est : {code}\n\n"
        f"Il est valable {DUREE_CODE.seconds // 60} minutes. "
        "Ne le donnez à personne.\n\n"
        "Si vous n'avez rien demandé, ignorez cet email : "
        "votre mot de passe ne change pas.\n"
    )
