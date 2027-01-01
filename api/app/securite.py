"""Mots de passe, jetons de connexion et contrôle d'accès."""

import secrets
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from hashlib import sha256
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.base import SessionBase
from app.enumerations import StatutCompte
from app.erreurs import ErreurApi
from app.modeles import (
    Administrateur,
    EchecConnexion,
    Livreur,
    SessionAdministrateur,
    SessionLivreur,
)

DUREE_SESSION = timedelta(days=30)
# Sous /v1, un jeton d'accès intercepté ne sert pas longtemps.
DUREE_ACCES = timedelta(minutes=15)
# Jamais prolongée : l'administration se fait sur un ordinateur, parfois partagé.
DUREE_SESSION_ADMINISTRATEUR = timedelta(hours=12)
ESSAIS_MAX = 5
FENETRE_ESSAIS = timedelta(minutes=15)

# Le minimum conseillé par l'OWASP : les valeurs par défaut demandent trois fois plus
# de mémoire, trop pour l'hébergement gratuit. Les anciens mots de passe restent lisibles.
_hacheur = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)
_porteur = HTTPBearer(
    auto_error=False, scheme_name="Livreur", description="Jeton reçu à la connexion"
)
_porteur_administrateur = HTTPBearer(
    auto_error=False,
    scheme_name="Administrateur",
    description="Jeton reçu par /administration/connexion",
)


def empreinte(valeur: str) -> str:
    return sha256(valeur.encode()).hexdigest()


def hacher_mot_de_passe(mot_de_passe: str) -> str:
    return _hacheur.hash(mot_de_passe)


@lru_cache
def _hachage_factice() -> str:
    return _hacheur.hash(secrets.token_urlsafe())


def mot_de_passe_correct(hachage: str | None, mot_de_passe: str) -> bool:
    """Sans hachage (email inconnu), prend le même temps pour ne pas trahir l'absence."""
    try:
        _hacheur.verify(hachage or _hachage_factice(), mot_de_passe)
    except VerifyMismatchError:
        return False
    return hachage is not None


def ouvrir_session(session: Session, livreur: Livreur) -> str:
    """Renvoie le jeton, qui n'est plus lisible ensuite."""
    maintenant = datetime.now(UTC)
    session.execute(
        delete(SessionLivreur).where(
            SessionLivreur.livreur_id == livreur.id,
            func.coalesce(
                SessionLivreur.renouvellement_expire_le, SessionLivreur.expire_le
            )
            <= maintenant,
        )
    )
    jeton = secrets.token_urlsafe(32)
    session.add(
        SessionLivreur(
            jeton_hache=empreinte(jeton),
            livreur_id=livreur.id,
            expire_le=maintenant + DUREE_SESSION,
        )
    )
    return jeton


def ouvrir_session_renouvelable(session: Session, livreur: Livreur) -> tuple[str, str]:
    """Renvoie le jeton d'accès, court, et celui de renouvellement."""
    acces = ouvrir_session(session, livreur)
    session.flush()
    renouvellement = secrets.token_urlsafe(32)
    ouverte = session.get_one(SessionLivreur, empreinte(acces))
    maintenant = datetime.now(UTC)
    ouverte.expire_le = maintenant + DUREE_ACCES
    ouverte.renouvellement_hache = empreinte(renouvellement)
    ouverte.renouvellement_expire_le = maintenant + DUREE_SESSION
    return acces, renouvellement


def renouveler_session(session: Session, renouvellement: str) -> str:
    """Renvoie un nouveau jeton d'accès ; l'ancien ne sert plus.

    Le jeton de renouvellement reste le même, prolongé : si la réponse se perd sur le
    réseau mobile, le téléphone peut redemander sans être déconnecté.
    """
    maintenant = datetime.now(UTC)
    ouverte = session.scalar(
        select(SessionLivreur)
        .where(
            SessionLivreur.renouvellement_hache == empreinte(renouvellement),
            SessionLivreur.renouvellement_expire_le > maintenant,
        )
        .with_for_update()
    )
    if ouverte is None:
        raise ErreurApi(401, "session_expiree", "Reconnectez-vous.")
    refuser_si_suspendu(session.get_one(Livreur, ouverte.livreur_id))
    acces = secrets.token_urlsafe(32)
    ouverte.jeton_hache = empreinte(acces)
    ouverte.expire_le = maintenant + DUREE_ACCES
    ouverte.renouvellement_expire_le = maintenant + DUREE_SESSION
    return acces


def fermer_sessions(
    session: Session, livreur: Livreur, sauf: SessionLivreur | None = None
) -> None:
    conditions = [SessionLivreur.livreur_id == livreur.id]
    if sauf is not None:
        conditions.append(SessionLivreur.jeton_hache != sauf.jeton_hache)
    session.execute(delete(SessionLivreur).where(*conditions))


