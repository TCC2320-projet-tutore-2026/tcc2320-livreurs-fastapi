"""Durée de vie des lieux et des trajets (article 16 de la loi n° 2019-014).

On efface où le livreur est passé, jamais les dates, les kilomètres ni les colis :
l'historique et les statistiques restent justes.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from fastapi import FastAPI
from sqlalchemy import ColumnElement, or_, select, text, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.base import obtenir_moteur
from app.enumerations import StatutTournee
from app.modeles import Livreur, PointLivraison, Tournee

DUREE_CONSERVATION = timedelta(days=365)
ENTRE_DEUX_PASSAGES_S = 24 * 3600

journal = logging.getLogger("uvicorn.error")

# Les étapes restent, vides : les statistiques les comptent.
EFFACER_LES_TRACES = text("""
    UPDATE itineraire SET trace_geo_json = jsonb_set(trace_geo_json, '{features}', (
        SELECT coalesce(jsonb_agg(etape || '{"geometry": null, "properties": {}}'), '[]')
        FROM jsonb_array_elements(trace_geo_json -> 'features') AS etape
    ))
    WHERE tournee_id = ANY(:tournees)
""")


def effacer_les_lieux(session: Session, *conditions: ColumnElement[bool]) -> int:
    """Rend le nombre de tournées terminées dont les lieux viennent d'être effacés."""
    tournees = session.scalars(
        select(Tournee.id).where(
            Tournee.statut == StatutTournee.ARCHIVEE,
            Tournee.points.any(PointLivraison.libelle_repere.is_not(None)),
            *conditions,
        )
    ).all()
    if tournees:
        session.execute(
            update(PointLivraison)
            .where(PointLivraison.tournee_id.in_(tournees))
            .values(
                libelle_repere=None,
                latitude=None,
                longitude=None,
                quartier=None,
                description=None,
            )
        )
        session.execute(EFFACER_LES_TRACES, {"tournees": list(tournees)})
    return len(tournees)


def effacer_les_anciens_lieux(session: Session) -> int:
    """Tournées de plus de douze mois, et celles des comptes fermés."""
    fermes = select(Livreur.id).where(Livreur.date_fermeture.is_not(None))
    return effacer_les_lieux(
        session,
        or_(
            Tournee.date_fin < datetime.now(UTC) - DUREE_CONSERVATION,
            Tournee.livreur_id.in_(fermes),
        ),
    )


def _passer() -> None:
    try:
        with Session(obtenir_moteur()) as session:
            nombre = effacer_les_anciens_lieux(session)
            session.commit()
    except SQLAlchemyError as erreur:
        # Son message citerait des lieux : on n'en garde que le type.
        journal.error("Anciens lieux non effacés : %s", type(erreur).__name__)
    else:
        if nombre:
            journal.info("Lieux effacés dans %d anciennes tournées", nombre)


async def _passer_chaque_jour() -> None:
    while True:
        await asyncio.to_thread(_passer)
        await asyncio.sleep(ENTRE_DEUX_PASSAGES_S)


@asynccontextmanager
async def entretien(_: FastAPI) -> AsyncIterator[None]:
    """Au démarrage de l'API, puis une fois par jour."""
    tache = asyncio.create_task(_passer_chaque_jour())
    yield
    tache.cancel()
