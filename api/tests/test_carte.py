"""Module cartographique, avec un faux Valhalla."""

import json
import logging
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app import carte
from app.carte import (
    EXCLUSIONS_MAX,
    CarteIndisponible,
    Trajet,
    calculer_matrice,
    points_a_exclure,
    tracer_chemins,
    trouver_voies_proches,
)
from app.enumerations import TypeEngin
from app.geographie import dans_lome, distance_au_trace_m, distance_m
from app.modeles import Route

A, B, C = (6.13, 1.22), (6.14, 1.23), (6.15, 1.24)
# Une rue de deux tronçons ; le premier a un petit et un grand segment.
TRACE = {
    "type": "MultiLineString",
    "coordinates": [
        [[1.2200, 6.1300], [1.2201, 6.1300], [1.2221, 6.1300]],
        [[1.2221, 6.1300], [1.2241, 6.1300]],
    ],
}


class FauxValhalla:
    """Note les demandes reçues et rend la réponse préparée."""

    def __init__(self) -> None:
        self.demandes: list[tuple[str, dict[str, Any]]] = []
        self.reponse: httpx.Response | Exception = httpx.Response(200, json={})

    def __call__(self, demande: httpx.Request) -> httpx.Response:
        self.demandes.append((demande.url.path, json.loads(demande.content)))
        if isinstance(self.reponse, Exception):
            raise self.reponse
        return self.reponse


@pytest.fixture
def valhalla(monkeypatch: pytest.MonkeyPatch) -> Iterator[FauxValhalla]:
    faux = FauxValhalla()
    with httpx.Client(
        base_url="http://valhalla", transport=httpx.MockTransport(faux)
    ) as client:
        monkeypatch.setattr(carte, "_client", lambda: client)
        yield faux


def refus(code: int, statut: int = 400) -> httpx.Response:
    return httpx.Response(statut, json={"error_code": code, "error": "6.1319 1.2228"})


@pytest.mark.parametrize(
    "lieu, position, attendu",
    [
        ("Grand Marché", (6.1255, 1.2218), True),
        ("Adidogomé", (6.21, 1.155), True),
        ("Sanguéra", (6.234, 1.108), True),
        ("Agoè-Assiyéyé", (6.233, 1.197), True),
        ("Baguida", (6.17, 1.325), True),
        ("Kpogan", (6.185, 1.376), True),
        ("Kodjoviakopé, près de la frontière", (6.118, 1.202), True),
        ("Aflao, au Ghana", (6.118, 1.19), False),
        ("Au large", (6.09, 1.25), False),
        ("Tsévié", (6.423, 1.21), False),
        ("Aného", (6.228, 1.595), False),
        ("Accra", (5.56, -0.2), False),
        ("Latitude et longitude inversées", (1.2218, 6.1255), False),
    ],
)
def test_zone(lieu: str, position: tuple[float, float], attendu: bool) -> None:
    assert dans_lome(position) is attendu, lieu


def test_distances() -> None:
    # Un millième de degré de latitude fait 111 m.
    assert distance_m((6.130, 1.22), (6.131, 1.22)) == pytest.approx(111.3, abs=0.1)
    assert distance_m((6.13, 1.220), (6.13, 1.221)) == pytest.approx(110.7, abs=0.1)
    assert distance_au_trace_m((6.1301, 1.2230), TRACE) == pytest.approx(11.1, abs=0.1)
    # Au-delà du bout de la rue, on mesure jusqu'au bout.
    assert distance_au_trace_m((6.13, 1.2251), TRACE) == pytest.approx(110.7, abs=0.1)


def test_un_point_exclu_par_troncon() -> None:
    points = points_a_exclure(TRACE)
    assert points == [
        (6.13, pytest.approx(1.2211)),
        (6.13, pytest.approx(1.2231)),
    ]


@pytest.mark.parametrize(
    "engin, profil", [(TypeEngin.MOTO, "motorcycle"), (TypeEngin.VOITURE, "auto")]
)
def test_matrice(valhalla: FauxValhalla, engin: TypeEngin, profil: str) -> None:
    valhalla.reponse = httpx.Response(
        200,
        json={
            "sources_to_targets": [
                [{"time": 420, "distance": 3.7}, {"time": None, "distance": None}]
            ]
        },
    )
    assert calculer_matrice([A], [B, C], engin, [TRACE]) == [
        [Trajet(duree_s=420, distance_km=3.7), None]
    ]
    chemin, corps = valhalla.demandes[0]
    assert chemin == "/sources_to_targets"
    assert corps["costing"] == profil
    assert corps["sources"] == [{"lat": 6.13, "lon": 1.22}]
    assert len(corps["targets"]) == len(corps["exclude_locations"]) == 2


def test_chemins(valhalla: FauxValhalla) -> None:
    def etape(duree: float, trace: str) -> dict[str, Any]:
        return {"summary": {"time": duree, "length": 1.5}, "shape": trace}

    valhalla.reponse = httpx.Response(
        # Exemple officiel du format, avec six décimales.
        200,
        json={"trip": {"legs": [etape(60, "_p~iF~ps|U_ulLnnqC"), etape(90, "??")]}},
    )
    chemins = tracer_chemins([A, B, C], TypeEngin.MOTO)
    assert chemins is not None
    assert [chemin.trajet.duree_s for chemin in chemins] == [60, 90]
    assert chemins[0].trace == [(3.85, -12.02), (4.07, -12.095)]
    assert chemins[1].trace == [(0, 0)]