def ouvrir_session_administrateur(
    session: Session, administrateur: Administrateur
) -> str:
    maintenant = datetime.now(UTC)
    session.execute(
        delete(SessionAdministrateur).where(
            SessionAdministrateur.expire_le <= maintenant
        )
    )
    jeton = secrets.token_urlsafe(32)
    session.add(
        SessionAdministrateur(
            jeton_hache=empreinte(jeton),
            administrateur_id=administrateur.id,
            expire_le=maintenant + DUREE_SESSION_ADMINISTRATEUR,
        )
    )
    return jeton


def fermer_sessions_administrateur(
    session: Session, administrateur: Administrateur
) -> None:
    session.execute(
        delete(SessionAdministrateur).where(
            SessionAdministrateur.administrateur_id == administrateur.id
        )
    )


def verrouiller_email(session: Session, email: str) -> None:
    """Traite une demande à la fois par email, jusqu'à la fin de la transaction.

    Sans cela, des demandes simultanées contourneraient les limites d'essais.
    """
    session.execute(select(func.pg_advisory_xact_lock(func.hashtext(empreinte(email)))))


def refuser_si_trop_d_essais(session: Session, email: str) -> None:
    """À appeler avant de vérifier un mot de passe."""
    verrouiller_email(session, email)
    limite = datetime.now(UTC) - FENETRE_ESSAIS
    session.execute(delete(EchecConnexion).where(EchecConnexion.horodatage < limite))
    echecs = session.scalar(
        select(func.count())
        .select_from(EchecConnexion)
        .where(EchecConnexion.email_hache == empreinte(email))
    )
    if echecs is not None and echecs >= ESSAIS_MAX:
        raise ErreurApi(
            429,
            "trop_d_essais",
            "Trop d'essais. Réessayez dans quelques minutes.",
            {"Retry-After": str(int(FENETRE_ESSAIS.total_seconds()))},
        )


def noter_echec(session: Session, email: str) -> None:
    session.add(EchecConnexion(email_hache=empreinte(email)))


def oublier_echecs(session: Session, email: str) -> None:
    session.execute(
        delete(EchecConnexion).where(EchecConnexion.email_hache == empreinte(email))
    )


def refuser_si_suspendu(livreur: Livreur) -> None:
    if livreur.statut_compte == StatutCompte.SUSPENDU:
        raise ErreurApi(
            403,
            "compte_suspendu",
            f"Votre compte est suspendu. Motif : {livreur.motif_suspension}",
        )


def _non_connecte() -> ErreurApi:
    return ErreurApi(
        401,
        "non_connecte",
        "Vous devez être connecté.",
        {"WWW-Authenticate": "Bearer"},
    )


def _session_ouverte(
    session: SessionBase,
    acces: Annotated[HTTPAuthorizationCredentials | None, Depends(_porteur)],
) -> SessionLivreur:
    maintenant = datetime.now(UTC)
    ouverte = acces and session.get(SessionLivreur, empreinte(acces.credentials))
    if not ouverte or ouverte.expire_le <= maintenant:
        raise _non_connecte()
    # Un livreur qui utilise l'application n'a jamais à se reconnecter.
    if (
        ouverte.renouvellement_hache is None
        and ouverte.expire_le - maintenant < DUREE_SESSION / 2
    ):
        ouverte.expire_le = maintenant + DUREE_SESSION
        session.commit()
    return ouverte


SessionOuverte = Annotated[SessionLivreur, Depends(_session_ouverte)]


def _livreur_connecte(session: SessionBase, ouverte: SessionOuverte) -> Livreur:
    """Relu à chaque requête : une suspension prend effet aussitôt (EF1.5)."""
    livreur = session.get_one(Livreur, ouverte.livreur_id)
    refuser_si_suspendu(livreur)
    return livreur


LivreurConnecte = Annotated[Livreur, Depends(_livreur_connecte)]


def _livreur_localise(livreur: LivreurConnecte) -> Livreur:
    if not livreur.consentement_gps:
        raise ErreurApi(
            403,
            "consentement_requis",
            "Autorisez la géolocalisation dans votre profil pour continuer.",
        )
    return livreur


# Pour ce qui reçoit la position du livreur : calcul et signalement (EF1.4).
LivreurLocalise = Annotated[Livreur, Depends(_livreur_localise)]


def _session_administrateur(
    session: SessionBase,
    acces: Annotated[
        HTTPAuthorizationCredentials | None, Depends(_porteur_administrateur)
    ],
) -> SessionAdministrateur:
    ouverte = acces and session.get(SessionAdministrateur, empreinte(acces.credentials))
    if not ouverte or ouverte.expire_le <= datetime.now(UTC):
        raise _non_connecte()
    return ouverte


SessionAdministrateurOuverte = Annotated[
    SessionAdministrateur, Depends(_session_administrateur)
]


def _administrateur_connecte(
    session: SessionBase, ouverte: SessionAdministrateurOuverte
) -> Administrateur:
    return session.get_one(Administrateur, ouverte.administrateur_id)


# Le jeton d'un livreur n'ouvre rien ici : les deux sortes de sessions ont chacune leur table.
AdministrateurConnecte = Annotated[Administrateur, Depends(_administrateur_connecte)]
