from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.modeles import PointLivraison, Tournee
from app.routes.tournees import POINTS_A_LIVRER_MAX, TOURNEES_PAR_PAGE

POINT: dict[str, Any] = {
    "libelleRepere": "Pharmacie, Dékon",
    "latitude": 6.1319,
    "longitude": 1.2228,
    "priorite": "URGENT",
}


class Telephone:
    """Un livreur connecté, avec les appels que fera l'application."""

    def __init__(self, client: TestClient, acces: dict[str, str]) -> None:
        self.client = client
        self.acces = acces

    def appeler(self, methode: str, chemin: str, corps: Any = None) -> Response:
        return self.client.request(methode, chemin, json=corps, headers=self.acces)

    def creer(self) -> str:
        reponse = self.appeler("post", "/tournees")
        assert reponse.status_code == 201
        return reponse.json()["id"]

    def ajouter(self, tournee: str, **autres: Any) -> str:
        reponse = self.appeler("post", f"/tournees/{tournee}/points", POINT | autres)
        assert reponse.status_code == 201
        return reponse.json()["id"]

    def marquer(
        self, tournee: str, point: str, statut: str = "LIVRE", **autres: Any
    ) -> Response:
        return self.appeler(
            "put", f"/tournees/{tournee}/points/{point}/statut", {"statut": statut} | autres
        )

    def retirer(self, tournee: str, point: str) -> Response:
        return self.appeler("delete", f"/tournees/{tournee}/points/{point}")

    def modifier(
        self, tournee: str, point: str, libelle: str, priorite: str
    ) -> Response:
        corps = {"libelleRepere": libelle, "priorite": priorite}
        return self.appeler("put", f"/tournees/{tournee}/points/{point}", corps)

    def lire(self, tournee: str) -> dict[str, Any]:
        reponse = self.appeler("get", f"/tournees/{tournee}")
        assert reponse.status_code == 200
        return reponse.json()


@pytest.fixture
def telephone(
    client: TestClient, inscrire: Callable[..., dict[str, str]]
) -> Telephone:
    return Telephone(client, inscrire())


@pytest.fixture
def autre(client: TestClient, inscrire: Callable[..., dict[str, str]]) -> Telephone:
    return Telephone(client, inscrire("VOITURE"))


def assert_refus(reponse: Response, statut: int, code: str) -> None:
    assert (reponse.status_code, reponse.json()["code"]) == (statut, code)


def test_vie_complete(telephone: Telephone) -> None:
    assert_refus(
        telephone.appeler("get", "/tournees/en-cours"), 404, "aucune_tournee_en_cours"
    )
    tournee = telephone.creer()
    a = telephone.ajouter(tournee, libelleRepere=" Marché de Bè ")
    b = telephone.ajouter(tournee, priorite="NON_URGENT")
    c = telephone.ajouter(tournee)

    en_cours = telephone.appeler("get", "/tournees/en-cours").json()
    assert en_cours.pop("routesEcartees") == []
    assert en_cours.pop("ecartMaxMetres") == 50
    assert en_cours == telephone.lire(tournee)
    assert en_cours["statut"] == "EN_PREPARATION"
    assert en_cours["engin"] == "MOTO"
    assert [p["id"] for p in en_cours["points"]] == [a, b, c]
    assert en_cours["points"][0] == {
        "id": a,
        "libelleRepere": "Marché de Bè",
        "latitude": 6.1319,
        "longitude": 1.2228,
        "priorite": "URGENT",
        "rangPassage": None,
        "acces": None,
        "statut": "A_LIVRER",
    }
    assert en_cours["itineraire"] is None

    assert telephone.marquer(tournee, a).json()["statut"] == "EN_COURS"
    assert telephone.marquer(tournee, b, "CLIENT_ABSENT").json()["dateFin"] is None
    assert telephone.retirer(tournee, c).json()["statut"] == "ARCHIVEE"
    distance = telephone.appeler(
        "put", f"/tournees/{tournee}/distance", {"distanceParcourueKm": 12.4}
    )
    assert distance.json()["distanceParcourueKm"] == 12.4

    finie = telephone.lire(tournee)
    assert finie["dateFin"] is not None
    assert [p["statut"] for p in finie["points"]] == ["LIVRE", "CLIENT_ABSENT"]
    # Une nouvelle tournée peut commencer.
    assert telephone.creer() != tournee


