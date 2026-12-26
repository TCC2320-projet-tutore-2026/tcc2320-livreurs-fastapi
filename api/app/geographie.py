"""Zone couverte et mesures sur la carte. Une position est un couple (latitude, longitude)."""

import math
from typing import Any

from app.erreurs import ErreurApi

type Position = tuple[float, float]

METRES_PAR_DEGRE = 111_320

# Le Grand Lomé, qui n'est pas dessiné dans OpenStreetMap : à l'ouest, la frontière du
# Ghana ; au sud, la côte ; au nord et à l'est, une limite large après Adétikopé et Kpogan.
ZONE_LOME: list[Position] = [
    (6.3400, 1.0754),
    (6.2002, 1.0754),
    (6.1873, 1.0829),
    (6.1695, 1.0829),
    (6.1691, 1.1994),
    (6.1080, 1.1996),
    (6.1250, 1.3060),
    (6.1650, 1.3900),
    (6.3400, 1.3900),
]


def dans_lome(position: Position) -> bool:
    latitude, longitude = position
    dedans = False
    for (lat1, lon1), (lat2, lon2) in zip(ZONE_LOME, ZONE_LOME[1:] + ZONE_LOME[:1]):
        # On compte les côtés croisés en allant vers l'est : un nombre impair, on est dedans.
        if (lat1 > latitude) != (lat2 > latitude) and longitude < lon1 + (
            latitude - lat1
        ) * (lon2 - lon1) / (lat2 - lat1):
            dedans = not dedans
    return dedans


def refuser_hors_de_lome(position: Position) -> None:
    if not dans_lome(position):
        raise ErreurApi(
            422, "hors_de_lome", "Ce point est en dehors de Lomé et de ses environs."
        )


def _en_metres(origine: Position, position: Position) -> tuple[float, float]:
    """Vers l'est et vers le nord. Précis à l'échelle d'une ville."""
    est = (position[1] - origine[1]) * math.cos(math.radians(origine[0]))
    return est * METRES_PAR_DEGRE, (position[0] - origine[0]) * METRES_PAR_DEGRE


def distance_m(a: Position, b: Position) -> float:
    return math.hypot(*_en_metres(a, b))


def lignes(trace: dict[str, Any]) -> list[list[Position]]:
    """Lignes d'un tracé MultiLineString, dont les points sont écrits [longitude, latitude]."""
    return [[(lat, lon) for lon, lat in ligne] for ligne in trace["coordinates"]]


def distance_au_trace_m(position: Position, trace: dict[str, Any]) -> float:
    minimum = math.inf
    for ligne in lignes(trace):
        for debut, fin in zip(ligne, ligne[1:]):
            ax, ay = _en_metres(position, debut)
            bx, by = _en_metres(position, fin)
            dx, dy = bx - ax, by - ay
            carre = dx * dx + dy * dy
            # Part du segment parcourue jusqu'au point le plus proche.
            part = 0 if carre == 0 else min(1, max(0, -(ax * dx + ay * dy) / carre))
            minimum = min(minimum, math.hypot(ax + part * dx, ay + part * dy))
    return minimum
