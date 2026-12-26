"""Signalements envoyés par les livreurs (SS5)."""

import uuid
from datetime import datetime
from typing import Self

from fastapi import APIRouter
from pydantic import Field, model_validator
from sqlalchemy import select

from app.base import SessionBase
from app.enumerations import StatutSignalement, TypeEngin, TypeSignalement
from app.erreurs import ErreurApi, reponses_erreur
from app.geographie import refuser_hors_de_lome
from app.modeles import Route
from app.routes.rues import Rue
from app.schemas import Latitude, Longitude, Schema
from app.securite import LivreurLocalise
from app.validation import enregistrer_signalement

routeur = APIRouter(prefix="/signalements", tags=["Signalements"])


class NouveauSignalement(Schema):
    route_id: uuid.UUID
    type: TypeSignalement
    latitude: Latitude = Field(description="Position du livreur, pas de la rue")
    longitude: Longitude
    engin_concerne: TypeEngin | None = Field(
        default=None,
        description="Pour une voie interdite seulement ; par défaut, l'engin du livreur",
    )

    @model_validator(mode="after")
    def _engin_seulement_pour_une_interdiction(self) -> Self:
        if self.engin_concerne and self.type != TypeSignalement.VOIE_INTERDITE:
            raise ValueError("L'engin ne se précise que pour une voie interdite.")
        return self


class SignalementRecu(Schema):
    id: uuid.UUID
    type: TypeSignalement
    engin_concerne: TypeEngin | None
    horodatage: datetime
    statut: StatutSignalement
    route: Rue = Field(description="La rue, telle que les calculs la voient désormais")


@routeur.post("", status_code=201, responses=reponses_erreur(401, 403, 404))
def signaler(
    donnees: NouveauSignalement, livreur: LivreurLocalise, session: SessionBase
) -> SignalementRecu:
    """Peut être renvoyé sans risque : le même signalement n'est compté qu'une fois."""
    position = (donnees.latitude, donnees.longitude)
    refuser_hors_de_lome(position)
    route = session.scalar(
        select(Route).where(Route.id == donnees.route_id).with_for_update()
    )
    if route is None:
        raise ErreurApi(404, "route_introuvable", "Cette rue n'existe pas.")
    engin = donnees.engin_concerne
    if donnees.type in (
        TypeSignalement.VOIE_INTERDITE,
        TypeSignalement.ROUTE_PRATICABLE,
    ):
        # Gardé avec le signalement, car le livreur peut changer d'engin ensuite.
        engin = engin or livreur.engin
    signalement = enregistrer_signalement(
        session, livreur, route, donnees.type, engin, position
    )
    session.commit()
    return SignalementRecu(
        id=signalement.id,
        type=signalement.type,
        engin_concerne=signalement.engin_concerne,
        horodatage=signalement.horodatage,
        statut=signalement.statut,
        route=Rue.model_validate(route),
    )
