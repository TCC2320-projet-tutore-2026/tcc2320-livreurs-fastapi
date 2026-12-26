"""Calcul d'une tournée par l'API, avec un faux service de carte."""

from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import carte
from app.carte import CarteIndisponible, Chemin, Trajet
from app.enumerations import EtatRoute, JourSemaine, TypeEngin
from app.geographie import Position, distance_m
from app.modeles import Itineraire, Parametres, PlageEmbouteillage, Route, Tournee

DEPART = {"latitude": 6.13, "longitude": 1.20}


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
        return [
            Chemin(self._trajet(a, b), [a, b]) for a, b in zip(arrets, arrets[1:])
        ]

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


class Telephone:
    def __init__(self, client: TestClient, acces: dict[str, str]) -> None:
        self.client = client
        self.acces = acces
        self.tournee = self.appeler("post", "/tournees").json()["id"]

    def appeler(self, methode: str, chemin: str, corps: Any = None) -> Response:
        return self.client.request(methode, chemin, json=corps, headers=self.acces)

    def ajouter(self, nom: str, km: float, urgent: bool = False) -> str:
        """Un point à l'est du départ."""
        reponse = self.appeler(
            "post",
            f"/tournees/{self.tournee}/points",
            {
                "libelleRepere": nom,
                "latitude": 6.13,
                "longitude": round(1.20 + km / 110.68, 6),
                "priorite": "URGENT" if urgent else "NON_URGENT",
            },
        )
        assert reponse.status_code == 201
        return reponse.json()["id"]

    def marquer(self, point: str) -> None:
        chemin = f"/tournees/{self.tournee}/points/{point}/statut"
        assert self.appeler("put", chemin, {"statut": "LIVRE"}).status_code == 200

    def calculer(self, **depart: float) -> Response:
        return self.appeler(
            "post", f"/tournees/{self.tournee}/calcul", DEPART | depart
        )

    def ordre(self) -> list[tuple[str, int | None]]:
        lue = self.appeler("get", f"/tournees/{self.tournee}").json()
        return [(p["libelleRepere"], p["rangPassage"]) for p in lue["points"]]


@pytest.fixture
def telephone(
    client: TestClient,
    inscrire: Callable[..., dict[str, str]],
    fausse_carte: CarteAVolDOiseau,
) -> Telephone:
    return Telephone(client, inscrire())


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


def test_calcul(session: Session, telephone: Telephone) -> None:
    loin = telephone.ajouter("Loin", 5)
    pres = telephone.ajouter("Près", 0.5)
    urgent = telephone.ajouter("Urgent", 3, urgent=True)

    reponse = telephone.calculer()
    assert reponse.status_code == 200
    calculee = reponse.json()
    assert calculee["statut"] == "EN_COURS"
    assert [(p["id"], p["rangPassage"], p["acces"]) for p in calculee["points"]] == [
        (urgent, 1, "NORMAL"),
        (loin, 2, "NORMAL"),
        (pres, 3, "NORMAL"),
    ]
    itineraire = calculee["itineraire"]
    # 3 km, 2 km puis 4,5 km, à deux minutes du kilomètre, et trois arrêts de cinq minutes.
    assert itineraire["distanceKm"] == pytest.approx(9.5, abs=0.05)
    assert itineraire["dureeMin"] in (34, 35)
    trace = itineraire["traceGeoJson"]
    assert trace["type"] == "FeatureCollection"
    assert [e["properties"]["pointId"] for e in trace["features"]] == [urgent, loin, pres]
    premiere = trace["features"][0]
    assert premiere["geometry"]["type"] == "LineString"
    assert premiere["geometry"]["coordinates"][0] == [1.20, 6.13]
    assert premiere["properties"]["embouteillage"] is False
    assert premiere["properties"]["dureeMin"] == pytest.approx(6, abs=0.1)

    # Le téléphone retrouve tout après un redémarrage.
    assert telephone.appeler("get", "/tournees/en-cours").json() == calculee


