from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.chargement import LONGUEUR_MAX_M, enregistrer, lire_carte
from app.enumerations import EtatRoute, TypeEngin, TypeSignalement
from app.geographie import distance_m, lignes
from app.lieux import chercher_lieux
from app.modeles import LieuRepere, Livreur, Route, Signalement


def noeud(numero: int, latitude: float, longitude: float, **tags: str) -> str:
    return (
        f'<node id="{numero}" version="1" lat="{latitude}" lon="{longitude}">'
        f"{_tags(tags)}</node>"
    )


def voie(numero: int, noeuds: list[int], **tags: str) -> str:
    refs = "".join(f'<nd ref="{n}"/>' for n in noeuds)
    return f'<way id="{numero}" version="1">{refs}{_tags(tags)}</way>'


def _tags(tags: dict[str, str]) -> str:
    return "".join(f'<tag k="{cle}" v="{valeur}"/>' for cle, valeur in tags.items())


# Un boulevard de 9 x 111 m vers le nord, coupé par une rue à 333 m (nœud 4) et par un
# sentier à 555 m (nœud 6), avec une barrière à 666 m (nœud 7).
CARTE = [
    *(noeud(n, round(6.13 + (n - 1) / 1000, 6), 1.22) for n in range(1, 7)),
    noeud(7, 6.136, 1.22, barrier="gate"),
    *(noeud(n, round(6.13 + (n - 1) / 1000, 6), 1.22) for n in range(8, 11)),
    noeud(20, 6.133, 1.221),
    noeud(21, 6.135, 1.221),
    # Au Ghana.
    noeud(30, 6.12, 1.10),
    noeud(31, 6.121, 1.10),
    noeud(40, 6.131, 1.23, name="Arrêt Dékon", public_transport="platform"),
    noeud(41, 6.1311, 1.23, name="ARRET DEKON", public_transport="stop_position"),
    noeud(42, 6.15, 1.23, name="Arrêt Dékon", public_transport="platform"),
    noeud(43, 6.14, 1.23, name="Pharmacie Bè", amenity="pharmacy"),
    noeud(44, 6.12, 1.10, name="Aflao Pharmacy", amenity="pharmacy"),
    noeud(45, 6.14, 1.24, name="Sans intérêt"),
    noeud(46, 6.14, 1.25, amenity="bank"),
    voie(100, list(range(1, 11)), highway="primary", name="Boulevard du 13 Janvier"),
    voie(101, [4, 20], highway="residential"),
    voie(102, [6, 21], highway="footway"),
    voie(103, [30, 31], highway="primary"),
    voie(104, [1, 20, 21, 1], building="yes", name="Marché couvert"),
]


@pytest.fixture
def lire(tmp_path: Path) -> Any:
    def _lire(elements: list[str]) -> Any:
        fichier = tmp_path / "carte.osm"
        fichier.write_text(
            f'<?xml version="1.0"?><osm version="0.6">{"".join(elements)}</osm>',
            encoding="utf-8",
        )
        return lire_carte(fichier)

    return _lire


def test_routes(lire: Any) -> None:
    routes, _ = lire(CARTE)
    assert [(r["identifiant_externe"], r["nom_voie"]) for r in routes] == [
        ("100/1", "Boulevard du 13 Janvier"),
        ("100/4", "Boulevard du 13 Janvier"),
        ("100/7", "Boulevard du 13 Janvier"),
        ("101/4", None),
    ]
    # Un tronçon par ligne, coupé au carrefour, au sentier et à la barrière.
    assert [len(r["trace_geo_json"]["coordinates"]) for r in routes] == [1, 2, 1, 1]
    assert routes[1]["trace_geo_json"] == {
        "type": "MultiLineString",
        "coordinates": [
            [[1.22, 6.133], [1.22, 6.134], [1.22, 6.135]],
            [[1.22, 6.135], [1.22, 6.136]],
        ],
    }
    for route in routes:
        longueur = sum(
            distance_m(a, b)
            for ligne in lignes(route["trace_geo_json"])
            for a, b in zip(ligne, ligne[1:])
        )
        assert longueur <= LONGUEUR_MAX_M


def test_lieux(lire: Any) -> None:
    _, lieux = lire(CARTE)
    trouves = {(lieu["identifiant_externe"], lieu["categorie"]) for lieu in lieux}
    # Le quai et l'arrêt voisins sont fusionnés, pas l'arrêt de même nom à 2 km.
    assert trouves == {
        ("node/40", "Arrêt de bus"),
        ("node/42", "Arrêt de bus"),
        ("node/43", "Pharmacie"),
        ("way/104", "Bâtiment"),
    }


def test_recharger_garde_ce_que_les_livreurs_ont_dit(
    session: Session, lire: Any
) -> None:
    bilan = enregistrer(session, *lire(CARTE))
    assert (bilan.routes, bilan.lieux) == (4, 4)
    routes = {r.identifiant_externe: r for r in session.scalars(select(Route))}
    ids = {externe: route.id for externe, route in routes.items()}
    routes["100/1"].etat = EtatRoute.DEGRADEE
    routes["100/4"].interdite_moto = True
    livreur = Livreur(
        nom="Kossi", email="k@exemple.tg", mot_de_passe_hache="x", engin=TypeEngin.MOTO
    )
    session.add(livreur)
    session.flush()
    session.add(
        Signalement(
            livreur_id=livreur.id,
            route_id=ids["101/4"],
            type=TypeSignalement.ROUTE_DEGRADEE,
            latitude=6.133,
            longitude=1.2205,
        )
    )
    session.commit()

    # Le boulevard change de nom et perd son dernier morceau ; la rue 101 disparaît.
    nouvelle = [e for e in CARTE if 'way id="100"' not in e and 'way id="101"' not in e]
    nouvelle += [
        voie(100, [1, 2, 3, 4, 5, 6, 7], highway="primary", name="Boulevard Circulaire"),
        voie(105, [4, 20], highway="residential"),
    ]
    bilan = enregistrer(session, *lire(nouvelle))
    session.commit()
    session.expire_all()

    assert (bilan.routes_retirees, bilan.routes_gardees) == (1, 1)
    routes = {r.identifiant_externe: r for r in session.scalars(select(Route))}
    assert set(routes) == {"100/1", "100/4", "105/4", "101/4"}
    assert routes["100/1"].id == ids["100/1"]
    assert routes["100/1"].nom_voie == "Boulevard Circulaire"
    assert routes["100/1"].etat == EtatRoute.DEGRADEE
    assert routes["100/4"].interdite_moto
    assert session.scalars(select(Signalement)).one().route_id == ids["101/4"]
    assert len(session.scalars(select(LieuRepere)).all()) == 4
    assert chercher_lieux(session, "farmacie be")[0].nom == "Pharmacie Bè"