def test_une_seule_tournee_ouverte(telephone: Telephone, autre: Telephone) -> None:
    tournee = telephone.creer()
    assert_refus(telephone.appeler("post", "/tournees"), 409, "tournee_deja_ouverte")
    assert telephone.lire(tournee)["statut"] == "EN_PREPARATION"
    autre.creer()


def test_tournee_d_un_autre(
    session: Session, telephone: Telephone, autre: Telephone
) -> None:
    tournee = telephone.creer()
    point = telephone.ajouter(tournee)
    sienne = autre.creer()
    avant = telephone.lire(tournee)

    chemin = f"/tournees/{tournee}"
    for reponse in (
        autre.appeler("get", chemin),
        autre.appeler("post", f"{chemin}/points", POINT),
        autre.appeler("put", f"{chemin}/distance", {"distanceParcourueKm": 1}),
        autre.marquer(tournee, point),
        autre.retirer(tournee, point),
        autre.modifier(tournee, point, "Volé", "URGENT"),
        autre.appeler("get", f"/tournees/{uuid4()}"),
    ):
        assert_refus(reponse, 404, "tournee_introuvable")
    # Par sa propre tournée, il n'atteint pas non plus le point.
    assert_refus(autre.marquer(sienne, point), 404, "point_introuvable")
    assert_refus(autre.retirer(sienne, point), 404, "point_introuvable")

    assert telephone.lire(tournee) == avant
    telephone.marquer(tournee, point)
    assert autre.appeler("get", "/tournees").json()["nombreTournees"] == 0


def test_marquer_garde_l_ordre(session: Session, telephone: Telephone) -> None:
    tournee = telephone.creer()
    points = [telephone.ajouter(tournee) for _ in range(3)]
    ordre = [points[2], points[0], points[1]]
    for rang, point in enumerate(ordre, start=1):
        session.execute(
            update(PointLivraison)
            .where(PointLivraison.id == point)
            .values(rang_passage=rang)
        )
    session.commit()
    ajoute = telephone.ajouter(tournee)

    telephone.marquer(tournee, points[0], "CLIENT_ABSENT")
    lus = telephone.lire(tournee)["points"]
    assert [p["id"] for p in lus] == [*ordre, ajoute]
    assert [p["rangPassage"] for p in lus] == [1, 2, 3, None]


def test_corriger_un_marquage(telephone: Telephone) -> None:
    tournee = telephone.creer()
    point = telephone.ajouter(tournee)
    telephone.ajouter(tournee)
    for statut in ("LIVRE", "CLIENT_ABSENT", "A_LIVRER"):
        assert telephone.marquer(tournee, point, statut).json()["statut"] == "EN_COURS"
        assert telephone.lire(tournee)["points"][0]["statut"] == statut


def test_marquage_renvoye_apres_archivage(telephone: Telephone) -> None:
    """La réponse s'est perdue : le téléphone renvoie tout ce qu'il avait en attente."""
    tournee = telephone.creer()
    points = [telephone.ajouter(tournee) for _ in range(2)]
    premieres = [telephone.marquer(tournee, point) for point in points]
    assert premieres[-1].json()["statut"] == "ARCHIVEE"

    for point in points:
        reponse = telephone.marquer(tournee, point)
        assert reponse.status_code == 200
        assert reponse.json() == premieres[-1].json()
    assert_refus(
        telephone.marquer(tournee, points[0], "A_LIVRER"), 409, "tournee_archivee"
    )


def test_heure_du_telephone(session: Session, telephone: Telephone) -> None:
    def finir(**autres: Any) -> datetime:
        tournee = telephone.creer()
        point = telephone.ajouter(tournee)
        session.execute(
            update(Tournee)
            .where(Tournee.id == tournee)
            .values(date_creation=datetime.now(UTC) - timedelta(hours=3))
        )
        session.commit()
        reponse = telephone.marquer(tournee, point, **autres)
        return datetime.fromisoformat(reponse.json()["dateFin"])

    maintenant = datetime.now(UTC)
    proche = timedelta(seconds=10)
    # Livré il y a une heure, envoyé au retour du réseau.
    il_y_a_1h = maintenant - timedelta(hours=1)
    assert finir(marqueLe=il_y_a_1h.isoformat()) == il_y_a_1h
    assert abs(finir() - maintenant) < proche
    # Horloge du téléphone en avance ou en retard.
    demain = maintenant + timedelta(days=1)
    assert abs(finir(marqueLe=demain.isoformat()) - maintenant) < proche
    en_2020 = finir(marqueLe="2020-01-01T00:00:00Z")
    assert abs(en_2020 - (maintenant - timedelta(hours=3))) < proche


