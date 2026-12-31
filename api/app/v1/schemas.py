"""Format de l'application Flutter : snake_case, codes en minuscules, `lat` et `lng`."""

# Python 3.12 : une classe peut se citer dans ses propres types.
from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field

from app.enumerations import TypeEngin, TypeSignalement
from app.geographie import Position
from app.schemas import Latitude, Longitude


class SchemaV1(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


def _numero_togolais(telephone: str) -> str:
    compact = re.sub(r"[\s.-]", "", telephone)
    if not re.fullmatch(r"\+228\d{8}", compact, re.ASCII):
        raise ValueError("Ce numéro doit compter 8 chiffres, après +228.")
    return compact


Telephone = Annotated[str, Field(max_length=30), AfterValidator(_numero_togolais)]
Engin = Literal["moto", "voiture"]
Probleme = Literal["degradee", "embouteillage", "praticable", "interdite"]

TYPES: dict[TypeSignalement, Probleme] = {
    TypeSignalement.ROUTE_DEGRADEE: "degradee",
    TypeSignalement.EMBOUTEILLAGE: "embouteillage",
    TypeSignalement.ROUTE_PRATICABLE: "praticable",
    TypeSignalement.VOIE_INTERDITE: "interdite",
}
TYPES_RECUS = {code: type_ for type_, code in TYPES.items()}


def code_engin(engin: TypeEngin) -> Engin:
    return "moto" if engin == TypeEngin.MOTO else "voiture"


class Point(SchemaV1):
    lat: Latitude
    lng: Longitude

    @property
    def position(self) -> Position:
        return self.lat, self.lng

    @classmethod
    def de(cls, position: Position) -> Point:
        return cls(lat=position[0], lng=position[1])


class PositionLue(Point):
    """Celle du livreur. Sa précision et son heure ne servent pas au serveur."""

    precision_m: float | None = None
    horodatage: AwareDatetime | None = None


class Ligne(SchemaV1):
    """GeoJSON : les points y sont écrits [longitude, latitude]."""

    type: Literal["LineString"] = "LineString"
    coordinates: list[list[float]] = []


class Plage(SchemaV1):
    """En heures : 17.5 pour 17 h 30."""

    debut: float
    fin: float


def en_ligne(morceaux: list[list[list[float]]]) -> Ligne:
    """Met bout à bout les tronçons d'une rue ou les étapes d'un chemin."""
    points: list[list[float]] = []
    for morceau in morceaux:
        points += morceau[1:] if points and morceau[:1] == points[-1:] else morceau
    return Ligne(coordinates=points)


def trace_de(rue: dict[str, Any]) -> Ligne:
    return en_ligne(rue["coordinates"])


class Page[Element](SchemaV1):
    elements: list[Element]
    page: int
    total: int
