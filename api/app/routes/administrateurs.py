"""Comptes des administrateurs : connexion, mot de passe, ajout et retrait.

Le premier se crée par la commande `python -m app.administrateur`. Ensuite, seul un
administrateur connecté peut en ajouter un autre.
"""

import uuid
from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.base import SessionBase
from app.codes import creer_un_code, texte_du_code, utiliser_le_code
from app.configuration import obtenir_configuration
from app.courriels import envoyer
from app.erreurs import ErreurApi, reponses_erreur
from app.modeles import Administrateur
from app.routes.comptes import Identifiants
from app.routes.mot_de_passe import SUJET, DemandeCode, Reinitialisation
from app.schemas import Email, Nom, Schema
from app.securite import (
    AdministrateurConnecte,
    SessionAdministrateurOuverte,
    fermer_sessions_administrateur,
    hacher_mot_de_passe,
    mot_de_passe_correct,
    noter_echec,
    oublier_echecs,
    ouvrir_session_administrateur,
    refuser_si_trop_d_essais,
    verrouiller_email,
)

# Un membre invité ne lit pas forcément ses emails dans le quart d'heure.
DUREE_INVITATION = timedelta(hours=24)

routeur = APIRouter(prefix="/administration", tags=["Administrateurs"])


class ProfilAdministrateur(Schema):
    id: uuid.UUID
    nom: str
    email: str


class ConnexionAdministrateur(Schema):
    jeton: str
    administrateur: ProfilAdministrateur


class MembreAdministrateur(ProfilAdministrateur):
    en_attente: bool


class Invitation(Schema):
    nom: Nom
    email: Email


def _compteur(email: str) -> str:
    """Compté à part : le livreur qui a la même adresse n'est pas bloqué."""
    return f"administrateur:{email}"


def _par_email(session: Session, email: str) -> Administrateur | None:
    return session.scalar(
        select(Administrateur).where(func.lower(Administrateur.email) == email)
    )


def _membre(administrateur: Administrateur) -> MembreAdministrateur:
    return MembreAdministrateur(
        id=administrateur.id,
        nom=administrateur.nom,
        email=administrateur.email,
        en_attente=administrateur.mot_de_passe_hache is None,
    )


@routeur.post("/connexion", responses=reponses_erreur(401, 429))
def se_connecter(donnees: Identifiants, session: SessionBase) -> ConnexionAdministrateur:
    compteur = _compteur(donnees.email)
    refuser_si_trop_d_essais(session, compteur)
    administrateur = _par_email(session, donnees.email)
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


@routeur.post("/mot-de-passe/code", status_code=204)
def demander_un_code(
    donnees: DemandeCode, session: SessionBase, taches: BackgroundTasks
) -> None:
    """Comme pour un livreur : la réponse ne dit pas si l'adresse est connue."""
    verrouiller_email(session, _compteur(donnees.email))
    if code := creer_un_code(session, _par_email(session, donnees.email)):
        taches.add_task(envoyer, donnees.email, SUJET, texte_du_code(code))
    session.commit()


@routeur.post("/mot-de-passe", status_code=204, responses=reponses_erreur(400))
def choisir_un_mot_de_passe(donnees: Reinitialisation, session: SessionBase) -> None:
    """Première connexion ou mot de passe oublié. Ferme les sessions ouvertes."""
    compteur = _compteur(donnees.email)
    verrouiller_email(session, compteur)
    administrateur = utiliser_le_code(
        session, _par_email(session, donnees.email), donnees.code
    )
    administrateur.mot_de_passe_hache = hacher_mot_de_passe(donnees.mot_de_passe)
    fermer_sessions_administrateur(session, administrateur)
    oublier_echecs(session, compteur)
    session.commit()


@routeur.get("/administrateurs", responses=reponses_erreur(401))
def consulter_les_administrateurs(
    _: AdministrateurConnecte, session: SessionBase
) -> list[MembreAdministrateur]:
    """`enAttente` : la personne n'a pas encore choisi son mot de passe."""
    requete = select(Administrateur).order_by(Administrateur.nom, Administrateur.id)
    return [_membre(administrateur) for administrateur in session.scalars(requete)]


@routeur.post("/administrateurs", status_code=201, responses=reponses_erreur(401, 409))
def ajouter_un_administrateur(
    donnees: Invitation,
    auteur: AdministrateurConnecte,
    session: SessionBase,
    taches: BackgroundTasks,
) -> MembreAdministrateur:
    """La personne reçoit un code par email et choisit elle-même son mot de passe."""
    nom_auteur = auteur.nom
    nouveau = Administrateur(nom=donnees.nom, email=donnees.email)
    session.add(nouveau)
    try:
        session.flush()
    except IntegrityError as erreur:
        session.rollback()
        raise ErreurApi(
            409, "email_deja_pris", "Cette adresse email a déjà un accès."
        ) from erreur
    code = creer_un_code(session, nouveau, DUREE_INVITATION)
    session.commit()
    taches.add_task(
        envoyer,
        donnees.email,
        "Votre accès à l'administration",
        f"Bonjour,\n\n{nom_auteur} vous donne accès à la page d'administration de "
        "l'application de livraison.\n\n"
        f"1. Ouvrez {obtenir_configuration().web_url}\n"
        "2. Choisissez « Première connexion ou mot de passe oublié », "
        "puis « J'ai déjà un code »\n"
        f"3. Entrez votre adresse email et ce code : {code}\n\n"
        f"Il est valable {DUREE_INVITATION.days * 24} heures. Passé ce délai, "
        "demandez-en un autre sur la même page. Ne le donnez à personne.\n",
    )
    return _membre(nouveau)


@routeur.delete(
    "/administrateurs/{administrateur_id}",
    status_code=204,
    responses=reponses_erreur(401, 404, 409),
)
def retirer_un_administrateur(
    administrateur_id: uuid.UUID, auteur: AdministrateurConnecte, session: SessionBase
) -> None:
    """Nul ne peut se retirer soi-même : il reste toujours au moins un administrateur."""
    if administrateur_id == auteur.id:
        raise ErreurApi(
            409, "retrait_de_soi", "Vous ne pouvez pas retirer votre propre accès."
        )
    auteur_id = auteur.id
    # Verrouillés ensemble : deux administrateurs ne peuvent pas se retirer l'un l'autre.
    restants = {
        administrateur.id: administrateur
        for administrateur in session.scalars(
            select(Administrateur).order_by(Administrateur.id).with_for_update()
        )
    }
    if auteur_id not in restants:
        raise ErreurApi(401, "non_connecte", "Vous devez être connecté.")
    if administrateur_id not in restants:
        raise ErreurApi(
            404, "administrateur_introuvable", "Cette personne n'est pas administratrice."
        )
    session.delete(restants[administrateur_id])
    session.commit()
