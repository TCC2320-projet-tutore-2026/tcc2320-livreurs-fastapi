"""Seul point de contact avec Valhalla : temps, chemins et rues proches (EF7.6)."""

import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import httpx

from app.configuration import obtenir_configuration
from app.enumerations import TypeEngin
from app.erreurs import ErreurApi
from app.geographie import Position, distance_m, lignes

journal = logging.getLogger(__name__)

PROFILS = {TypeEngin.MOTO: "motorcycle", TypeEngin.VOITURE: "auto"}
# Limite fixée dans valhalla/reglages.json.
EXCLUSIONS_MAX = 1000
# Aucun chemin, ou aucune rue utilisable autour d'une position.
CODES_SANS_CHEMIN = {170, 171, 442}


class CarteIndisponible(ErreurApi):
    def __init__(self) -> None:
        super().__init__(
            503,
            "carte_indisponible",
            "Le service de carte ne répond pas. Réessayez dans un instant.",
        )


class _SansChemin(Exception):
    pass


@dataclass(frozen=True)
class Trajet:
    duree_s: float
    distance_km: float


@dataclass(frozen=True)
class Chemin:
    """Un trajet entre deux arrêts successifs, avec son tracé."""

    trajet: Trajet
    trace: list[Position]


@lru_cache
def _client() -> httpx.Client:
    configuration = obtenir_configuration()
    return httpx.Client(
        base_url=configuration.valhalla_url,
        timeout=httpx.Timeout(configuration.valhalla_delai_s, connect=2),
    )


def _demander(service: str, corps: dict[str, Any]) -> Any:
    try:
        reponse = _client().post(service, json=corps)
        contenu = reponse.json()
    except (httpx.HTTPError, ValueError) as erreur:
        journal.error("Valhalla ne répond pas : %s", type(erreur).__name__)
        raise CarteIndisponible from erreur
    if reponse.is_success:
        return contenu
    code = contenu.get("error_code") if isinstance(contenu, dict) else None
    if code in CODES_SANS_CHEMIN:
        raise _SansChemin
    # Le message de Valhalla n'est pas noté : il peut contenir des positions.
    journal.error("Valhalla refuse %s : %s, code %s", service, reponse.status_code, code)
    raise CarteIndisponible


def _lieux(positions: Iterable[Position]) -> list[dict[str, float]]:
    return [{"lat": latitude, "lon": longitude} for latitude, longitude in positions]


def points_a_exclure(trace: dict[str, Any]) -> list[Position]:
    """Un point au milieu de chaque tronçon : Valhalla n'écarte que le tronçon désigné."""
    points = []
    for ligne in lignes(trace):
        # Le milieu du plus long segment reste loin des carrefours et des autres rues.
        a, b = max(zip(ligne, ligne[1:]), key=lambda segment: distance_m(*segment))
        points.append(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
    return points


def _exclusions(
    traces: Iterable[dict[str, Any]], positions: Sequence[Position]
) -> dict[str, Any]:
    points = [point for trace in traces for point in points_a_exclure(trace)]
    if len(points) > EXCLUSIONS_MAX:
        journal.warning("%s tronçons à écarter, les plus proches gardés", len(points))
        points.sort(key=lambda point: min(distance_m(point, p) for p in positions))
    return {"exclude_locations": _lieux(points[:EXCLUSIONS_MAX])}


def calculer_matrice(
    departs: Sequence[Position],
    arrivees: Sequence[Position],
    engin: TypeEngin,
    traces_a_eviter: Iterable[dict[str, Any]] = (),
) -> list[list[Trajet | None]]:
    """Trajet le plus rapide de chaque départ à chaque arrivée, None s'il n'y en a pas."""
    try:
        contenu = _demander(
            "/sources_to_targets",
            {
                "sources": _lieux(departs),
                "targets": _lieux(arrivees),
                "costing": PROFILS[engin],
                **_exclusions(traces_a_eviter, [*departs, *arrivees]),
            },
        )
    except _SansChemin:
        return [[None] * len(arrivees) for _ in departs]
    return [
        [
            None
            if case["time"] is None
            else Trajet(duree_s=case["time"], distance_km=case["distance"])
            for case in ligne
        ]
        for ligne in contenu["sources_to_targets"]
    ]


def tracer_chemins(
    arrets: Sequence[Position],
    engin: TypeEngin,
    traces_a_eviter: Iterable[dict[str, Any]] = (),
) -> list[Chemin] | None:
    """Un chemin entre chaque arrêt et le suivant, dans l'ordre donné ; None si impossible."""
    try:
        contenu = _demander(
            "/route",
            {
                "locations": _lieux(arrets),
                "costing": PROFILS[engin],
                "directions_type": "none",
                **_exclusions(traces_a_eviter, arrets),
            },
        )
    except _SansChemin:
        return None
    return [
        Chemin(
            trajet=Trajet(
                duree_s=etape["summary"]["time"], distance_km=etape["summary"]["length"]
            ),
            trace=_decoder(etape["shape"]),
        )
        for etape in contenu["trip"]["legs"]
    ]


type VoiesProches = list[tuple[int, Position]]


def trouver_voies_proches(
    positions: Sequence[Position], engin: TypeEngin, rayon_m: int
) -> list[VoiesProches]:
    """Voies OpenStreetMap autour de chaque position, de la plus proche à la plus lointaine.

    Chaque voie est donnée avec son point le plus proche de la position.
    """
    contenu = _demander(
        "/locate",
        {
            "locations": [{**lieu, "radius": rayon_m} for lieu in _lieux(positions)],
            "costing": PROFILS[engin],
        },
    )
    return [
        _trier_les_voies(position, lieu["edges"] or [], rayon_m)
        for position, lieu in zip(positions, contenu, strict=True)
    ]


def _trier_les_voies(
    position: Position, troncons: list[dict[str, Any]], rayon_m: int
) -> VoiesProches:
    voies: dict[int, Position] = {}
    for troncon in troncons:
        point = (troncon["correlated_lat"], troncon["correlated_lon"])
        connu = voies.get(troncon["way_id"])
        if connu is None or distance_m(position, point) < distance_m(position, connu):
            voies[troncon["way_id"]] = point
    proches = sorted(voies.items(), key=lambda voie: distance_m(position, voie[1]))
    return [voie for voie in proches if distance_m(position, voie[1]) <= rayon_m]


def _decoder(texte: str) -> list[Position]:
    """Tracé compressé de Valhalla : écarts successifs, en millionièmes de degré."""
    nombres = []
    valeur = decalage = 0
    for caractere in texte:
        morceau = ord(caractere) - 63
        valeur |= (morceau & 31) << decalage
        decalage += 5
        if morceau < 32:
            nombres.append(~(valeur >> 1) if valeur & 1 else valeur >> 1)
            valeur = decalage = 0
    trace = []
    latitude = longitude = 0
    for ecart_latitude, ecart_longitude in zip(nombres[::2], nombres[1::2]):
        latitude += ecart_latitude
        longitude += ecart_longitude
        trace.append((latitude / 1e6, longitude / 1e6))
    return trace
