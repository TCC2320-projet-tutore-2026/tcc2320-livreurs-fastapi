"""Seul point d'envoi des emails, par le compte Gmail du projet."""

import logging
import smtplib
from email.message import EmailMessage

from app.configuration import obtenir_configuration

journal = logging.getLogger(__name__)

SERVEUR = "smtp.gmail.com"
PORT = 465
DELAI_MAX_S = 20


def envoyer(destinataire: str, sujet: str, texte: str) -> None:
    """À lancer en tâche de fond : l'envoi est lent et son échec ne peut qu'être noté."""
    configuration = obtenir_configuration()
    if not configuration.gmail_adresse:
        journal.warning("Email non envoyé : aucun compte Gmail n'est réglé")
        return
    message = EmailMessage()
    message["From"] = f"Livraisons Lomé <{configuration.gmail_adresse}>"
    message["To"] = destinataire
    message["Subject"] = sujet
    message.set_content(texte)
    try:
        with smtplib.SMTP_SSL(SERVEUR, PORT, timeout=DELAI_MAX_S) as serveur:
            serveur.login(
                configuration.gmail_adresse,
                configuration.gmail_mot_de_passe.get_secret_value(),
            )
            serveur.send_message(message)
    except OSError as erreur:  # smtplib.SMTPException en fait partie
        # Le détail de l'erreur peut contenir l'adresse du destinataire.
        journal.error("Email non envoyé : %s", type(erreur).__name__)