def test_recalcul(session: Session, telephone: Telephone) -> None:
    telephone.ajouter("B", 2)
    a = telephone.ajouter("A", 1)
    telephone.ajouter("C", 3)
    premier = telephone.calculer().json()["itineraire"]
    assert telephone.ordre() == [("A", 1), ("B", 2), ("C", 3)]

    # Marquer ne change pas l'ordre ; ajouter laisse le nouveau point sans rang.
    telephone.marquer(a)
    telephone.ajouter("D", 2.5)
    assert telephone.ordre() == [("A", 1), ("B", 2), ("C", 3), ("D", None)]

    # Le livreur s'est écarté : il est maintenant tout près de C.
    second = telephone.calculer(longitude=1.2275).json()["itineraire"]
    assert telephone.ordre() == [("A", 1), ("C", 2), ("D", 3), ("B", 4)]
    assert len(second["traceGeoJson"]["features"]) == 3
    assert second["calculeLe"] > premier["calculeLe"]
    assert len(session.scalars(select(Itineraire)).all()) == 1


def test_retirer_puis_recalculer(telephone: Telephone) -> None:
    a = telephone.ajouter("A", 1)
    b = telephone.ajouter("B", 2)
    telephone.calculer()
    chemin = f"/tournees/{telephone.tournee}/points"
    telephone.appeler("delete", f"{chemin}/{a}")
    telephone.calculer()
    assert telephone.ordre() == [("B", 1)]
    # Vidée, la tournée revient à la préparation, sans itinéraire.
    assert telephone.appeler("delete", f"{chemin}/{b}").json()["statut"] == "EN_PREPARATION"
    lue = telephone.appeler("get", "/tournees/en-cours").json()
    assert (lue["itineraire"], lue["routesEcartees"]) == (None, [])


def test_routes_ecartees_selon_l_engin(
    session: Session, telephone: Telephone, fausse_carte: CarteAVolDOiseau
) -> None:
    ajouter_route(session, 1, 1.5, etat=EtatRoute.DEGRADEE)
    ajouter_route(session, 2, 1.6, interdite_moto=True)
    ajouter_route(session, 3, 1.7, interdite_voiture=True)
    ajouter_route(session, 4, 1.8)
    # Trop loin de la tournée pour être montrée, mais évitée par le calcul.
    ajouter_route(session, 5, 12, etat=EtatRoute.DEGRADEE)
    telephone.ajouter("A", 2)

    def noms(reponse: Response) -> set[str]:
        return {route["nomVoie"] for route in reponse.json()["routesEcartees"]}

    assert noms(telephone.calculer()) == {"Rue 1", "Rue 2"}
    assert len(fausse_carte.evitees) == 3

    # Il change d'engin : le calcul suivant en tient compte.
    telephone.appeler("put", "/moi", {"nom": "Kossi", "engin": "VOITURE"})
    fausse_carte.engins.clear()
    reponse = telephone.calculer()
    assert noms(reponse) == {"Rue 1", "Rue 3"}
    assert reponse.json()["engin"] == "VOITURE"
    assert fausse_carte.engins == {TypeEngin.VOITURE}


def test_acces_degrade_ou_impossible(
    session: Session, telephone: Telephone, fausse_carte: CarteAVolDOiseau
) -> None:
    for voie, km in ((1, 1), (2, 2)):
        fausse_carte.voies[6.13, round(1.20 + km / 110.68, 6)] = voie
    degradee = ajouter_route(session, 1, 1, etat=EtatRoute.DEGRADEE)
    interdite = ajouter_route(session, 2, 2, interdite_moto=True)
    telephone.ajouter("Dégradé", 1)
    telephone.ajouter("Interdit", 2, urgent=True)
    telephone.ajouter("Normal", 3)

    points = telephone.calculer().json()["points"]
    assert [(p["libelleRepere"], p["rangPassage"], p["acces"]) for p in points] == [
        ("Dégradé", 1, "ROUTE_DEGRADEE"),
        ("Normal", 2, "NORMAL"),
        ("Interdit", None, "INACCESSIBLE"),
    ]

    # Les routes redeviennent praticables : le calcul suivant l'oublie.
    degradee.etat = EtatRoute.PRATICABLE
    interdite.interdite_moto = False
    session.commit()
    points = telephone.calculer().json()["points"]
    assert {p["acces"] for p in points} == {"NORMAL"}
    assert [p["rangPassage"] for p in points] == [1, 2, 3]


