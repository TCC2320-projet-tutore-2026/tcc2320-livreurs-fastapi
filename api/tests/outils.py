"""Pièces communes à plusieurs fichiers de tests."""

from collections.abc import Callable, Sequence
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy.orm import Session

from app import carte
from app.carte import Chemin, Trajet
from app.enumerations import TypeEngin
from app.geographie import Position, distance_m
from app.modeles import Route

MOT_DE_PASSE = "mot-de-passe"
DEPART = {
    "lat": 6.13,
    "lng": 1.2,
    "precision_m": 8,
    "horodatage": "2026-12-30T08:00:00.000Z",
}


class CarteAVolDOiseau:
    """Un kilomètre en deux minutes, tout droit ; retient les demandes."""

    def __init__(self) -> None:
        self.engins: set[TypeEngin] = set()
        self.evitees: list[dict[str, Any]] = []
        self.pendant: Callable[[], object] = lambda: None
        self.voies: dict[Position, int] = {}

    def _trajet(self, a: Position, b: Position) -> Trajet:
        km = distance_m(a, b) / 1000
        return Trajet(duree_s=km * 120, distance_km=km)

    def calculer_matrice(
        self,
        departs: Sequence[Position],
        arrivees: Sequence[Position],
        engin: TypeEngin,
        traces_a_eviter: Sequence[dict[str, Any]] = (),
    ) -> list[list[Trajet | None]]:
        self.engins.add(engin)
        self.evitees = list(traces_a_eviter)
        return [[self._trajet(a, b) for b in arrivees] for a in departs]

    def tracer_chemins(
        self, arrets: Sequence[Position], engin: TypeEngin, traces_a_eviter: Any = ()
    ) -> list[Chemin]:
        self.pendant()
        return [Chemin(self._trajet(a, b), [a, b]) for a, b in zip(arrets, arrets[1:])]

    def trouver_voies_proches(
        self, positions: Sequence[Position], engin: TypeEngin, rayon_m: int
    ) -> list[list[tuple[int, Position]]]:
        return [[(self.voies.get(p, 999), p)] for p in positions]


@pytest.fixture
def fausse_carte(monkeypatch: pytest.MonkeyPatch) -> CarteAVolDOiseau:
    fausse = CarteAVolDOiseau()
    for nom in ("calculer_matrice", "tracer_chemins", "trouver_voies_proches"):
        monkeypatch.setattr(carte, nom, getattr(fausse, nom))
    return fausse


def ajouter_route(session: Session, voie: int, km: float, **etat: Any) -> Route:
    """Une rue de 100 m qui part vers le nord."""
    longitude = round(1.20 + km / 110.68, 6)
    route = Route(
        identifiant_externe=f"{voie}/1",
        nom_voie=f"Rue {voie}",
        trace_geo_json={
            "type": "MultiLineString",
            "coordinates": [[[longitude, 6.13], [longitude, 6.131]]],
        },
        **etat,
    )
    session.add(route)
    session.commit()
    return route


def colis(nom: str, km: float, urgence: int = 3) -> dict[str, Any]:
    """Un colis à l'est du départ."""
    lng = round(1.20 + km / 110.68, 6)
    return {
        "libelle": nom,
        "quartier": "Bè",
        "lat": 6.13,
        "lng": lng,
        "urgence": urgence,
    }


class Livra:
    """L'application Flutter, avec ses deux jetons."""

    def __init__(self, client: TestClient, numero: int, engin: str) -> None:
        self.client = client
        self.telephone = f"+22890{numero:06d}"
        reponse = client.post(
            "/v1/auth/inscription",
            json={
                "nom": f"Kossi {numero}",
                "telephone": self.telephone,
                "mot_de_passe": MOT_DE_PASSE,
                "engin": engin,
            },
        )
        assert reponse.status_code == 201, reponse.text
        self.recu = reponse.json()
        self.acces = self.recu["jeton_acces"]

    def appeler(self, methode: str, chemin: str, corps: Any = None) -> Response:
        return self.client.request(
            methode,
            f"/v1{chemin}",
            json=corps,
            headers={"Authorization": f"Bearer {self.acces}", "X-App-Version": "0"},
        )

    def creer(self, *liste: dict[str, Any]) -> Response:
        return self.appeler("POST", "/tournees", {"depart": DEPART, "colis": liste})

    def recalculer(self, tournee: str, cause: str, **modification: Any) -> Response:
        corps = {"cause": cause, "position": DEPART} | modification
        return self.appeler("POST", f"/tournees/{tournee}/recalcul", corps)

    def marquer(self, tournee: str, arret: str, statut: str) -> Response:
        chemin = f"/tournees/{tournee}/arrets/{arret}"
        return self.appeler("PATCH", chemin, {"statut": statut})

    def signaler(self, rue: Route, type_: str, engin: str | None = None) -> Response:
        position = {"lat": 6.13, "lng": 1.2, "precision_m": 8}
        corps = {
            "type": type_,
            "rue_id": str(rue.id),
            "position": position,
            "horodatage": DEPART["horodatage"],
        }
        return self.appeler(
            "POST", "/signalements", corps | ({"engin": engin} if engin else {})
        )


@pytest.fixture
def ouvrir(client: TestClient) -> Callable[..., Livra]:
    """Inscrit un livreur qui a donné son accord à la géolocalisation."""
    ouverts: list[Livra] = []

    def _ouvrir(engin: str = "moto") -> Livra:
        app = Livra(client, len(ouverts) + 1, engin)
        ouverts.append(app)
        corps = {"version": "2026-12", "date": DEPART["horodatage"]}
        assert app.appeler("POST", "/moi/consentement", corps).status_code == 200
        return app

    return _ouvrir
