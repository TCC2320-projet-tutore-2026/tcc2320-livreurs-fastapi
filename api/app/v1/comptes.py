"""Compte du livreur dans l'application Flutter : téléphone et jetons renouvelables (SS1)."""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks
from pydantic import AwareDatetime, Field
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.base import SessionBase
from app.codes import creer_un_code, texte_du_code, utiliser_le_code
from app.configuration import obtenir_configuration
from app.courriels import envoyer
from app.enumerations import (
    StatutCompte,
    StatutLivraison,
    StatutTournee,
    TypeDecision,
    TypeEngin,
)
from app.erreurs import ErreurApi, reponses_erreur
from app.modeles import (
    DecisionCompte,
    Livreur,
    Parametres,
    PointLivraison,
    SessionLivreur,
    Tournee,
)
from app.routes.comptes import MotDePasse, effacer_le_compte, noter_consentement
from app.routes.mot_de_passe import SUJET
from app.schemas import Email, Nom, NouveauMotDePasse, Texte
from app.securite import (
    LivreurConnecte,
    SessionOuverte,
    empreinte,
    fermer_sessions,
    hacher_mot_de_passe,
    mot_de_passe_correct,
    noter_echec,
    oublier_echecs,
    ouvrir_session_renouvelable,
    refuser_si_trop_d_essais,
    renouveler_session,
    verrouiller_email,
)
from app.v1.schemas import Engin, SchemaV1, Telephone, code_engin

# Texte montré par l'écran de consentement : la changer le fait redemander.
VERSION_CONSENTEMENT = "2026-12"
# L'écart au chemin doit être constaté plusieurs fois de suite avant un recalcul.
LECTURES_ECART = 3

routeur = APIRouter(tags=["Application Flutter : compte"])


class Identifiants(SchemaV1):
    telephone: Telephone
    mot_de_passe: MotDePasse


class Inscription(SchemaV1):
    nom: Nom
    telephone: Telephone
    mot_de_passe: NouveauMotDePasse
    engin: Engin
    email: Email | None = Field(
        default=None, description="Sert seulement à retrouver son mot de passe"
    )


class DemandeCode(SchemaV1):
    telephone: Telephone


class Reinitialisation(SchemaV1):
    telephone: Telephone
    code: Annotated[str, Field(pattern=r"^[0-9]{6}$")]
    nouveau_mot_de_passe: NouveauMotDePasse


class Renouvellement(SchemaV1):
    jeton_renouvellement: Annotated[str, Field(max_length=200)]


class Deconnexion(SchemaV1):
    jeton_renouvellement: Annotated[str, Field(max_length=200)] | None = None


class Jetons(SchemaV1):
    jeton_acces: str
    jeton_renouvellement: str


class Profil(SchemaV1):
    id: uuid.UUID
    nom: str
    telephone: str = Field(description="Vide pour un compte ouvert avec un email")
    email: str | None
    engin: Engin
    statut: Literal["actif", "suspendu"]
    date_consentement: datetime | None
    version_consentement: str | None
    motif_suspension: str | None
    date_suspension: datetime | None


class Connexion(Jetons):
    livreur: Profil


class ProfilModifie(SchemaV1):
    nom: Nom | None = None
    telephone: Telephone | None = None
    email: Email | None = Field(default=None, description="`null` le retire")
    engin: Engin | None = None
    mot_de_passe_actuel: MotDePasse | None = Field(
        default=None, description="Obligatoire pour changer de numéro ou d'email"
    )


class ChangementMotDePasse(SchemaV1):
    mot_de_passe_actuel: MotDePasse
    nouveau_mot_de_passe: NouveauMotDePasse


class Consentement(SchemaV1):
    version: Annotated[Texte, Field(max_length=20)]
    date: AwareDatetime | None = Field(
        default=None, description="Ignorée : l'heure du serveur fait foi"
    )


class Fermeture(SchemaV1):
    mot_de_passe: MotDePasse


