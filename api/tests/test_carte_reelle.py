"""Contre le vrai Valhalla ; ignorés s'il n'est pas lancé (docker compose up -d)."""

import httpx
import pytest

from app import carte
from app.carte import calculer_matrice, tracer_chemins, trouver_voies_proches
from app.enumerations import TypeEngin
from app.geographie import distance_au_trace_m, distance_m
from app.routes.tournees import POINTS_A_LIVRER_MAX

URL = "http://127.0.0.1:8002"
GARE, COLOMBE, AEROPORT = (6.1304, 1.2198), (6.1495, 1.2300), (6.1669, 1.2505)


@pytest.fixture(autouse=True)
def vrai_valhalla(monkeypatch: pytest.MonkeyPatch) -> None:
    try:
        httpx.get(f"{URL}/status", timeout=2)
    except httpx.HTTPError:
        pytest.skip("Valhalla n'est pas lancé")
    client = httpx.Client(base_url=URL, timeout=15)
    monkeypatch.setattr(carte, "_client", lambda: client)


@pytest.mark.parametrize("engin", TypeEngin)
def test_matrice_et_chemins_concordent(engin: TypeEngin) -> None:
    chemins = tracer_chemins([GARE, COLOMBE, AEROPORT], engin)
    assert chemins is not None and len(chemins) == 2
    matrice = calculer_matrice([GARE, COLOMBE], [COLOMBE, AEROPORT], engin)
    for chemin, trajet in zip(chemins, (matrice[0][0], matrice[1][1]), strict=True):
        assert trajet is not None
        assert chemin.trajet.duree_s == pytest.approx(trajet.duree_s, rel=0.1)
        assert chemin.trajet.distance_km == pytest.approx(trajet.distance_km, rel=0.1)
    assert distance_m(chemins[0].trace[0], GARE) < 50
    assert distance_m(chemins[1].trace[-1], AEROPORT) < 50


@pytest.mark.parametrize("engin", TypeEngin)
def test_tournee_pleine(engin: TypeEngin) -> None:
    """Par défaut, Valhalla accepte bien moins d'arrêts en voiture qu'à moto."""
    arrets = [
        (GARE[0] + 0.001 * (i // 7), GARE[1] + 0.001 * (i % 7))
        for i in range(POINTS_A_LIVRER_MAX + 1)
    ]
    chemins = tracer_chemins(arrets, engin)
    assert chemins is not None and len(chemins) == POINTS_A_LIVRER_MAX
    matrice = calculer_matrice(arrets, arrets, engin)
    assert len(matrice) == len(arrets)


def test_rue_evitee() -> None:
    direct = tracer_chemins([GARE, AEROPORT], TypeEngin.MOTO)
    assert direct is not None
    trace = direct[0].trace
    # Le plus long segment du trajet, loin du départ et de l'arrivée.
    segment = max(
        zip(trace[20:-20], trace[21:-20]), key=lambda bouts: distance_m(*bouts)
    )
    ligne = [[lon, lat] for lat, lon in segment]
    rue = {"type": "MultiLineString", "coordinates": [ligne]}

    detour = tracer_chemins([GARE, AEROPORT], TypeEngin.MOTO, [rue])
    matrice = calculer_matrice([GARE], [AEROPORT], TypeEngin.MOTO, [rue])
    assert detour is not None and matrice[0][0] is not None
    milieu = ((segment[0][0] + segment[1][0]) / 2, (segment[0][1] + segment[1][1]) / 2)

    def passage(points: list[tuple[float, float]]) -> float:
        coordonnees = [[lon, lat] for lat, lon in points]
        return distance_au_trace_m(milieu, {"coordinates": [coordonnees]})

    assert passage(trace) < 1
    assert passage(detour[0].trace) > 5
    assert matrice[0][0].duree_s == pytest.approx(detour[0].trajet.duree_s, rel=0.1)


def test_voie_touchee() -> None:
    mer = (6.09, 1.25)
    voies, au_large = trouver_voies_proches([GARE, mer], TypeEngin.MOTO, 50)
    assert voies
    distances = [distance_m(GARE, point) for _, point in voies]
    assert distances == sorted(distances)
    assert au_large == []
