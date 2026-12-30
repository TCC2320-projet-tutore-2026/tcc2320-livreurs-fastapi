"""Rue touchée sur la carte, à choisir avant de la signaler (EF4.4)."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import carte
from app.base import SessionBase
from app.enumerations import EtatRoute, TypeEngin
from app.erreurs import ErreurApi, reponses_erreur
from app.geographie import Position, distance_au_trace_m, refuser_hors_de_lome
from app.modeles import Route
from app.schemas import Latitude, Longitude, Schema
from app.securite import LivreurConnecte

# Un doigt sur l'écran n'est pas précis.
RAYON_M = 50

routeur = APIRouter(prefix="/routes", tags=["Rues"])


class PointTouche(Schema):
    latitude: Latitude
    longitude: Longitude


class Rue(Schema):
    id: uuid.UUID
    nom_voie: str | None
    trace_geo_json: Annotated[dict[str, Any], Field(description="MultiLineString")]
    etat: EtatRoute
    interdite_moto: bool
    interdite_voiture: bool


# En POST : dans une adresse, la position finirait dans le journal du serveur.
@routeur.post("/proche", responses=reponses_erreur(401, 403, 404, 503))
def trouver_la_rue_touchee(
    donnees: PointTouche, livreur: LivreurConnecte, session: SessionBase
) -> Rue:
    position = (donnees.latitude, donnees.longitude)
    refuser_hors_de_lome(position)
    return Rue.model_validate(trouver_la_rue(session, position, livreur.engin, RAYON_M))


def trouver_la_rue(
    session: Session, position: Position, engin: TypeEngin, rayon_m: int
) -> Route:
    for voie, point in carte.trouver_voies_proches([position], engin, rayon_m)[0]:
        morceaux = session.scalars(
            select(Route).where(Route.identifiant_externe.startswith(f"{voie}/"))
        ).all()
        if morceaux:
            return min(
                morceaux,
                key=lambda route: distance_au_trace_m(point, route.trace_geo_json),
            )
    raise ErreurApi(404, "aucune_rue", "Aucune rue à cet endroit. Touchez plus près.")