class ReglagesTelephone(SchemaV1):
    ecart_recalcul_m: int
    lectures_ecart: int
    temps_calcul_max_s: int
    version_min_android: int
    version_texte_consentement: str


class Jour(SchemaV1):
    date: date
    colis: int


class Resume(SchemaV1):
    colis_livres: int
    distance_km: float
    tournees: int
    jours: list[Jour]


def date_de_suspension(session: Session, livreur: Livreur) -> datetime | None:
    if livreur.statut_compte != StatutCompte.SUSPENDU:
        return None
    return session.scalar(
        select(func.max(DecisionCompte.prise_le)).where(
            DecisionCompte.livreur_id == livreur.id,
            DecisionCompte.type == TypeDecision.SUSPENSION,
        )
    )


def _profil(session: Session, livreur: Livreur) -> Profil:
    suspendu = livreur.statut_compte == StatutCompte.SUSPENDU
    return Profil(
        id=livreur.id,
        nom=livreur.nom or "",
        telephone=livreur.telephone or "",
        email=livreur.email,
        engin=code_engin(livreur.engin),
        statut="suspendu" if suspendu else "actif",
        # Donné à l'ancienne application, l'accord n'a pas de version : on le redemande.
        date_consentement=livreur.date_consentement,
        version_consentement=livreur.version_consentement,
        motif_suspension=livreur.motif_suspension,
        date_suspension=date_de_suspension(session, livreur),
    )


def _connecter(session: Session, livreur: Livreur) -> Connexion:
    acces, renouvellement = ouvrir_session_renouvelable(session, livreur)
    session.commit()
    return Connexion(
        jeton_acces=acces,
        jeton_renouvellement=renouvellement,
        livreur=_profil(session, livreur),
    )


def _champ_invalide(champ: str, message: str) -> ErreurApi:
    return ErreurApi(422, "donnees_invalides", message, champs={champ: message})


def _enregistrer(session: Session) -> None:
    """La base tranche, même si deux demandes arrivent en même temps."""
    try:
        session.flush()
    except IntegrityError as erreur:
        session.rollback()
        if "uq_livreur_email" in str(erreur.orig):
            raise _champ_invalide("email", "Cet email a déjà un compte.") from erreur
        raise _champ_invalide("telephone", "Ce numéro a déjà un compte.") from erreur


def _verifier_le_mot_de_passe(
    session: Session,
    livreur: Livreur,
    mot_de_passe: str | None,
    champ: str = "mot_de_passe_actuel",
) -> None:
    compteur = livreur.telephone or livreur.email or ""
    refuser_si_trop_d_essais(session, compteur)
    if not mot_de_passe_correct(livreur.mot_de_passe_hache, mot_de_passe or ""):
        noter_echec(session, compteur)
        session.commit()
        raise _champ_invalide(champ, "Ce mot de passe est incorrect.")
    oublier_echecs(session, compteur)


@routeur.post("/auth/inscription", status_code=201)
def s_inscrire(donnees: Inscription, session: SessionBase) -> Connexion:
    """Sans consentement à la géolocalisation : l'écran suivant le demande."""
    livreur = Livreur(
        nom=donnees.nom,
        telephone=donnees.telephone,
        email=donnees.email,
        mot_de_passe_hache=hacher_mot_de_passe(donnees.mot_de_passe),
        engin=TypeEngin(donnees.engin.upper()),
        consentement_gps=False,
    )
    session.add(livreur)
    _enregistrer(session)
    return _connecter(session, livreur)


@routeur.post("/auth/connexion", responses=reponses_erreur(401, 429))
def se_connecter(donnees: Identifiants, session: SessionBase) -> Connexion:
    """Un compte suspendu se connecte aussi, mais n'y lit que le motif et la date."""
    refuser_si_trop_d_essais(session, donnees.telephone)
    livreur = session.scalar(
        select(Livreur).where(Livreur.telephone == donnees.telephone)
    )
    hachage = livreur.mot_de_passe_hache if livreur else None
    if not mot_de_passe_correct(hachage, donnees.mot_de_passe) or livreur is None:
        noter_echec(session, donnees.telephone)
        session.commit()
        raise ErreurApi(
            401, "identifiants_invalides", "Numéro ou mot de passe incorrect."
        )
    oublier_echecs(session, donnees.telephone)
    return _connecter(session, livreur)


