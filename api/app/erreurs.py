"""Toutes les erreurs de l'API sortent au même format, avec un message en français."""

import logging
from collections import deque
from datetime import UTC, datetime, timedelta
from traceback import format_tb
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import DBAPIError, OperationalError
from starlette.exceptions import HTTPException

journal = logging.getLogger(__name__)

# Instants des dernières pannes, pour la page de maintenance. Repart de zéro avec l'API.
_pannes: deque[datetime] = deque(maxlen=10_000)


def pannes_depuis(duree: timedelta) -> int:
    limite = datetime.now(UTC) - duree
    return sum(instant >= limite for instant in _pannes)


class ReponseErreur(BaseModel):
    code: str
    message: str
    champs: dict[str, str] = {}


def reponses_erreur(*statuts: int) -> dict[int | str, dict[str, Any]]:
    """Décrit dans la documentation les erreurs prévues d'une route."""
    return {statut: {"model": ReponseErreur} for statut in statuts}


class ErreurApi(Exception):
    """Erreur prévue, à lever depuis n'importe quelle partie de l'API."""

    def __init__(
        self,
        statut: int,
        code: str,
        message: str,
        entetes: dict[str, str] | None = None,
        champs: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.statut = statut
        self.code = code
        self.message = message
        self.entetes = entetes
        self.champs = champs


ERREURS_HTTP = {
    401: ("non_connecte", "Vous devez être connecté."),
    403: ("acces_refuse", "Vous n'avez pas accès à cette ressource."),
    404: ("introuvable", "Cette ressource n'existe pas."),
    405: ("methode_refusee", "Cette opération n'est pas possible ici."),
}

ERREUR_INTERNE = "Une erreur est survenue. Réessayez plus tard."

MESSAGES_VALIDATION = {
    "missing": "Ce champ est obligatoire.",
    "json_invalid": "Le contenu envoyé n'est pas du JSON valide.",
    "extra_forbidden": "Ce champ n'existe pas.",
    "enum": "Cette valeur n'est pas permise.",
    "string_type": "Ce champ doit être un texte.",
    "string_too_short": "Ce champ doit contenir au moins {min_length} caractère(s).",
    "string_too_long": "Ce champ doit contenir au plus {max_length} caractère(s).",
    "string_pattern_mismatch": "Ce champ n'a pas le bon format.",
    "greater_than": "La valeur doit être supérieure à {gt}.",
    "greater_than_equal": "La valeur doit être au moins {ge}.",
    "less_than": "La valeur doit être inférieure à {lt}.",
    "less_than_equal": "La valeur doit être au plus {le}.",
}


def _repondre(
    statut: int,
    code: str,
    message: str,
    champs: dict[str, str] | None = None,
    entetes: Any = None,
) -> JSONResponse:
    if statut >= 500:
        _pannes.append(datetime.now(UTC))
    contenu = ReponseErreur(code=code, message=message, champs=champs or {})
    return JSONResponse(contenu.model_dump(), status_code=statut, headers=entetes)


def message_validation(erreur: dict[str, Any]) -> str:
    contexte = erreur.get("ctx", {})
    # Message écrit par nos propres validateurs (raise ValueError("...")).
    if isinstance(contexte.get("error"), ValueError):
        return str(contexte["error"])
    # Seule la vérification des emails donne une raison, en anglais.
    if "reason" in contexte:
        return "Cette adresse email n'est pas valide."
    return MESSAGES_VALIDATION.get(erreur["type"], "Valeur invalide.").format(**contexte)


def installer_gestion_erreurs(app: FastAPI) -> None:
    @app.exception_handler(ErreurApi)
    def erreur_prevue(_: Request, erreur: ErreurApi) -> JSONResponse:
        return _repondre(
            erreur.statut, erreur.code, erreur.message, erreur.champs, erreur.entetes
        )

    @app.exception_handler(HTTPException)
    def erreur_http(_: Request, erreur: HTTPException) -> JSONResponse:
        code, message = ERREURS_HTTP.get(
            erreur.status_code, ("erreur", "La demande n'a pas pu être traitée.")
        )
        return _repondre(erreur.status_code, code, message, entetes=erreur.headers)

    @app.exception_handler(RequestValidationError)
    def donnees_invalides(_: Request, erreur: RequestValidationError) -> JSONResponse:
        # La valeur reçue n'est jamais renvoyée : ce peut être un mot de passe.
        champs = {}
        for detail in erreur.errors():
            est_json_invalide = detail["type"] == "json_invalid"
            chemin = [] if est_json_invalide else detail["loc"][1:]
            nom = ".".join(str(partie) for partie in chemin) or "corps"
            champs.setdefault(nom, message_validation(detail))
        return _repondre(
            422, "donnees_invalides", "Certaines informations sont invalides.", champs
        )

    @app.exception_handler(OperationalError)
    def base_indisponible(_: Request, erreur: OperationalError) -> JSONResponse:
        journal.error("Base de données indisponible : %s", type(erreur.orig).__name__)
        return _repondre(
            503, "base_indisponible", "Le service est momentanément indisponible."
        )

    @app.exception_handler(DBAPIError)
    def erreur_de_la_base(_: Request, erreur: DBAPIError) -> JSONResponse:
        # Le message de PostgreSQL cite la valeur refusée : un email, une position...
        # On garde l'endroit de l'erreur et sa nature, pas son message.
        journal.error(
            "Erreur de la base : %s\n%s",
            type(erreur.orig).__name__,
            "".join(format_tb(erreur.__traceback__)),
        )
        return _repondre(500, "erreur_interne", ERREUR_INTERNE)

    @app.exception_handler(Exception)
    def erreur_imprevue(_: Request, __: Exception) -> JSONResponse:
        # Le serveur écrit lui-même la trace complète dans son journal.
        return _repondre(500, "erreur_interne", ERREUR_INTERNE)