def test_retirer(telephone: Telephone) -> None:
    tournee = telephone.creer()
    seul = telephone.ajouter(tournee)
    # Une tournée vidée n'est pas une tournée finie.
    assert telephone.retirer(tournee, seul).json()["statut"] == "EN_PREPARATION"
    assert_refus(telephone.retirer(tournee, seul), 404, "point_introuvable")

    livre = telephone.ajouter(tournee)
    telephone.ajouter(tournee)
    telephone.marquer(tournee, livre)
    assert_refus(telephone.retirer(tournee, livre), 409, "point_deja_marque")


def test_modifier(session: Session, telephone: Telephone) -> None:
    tournee = telephone.creer()
    point = telephone.ajouter(tournee)
    telephone.ajouter(tournee)
    session.execute(update(PointLivraison).values(rang_passage=1, acces="NORMAL"))

    # Le nom ne change rien à l'ordre.
    recu = telephone.modifier(tournee, point, " Chez Afi ", "URGENT").json()
    assert (recu["libelleRepere"], recu["rangPassage"]) == ("Chez Afi", 1)

    recu = telephone.modifier(tournee, point, "Chez Afi", "NON_URGENT").json()
    assert recu["priorite"] == "NON_URGENT"
    assert (recu["rangPassage"], recu["acces"]) == (None, None)
    assert recu in telephone.lire(tournee)["points"]

    assert telephone.modifier(tournee, point, "  ", "URGENT").status_code == 422
    assert telephone.modifier(tournee, point, "Afi", "MOYEN").status_code == 422
    telephone.marquer(tournee, point)
    refus = telephone.modifier(tournee, point, "Chez Afi", "URGENT")
    assert_refus(refus, 409, "point_deja_marque")


def test_tournee_archivee_figee(telephone: Telephone) -> None:
    tournee = telephone.creer()
    point = telephone.ajouter(tournee)
    chemin = f"/tournees/{tournee}"
    distance = {"distanceParcourueKm": 3}
    assert_refus(
        telephone.appeler("put", f"{chemin}/distance", distance),
        409,
        "tournee_non_terminee",
    )
    telephone.marquer(tournee, point)
    for reponse in (
        telephone.appeler("post", f"{chemin}/points", POINT),
        telephone.retirer(tournee, point),
        telephone.modifier(tournee, point, "Dékon", "URGENT"),
    ):
        assert_refus(reponse, 409, "tournee_archivee")
    # La distance peut être renvoyée.
    for _ in range(2):
        reponse = telephone.appeler("put", f"{chemin}/distance", distance)
        assert reponse.json()["distanceParcourueKm"] == 3


def test_trop_de_points(telephone: Telephone) -> None:
    tournee = telephone.creer()
    points = [telephone.ajouter(tournee) for _ in range(POINTS_A_LIVRER_MAX)]
    chemin = f"/tournees/{tournee}/points"
    assert_refus(telephone.appeler("post", chemin, POINT), 409, "trop_de_points")
    # Un colis livré laisse sa place.
    telephone.marquer(tournee, points[0])
    telephone.ajouter(tournee)


@pytest.mark.parametrize(
    "champ, valeur",
    [
        ("libelleRepere", "  "),
        ("libelleRepere", "a" * 201),
        ("latitude", 91),
        ("longitude", -181),
        ("latitude", None),
        ("priorite", "MOYEN"),
        ("statut", "LIVRE"),
        ("rangPassage", 1),
    ],
)
def test_point_invalide(telephone: Telephone, champ: str, valeur: Any) -> None:
    chemin = f"/tournees/{telephone.creer()}/points"
    reponse = telephone.appeler("post", chemin, POINT | {champ: valeur})
    assert reponse.status_code == 422
    assert list(reponse.json()["champs"]) == [champ]