@routeur.post("/auth/renouveler", responses=reponses_erreur(401, 403))
def renouveler(donnees: Renouvellement, session: SessionBase) -> Jetons:
    acces = renouveler_session(session, donnees.jeton_renouvellement)
    session.commit()
    return Jetons(jeton_acces=acces, jeton_renouvellement=donnees.jeton_renouvellement)


@routeur.post("/auth/deconnexion", status_code=204)
def se_deconnecter(donnees: Deconnexion, session: SessionBase) -> None:
    """Ouverte sans jeton d'accès, qui a pu expirer : celui de renouvellement suffit."""
    if donnees.jeton_renouvellement:
        session.execute(
            delete(SessionLivreur).where(
                SessionLivreur.renouvellement_hache
                == empreinte(donnees.jeton_renouvellement)
            )
        )
        session.commit()


def _du_telephone(session: Session, telephone: str) -> Livreur | None:
    """Verrouille aussi l'email : l'ancienne application compte les mêmes codes."""
    livreur = session.scalar(select(Livreur).where(Livreur.telephone == telephone))
    verrouiller_email(session, livreur and livreur.email or telephone)
    return livreur


@routeur.post("/auth/mot-de-passe/code", status_code=204)
def demander_un_code(
    donnees: DemandeCode, session: SessionBase, taches: BackgroundTasks
) -> None:
    """Envoie un code à l'email du compte. La réponse est la même s'il n'en a pas, si le
    numéro est inconnu ou si trop de codes ont été demandés."""
    livreur = _du_telephone(session, donnees.telephone)
    email = livreur.email if livreur else None
    if (code := creer_un_code(session, livreur if email else None)) and email:
        taches.add_task(envoyer, email, SUJET, texte_du_code(code))
    session.commit()


@routeur.post("/auth/mot-de-passe", status_code=204, responses=reponses_erreur(400))
def reinitialiser_le_mot_de_passe(
    donnees: Reinitialisation, session: SessionBase
) -> None:
    """Déconnecte tous les téléphones du livreur."""
    livreur = _du_telephone(session, donnees.telephone)
    livreur = utiliser_le_code(session, livreur, donnees.code)
    livreur.mot_de_passe_hache = hacher_mot_de_passe(donnees.nouveau_mot_de_passe)
    fermer_sessions(session, livreur)
    for identifiant in filter(None, (livreur.email, livreur.telephone)):
        oublier_echecs(session, identifiant)
    session.commit()


@routeur.get("/config", responses=reponses_erreur(401, 403))
def lire_les_reglages(_: SessionOuverte, session: SessionBase) -> ReglagesTelephone:
    parametres = session.get_one(Parametres, 1)
    return ReglagesTelephone(
        ecart_recalcul_m=parametres.ecart_max_metres,
        lectures_ecart=LECTURES_ECART,
        temps_calcul_max_s=parametres.temps_calcul_max_s,
        version_min_android=obtenir_configuration().version_min_android,
        version_texte_consentement=VERSION_CONSENTEMENT,
    )


@routeur.get("/moi", responses=reponses_erreur(401))
def consulter_profil(ouverte: SessionOuverte, session: SessionBase) -> Profil:
    """Répond aussi à un compte suspendu, pour lui montrer le motif (EF1.5)."""
    return _profil(session, session.get_one(Livreur, ouverte.livreur_id))