@pytest.mark.parametrize("code", [170, 171, 442])
def test_aucun_chemin(valhalla: FauxValhalla, code: int) -> None:
    valhalla.reponse = refus(code)
    assert tracer_chemins([A, B], TypeEngin.MOTO) is None
    assert calculer_matrice([A, B], [C], TypeEngin.MOTO) == [[None], [None]]


@pytest.mark.parametrize(
    "reponse",
    [
        httpx.ConnectError("6.1319 1.2228"),
        httpx.ReadTimeout("6.1319 1.2228"),
        httpx.Response(200, text="<html>"),
        httpx.Response(502, text="Bad Gateway"),
        httpx.Response(500, json=[]),
        refus(157),
    ],
    ids=["éteint", "trop lent", "pas du JSON", "502", "500", "demande refusée"],
)
def test_panne(
    valhalla: FauxValhalla,
    caplog: pytest.LogCaptureFixture,
    reponse: httpx.Response | Exception,
) -> None:
    valhalla.reponse = reponse
    with caplog.at_level(logging.INFO, logger="app"), pytest.raises(CarteIndisponible):
        tracer_chemins([A, B], TypeEngin.MOTO)
    assert caplog.records
    assert "6.13" not in caplog.text


def test_trop_de_rues_a_ecarter(valhalla: FauxValhalla) -> None:
    def rue(longitude: float) -> dict[str, Any]:
        ligne = [[longitude, 6.13], [longitude + 0.0001, 6.13]]
        return {"type": "MultiLineString", "coordinates": [ligne]}

    valhalla.reponse = refus(442)
    # De la plus lointaine à la plus proche du trajet.
    traces = [rue(1.22 + n * 1e-4) for n in reversed(range(EXCLUSIONS_MAX + 200))]
    tracer_chemins([A], TypeEngin.MOTO, traces)
    envoyes = [p["lon"] for p in valhalla.demandes[0][1]["exclude_locations"]]
    assert len(envoyes) == EXCLUSIONS_MAX
    assert min(envoyes) == pytest.approx(1.22005)
    assert max(envoyes) == pytest.approx(1.22 + 999.5e-4)


def troncon(voie: int, latitude: float, longitude: float) -> dict[str, Any]:
    return {
        "way_id": voie,
        "correlated_lat": latitude,
        "correlated_lon": longitude,
    }


def test_voies_proches(valhalla: FauxValhalla) -> None:
    valhalla.reponse = httpx.Response(
        200,
        json=[
            {
                "edges": [
                    troncon(1, 6.1303, 1.22),
                    troncon(2, 6.1301, 1.22),
                    troncon(1, 6.1302, 1.22),
                    troncon(3, 6.1400, 1.22),
                ]
            }
        ],
    )
    voies = trouver_voies_proches([A], TypeEngin.MOTO, 50)[0]
    assert voies == [(2, (6.1301, 1.22)), (1, (6.1302, 1.22))]
    valhalla.reponse = httpx.Response(200, json=[{"edges": None}])
    assert trouver_voies_proches([A], TypeEngin.MOTO, 50) == [[]]


@pytest.fixture
def toucher(
    client: TestClient, session: Session, inscrire: Callable[..., dict[str, str]]
) -> Callable[..., httpx.Response]:
    for externe, debut in (("7/100", 1.2200), ("7/200", 1.2250), ("70/300", 1.2300)):
        ligne = [[debut, 6.13], [debut + 0.004, 6.13]]
        session.add(
            Route(
                identifiant_externe=externe,
                nom_voie=f"Rue {externe}",
                trace_geo_json={"type": "MultiLineString", "coordinates": [ligne]},
            )
        )
    session.commit()
    acces = inscrire()

    def _toucher(latitude: Any = 6.13, longitude: Any = 1.227) -> httpx.Response:
        corps = {"latitude": latitude, "longitude": longitude}
        return client.post("/routes/proche", json=corps, headers=acces)

    return _toucher


def test_rue_touchee(
    valhalla: FauxValhalla, toucher: Callable[..., httpx.Response]
) -> None:
    # La voie 999 est la plus proche, mais elle n'est pas dans notre base.
    valhalla.reponse = httpx.Response(
        200, json=[{"edges": [troncon(999, 6.13, 1.227), troncon(7, 6.1301, 1.227)]}]
    )
    reponse = toucher()
    assert reponse.status_code == 200
    rue = reponse.json()
    assert rue["nomVoie"] == "Rue 7/200"
    assert rue["traceGeoJson"]["type"] == "MultiLineString"
    assert (rue["etat"], rue["interditeMoto"]) == ("PRATICABLE", False)
    assert valhalla.demandes[0][1]["costing"] == "motorcycle"


def test_aucune_rue_touchee(
    valhalla: FauxValhalla, toucher: Callable[..., httpx.Response]
) -> None:
    valhalla.reponse = httpx.Response(200, json=[{"edges": []}])
    reponse = toucher()
    assert (reponse.status_code, reponse.json()["code"]) == (404, "aucune_rue")


def test_toucher_hors_de_lome_ou_en_panne(
    valhalla: FauxValhalla, toucher: Callable[..., httpx.Response]
) -> None:
    reponse = toucher(6.118, 1.19)
    assert (reponse.status_code, reponse.json()["code"]) == (422, "hors_de_lome")
    assert valhalla.demandes == []
    assert toucher("ici").status_code == 422

    valhalla.reponse = httpx.ConnectError("éteint")
    reponse = toucher()
    assert (reponse.status_code, reponse.json()["code"]) == (503, "carte_indisponible")
