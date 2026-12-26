"""Crée un compte administrateur, ou change son mot de passe.

    python -m app.administrateur

Pour le premier compte. Les suivants sont invités depuis la page d'administration.
"""

import sys
from getpass import getpass

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.base import obtenir_moteur
from app.erreurs import message_validation
from app.modeles import Administrateur
from app.schemas import Email, Nom, NouveauMotDePasse, Schema
from app.securite import fermer_sessions_administrateur, hacher_mot_de_passe


class NouvelAdministrateur(Schema):
    nom: Nom
    email: Email
    mot_de_passe: NouveauMotDePasse


def enregistrer_administrateur(session: Session, donnees: NouvelAdministrateur) -> bool:
    """Renvoie faux si le compte existait déjà : son mot de passe est alors remplacé."""
    administrateur = session.scalar(
        select(Administrateur).where(func.lower(Administrateur.email) == donnees.email)
    )
    nouveau = administrateur is None
    if administrateur is None:
        administrateur = Administrateur(email=donnees.email)
        session.add(administrateur)
    else:
        fermer_sessions_administrateur(session, administrateur)
    administrateur.nom = donnees.nom
    administrateur.mot_de_passe_hache = hacher_mot_de_passe(donnees.mot_de_passe)
    session.flush()
    return nouveau


def main() -> None:
    nom = input("Nom : ")
    email = input("Email : ")
    # Rien ne s'affiche pendant la saisie, et rien ne reste dans l'historique du terminal.
    mot_de_passe = getpass("Mot de passe (8 caractères au moins) : ")
    if getpass("Le même, une seconde fois : ") != mot_de_passe:
        sys.exit("Les deux mots de passe sont différents. Rien n'est changé.")
    try:
        donnees = NouvelAdministrateur(nom=nom, email=email, mot_de_passe=mot_de_passe)
    except ValidationError as erreur:
        lignes = [
            f"- {detail['loc'][0]} : {message_validation(dict(detail))}"
            for detail in erreur.errors()
        ]
        sys.exit("\n".join(["Rien n'est changé.", *lignes]))
    with Session(obtenir_moteur()) as session:
        nouveau = enregistrer_administrateur(session, donnees)
        session.commit()
    if nouveau:
        print("Compte administrateur créé.")
    else:
        print("Ce compte existait déjà : son mot de passe est remplacé.")


if __name__ == "__main__":
    main()