@routeur.patch("/moi", responses=reponses_erreur(401, 403, 429))
def modifier_profil(
    donnees: ProfilModifie, livreur: LivreurConnecte, session: SessionBase
) -> Profil:
    telephone = donnees.telephone or livreur.telephone
    email = donnees.email if "email" in donnees.model_fields_set else livreur.email
    if (telephone, email) != (livreur.telephone, livreur.email):
        # Ils ouvrent le compte : un téléphone prêté ne suffit pas à les changer.
        _verifier_le_mot_de_passe(session, livreur, donnees.mot_de_passe_actuel)
        livreur.telephone, livreur.email = telephone, email
    if donnees.nom:
        livreur.nom = donnees.nom
    if donnees.engin:
        livreur.engin = TypeEngin(donnees.engin.upper())
    _enregistrer(session)
    session.commit()
    return _profil(session, livreur)


@routeur.post(
    "/moi/mot-de-passe", status_code=204, responses=reponses_erreur(401, 403, 429)
)
def changer_le_mot_de_passe(
    donnees: ChangementMotDePasse,
    livreur: LivreurConnecte,
    ouverte: SessionOuverte,
    session: SessionBase,
) -> None:
    """Déconnecte les autres téléphones, pas celui-ci."""
    _verifier_le_mot_de_passe(session, livreur, donnees.mot_de_passe_actuel)
    livreur.mot_de_passe_hache = hacher_mot_de_passe(donnees.nouveau_mot_de_passe)
    fermer_sessions(session, livreur, sauf=ouverte)
    session.commit()


@routeur.post("/moi/consentement", responses=reponses_erreur(401, 403))
def consentir(
    donnees: Consentement, livreur: LivreurConnecte, session: SessionBase
) -> Profil:
    livreur.consentement_gps = True
    livreur.version_consentement = donnees.version
    livreur.date_consentement = datetime.now(UTC)
    session.commit()
    return _profil(session, livreur)


@routeur.delete("/moi/consentement", responses=reponses_erreur(401, 403))
def retirer_son_accord(livreur: LivreurConnecte, session: SessionBase) -> Profil:
    """Plus de calcul, de guidage ni de signalement tant qu'il n'est pas redonné."""
    noter_consentement(livreur, False)
    livreur.version_consentement = None
    session.commit()
    return _profil(session, livreur)


@routeur.post("/moi/fermeture", status_code=204, responses=reponses_erreur(401, 403, 429))
def fermer_son_compte(
    donnees: Fermeture, livreur: LivreurConnecte, session: SessionBase
) -> None:
    """Définitif : voir `effacer_le_compte`."""
    _verifier_le_mot_de_passe(session, livreur, donnees.mot_de_passe, "mot_de_passe")
    effacer_le_compte(session, livreur)
    session.commit()


@routeur.get("/moi/resume", responses=reponses_erreur(401, 403))
def resumer(
    livreur: LivreurConnecte,
    session: SessionBase,
    periode: Literal["semaine", "mois", "tout"] = "semaine",
) -> Resume:
    """Tournées terminées dans la période, jour par jour, sans trou."""
    aujourd_hui = datetime.now(UTC).date()
    conditions = [
        Tournee.livreur_id == livreur.id,
        Tournee.statut == StatutTournee.ARCHIVEE,
        Tournee.points.any(),
    ]
    premier = None
    if periode != "tout":
        premier = aujourd_hui - timedelta(days=6 if periode == "semaine" else 29)
        conditions.append(Tournee.date_fin >= datetime.combine(premier, time(), UTC))
    tournees, distance = session.execute(
        select(
            func.count(), func.coalesce(func.sum(Tournee.distance_parcourue_km), 0)
        ).where(*conditions)
    ).one()
    jour = func.date(func.timezone("UTC", Tournee.date_fin))
    livres: dict[date, int] = dict(
        session.execute(
            select(jour, func.count())
            .join(Tournee.points)
            .where(*conditions, PointLivraison.statut == StatutLivraison.LIVRE)
            .group_by(jour)
        ).all()
    )
    premier = premier or min(livres, default=aujourd_hui)
    jours = [premier + timedelta(days=n) for n in range((aujourd_hui - premier).days + 1)]
    return Resume(
        colis_livres=sum(livres.values()),
        distance_km=round(distance, 1),
        tournees=tournees,
        jours=[Jour(date=j, colis=livres.get(j, 0)) for j in jours],
    )