def test_point_hors_de_lome(telephone: Telephone) -> None:
    tournee = telephone.creer()
    ghana = POINT | {"latitude": 6.118, "longitude": 1.19}
    reponse = telephone.appeler("post", f"/tournees/{tournee}/points", ghana)
    assert_refus(reponse, 422, "hors_de_lome")
    assert telephone.lire(tournee)["points"] == []


@pytest.mark.parametrize("valeur", [-1, 1001, None, "beaucoup"])
def test_distance_invalide(telephone: Telephone, valeur: Any) -> None:
    chemin = f"/tournees/{telephone.creer()}/distance"
    corps = {"distanceParcourueKm": valeur}
    assert telephone.appeler("put", chemin, corps).status_code == 422


def test_priorite_par_defaut(telephone: Telephone) -> None:
    corps = {cle: valeur for cle, valeur in POINT.items() if cle != "priorite"}
    chemin = f"/tournees/{telephone.creer()}/points"
    reponse = telephone.appeler("post", chemin, corps)
    assert reponse.json()["priorite"] == "NON_URGENT"


def test_engin_garde_par_la_tournee(telephone: Telephone) -> None:
    tournee = telephone.creer()
    telephone.appeler("put", "/moi", {"nom": "Kossi", "engin": "VOITURE"})
    assert telephone.lire(tournee)["engin"] == "MOTO"


def test_historique(session: Session, telephone: Telephone, autre: Telephone) -> None:
    vide = telephone.appeler("get", "/tournees").json()
    assert vide == {
        "nombreTournees": 0,
        "distanceTotaleKm": 0,
        "totalLivres": 0,
        "tournees": [],
    }

    def finir(livreur: Telephone, distance: float | None, *statuts: str) -> str:
        tournee = livreur.creer()
        points = [livreur.ajouter(tournee) for _ in statuts]
        for point, statut in zip(points, statuts, strict=True):
            livreur.marquer(tournee, point, statut)
        if distance is not None:
            corps = {"distanceParcourueKm": distance}
            livreur.appeler("put", f"/tournees/{tournee}/distance", corps)
        return tournee

    ancienne = finir(telephone, 10.5, "LIVRE", "CLIENT_ABSENT", "LIVRE")
    session.execute(
        update(Tournee).values(date_creation=Tournee.date_creation - timedelta(days=1))
    )
    recente = finir(telephone, None, "CLIENT_ABSENT")
    finir(autre, 99, "LIVRE")
    telephone.ajouter(telephone.creer())

    historique = telephone.appeler("get", "/tournees").json()
    assert historique["nombreTournees"] == 2
    assert historique["distanceTotaleKm"] == 10.5
    assert historique["totalLivres"] == 2
    lignes = historique["tournees"]
    assert [ligne["id"] for ligne in lignes] == [recente, ancienne]
    assert [(ligne["nombreColis"], ligne["nombreLivres"]) for ligne in lignes] == [
        (1, 0),
        (3, 2),
    ]
    assert lignes[0]["distanceParcourueKm"] is None


def test_historique_par_pages(session: Session, telephone: Telephone) -> None:
    livreur_id = session.scalars(
        select(Tournee.livreur_id).where(Tournee.id == telephone.creer())
    ).one()
    debut = datetime(2026, 1, 1, tzinfo=UTC)
    session.add_all(
        Tournee(
            livreur_id=livreur_id,
            engin="MOTO",
            statut="ARCHIVEE",
            date_creation=debut + timedelta(days=jour),
            date_fin=debut + timedelta(days=jour, hours=1),
            distance_parcourue_km=2,
        )
        for jour in range(TOURNEES_PAR_PAGE + 3)
    )
    session.commit()
    pages = [
        telephone.appeler("get", f"/tournees?page={page}").json() for page in (1, 2, 3)
    ]
    assert [len(page["tournees"]) for page in pages] == [TOURNEES_PAR_PAGE, 3, 0]
    vues = {ligne["id"] for page in pages for ligne in page["tournees"]}
    assert len(vues) == TOURNEES_PAR_PAGE + 3
    assert {page["distanceTotaleKm"] for page in pages} == {46}
    assert telephone.appeler("get", "/tournees?page=0").status_code == 422