def test_tout_est_inaccessible(
    session: Session, telephone: Telephone, fausse_carte: CarteAVolDOiseau
) -> None:
    fausse_carte.voies[6.13, round(1.20 + 1 / 110.68, 6)] = 1
    ajouter_route(session, 1, 1, interdite_moto=True)
    telephone.ajouter("Interdit", 1)
    reponse = telephone.calculer()
    assert reponse.status_code == 200
    assert reponse.json()["itineraire"] is None
    assert reponse.json()["points"][0]["acces"] == "INACCESSIBLE"


def test_embouteillage_et_parametres_lus_en_base(
    session: Session, telephone: Telephone
) -> None:
    route = ajouter_route(session, 1, 1)
    for jour in JourSemaine:
        for heure in range(24):
            session.add(
                PlageEmbouteillage(
                    route_id=route.id,
                    jour=jour,
                    heure_debut=datetime(2026, 1, 1, heure).time(),
                    heure_fin=datetime(2026, 1, 1, (heure + 1) % 24).time(),
                )
            )
    parametres = session.get_one(Parametres, 1)
    parametres.facteur_penalite = 1
    parametres.duree_arret_min = 60
    session.commit()
    telephone.ajouter("A", 2)
    # Quatre minutes de trajet, puis l'arrêt.
    assert telephone.calculer().json()["itineraire"]["dureeMin"] in (64, 65)


def assert_refus(reponse: Response, statut: int, code: str) -> None:
    assert (reponse.status_code, reponse.json()["code"]) == (statut, code)


def test_refus(
    client: TestClient,
    telephone: Telephone,
    inscrire: Callable[..., dict[str, str]],
) -> None:
    assert_refus(telephone.calculer(), 409, "tournee_vide")
    point = telephone.ajouter("A", 1)
    assert_refus(telephone.calculer(longitude=1.0), 422, "hors_de_lome")

    autre = Telephone(client, inscrire())
    autre.tournee = telephone.tournee
    assert_refus(autre.calculer(), 404, "tournee_introuvable")

    telephone.appeler("put", "/moi/consentement", {"accord": False})
    assert_refus(telephone.calculer(), 403, "consentement_requis")
    telephone.appeler("put", "/moi/consentement", {"accord": True})
    assert telephone.calculer().status_code == 200

    telephone.marquer(point)
    assert_refus(telephone.calculer(), 409, "tournee_archivee")


def test_carte_en_panne(
    telephone: Telephone, fausse_carte: CarteAVolDOiseau
) -> None:
    def panne() -> None:
        raise CarteIndisponible

    telephone.ajouter("A", 1)
    telephone.calculer()
    telephone.ajouter("B", 0.5)
    avant = telephone.appeler("get", "/tournees/en-cours").json()
    fausse_carte.pendant = panne
    assert_refus(telephone.calculer(), 503, "carte_indisponible")
    assert telephone.appeler("get", "/tournees/en-cours").json() == avant


def test_tournee_modifiee_pendant_le_calcul(
    session: Session, telephone: Telephone, fausse_carte: CarteAVolDOiseau
) -> None:
    telephone.ajouter("A", 1)
    fausse_carte.pendant = lambda: telephone.ajouter("B", 2)
    assert_refus(telephone.calculer(), 409, "tournee_modifiee")
    assert telephone.ordre() == [("A", None), ("B", None)]
    fausse_carte.pendant = lambda: None
    assert telephone.calculer().status_code == 200
    assert telephone.ordre() == [("A", 1), ("B", 2)]


def test_priorite_changee_apres_le_calcul(telephone: Telephone) -> None:
    telephone.ajouter("Près", 1)
    loin = telephone.ajouter("Loin", 5)
    telephone.calculer()
    assert telephone.ordre() == [("Près", 1), ("Loin", 2)]
    corps = {"libelleRepere": "Loin", "priorite": "URGENT"}
    telephone.appeler("put", f"/tournees/{telephone.tournee}/points/{loin}", corps)
    assert telephone.ordre() == [("Près", 1), ("Loin", None)]
    telephone.calculer()
    assert telephone.ordre() == [("Loin", 1), ("Près", 2)]


def test_calcule_le(session: Session, telephone: Telephone) -> None:
    telephone.ajouter("A", 1)
    telephone.calculer()
    itineraire = session.scalars(select(Tournee)).one().itineraire
    assert itineraire is not None
    assert abs((datetime.now(UTC) - itineraire.calcule_le).total_seconds()) < 10
