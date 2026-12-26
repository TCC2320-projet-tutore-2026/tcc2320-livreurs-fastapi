"""Charge les rues et les lieux repères de Lomé depuis OpenStreetMap.

Relançable quand la carte est mise à jour : l'état des rues et leurs signalements restent.

    python -m app.chargement [fichier.osm.pbf]
"""

import sys
import uuid
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import batched
from pathlib import Path
from typing import Any

import osmium
from sqlalchemy import delete, exists, insert, select
from sqlalchemy.dialects.postgresql import insert as inserer_ou_modifier
from sqlalchemy.orm import Session

from app.base import obtenir_moteur
from app.enumerations import EtatRoute
from app.geographie import Position, dans_lome, distance_m
from app.lieux import normaliser
from app.modeles import LieuRepere, PlageEmbouteillage, Route, Signalement

FICHIER = (
    Path(__file__).resolve().parents[2] / "valhalla/donnees/togo-latest.osm.pbf"
)
LONGUEUR_MAX_M = 500
# Deux lieux de même nom plus proches que cela n'en font qu'un.
DOUBLON_M = 150
LOT = 1000

VOIES_ROULANTES = {
    *(
        voie + suffixe
        for voie in ("motorway", "trunk", "primary", "secondary", "tertiary")
        for suffixe in ("", "_link")
    ),
    *("unclassified", "residential", "living_street", "service", "track", "road"),
}

# Étiquettes qui font d'un objet nommé un lieu repère, de la plus à la moins parlante,
# avec la catégorie affichée quand la valeur n'est pas dans CATEGORIES.
ETIQUETTES = {
    "place": "Quartier",
    "amenity": "Service",
    "healthcare": "Santé",
    "shop": "Commerce",
    "tourism": "Lieu touristique",
    "office": "Bureau",
    "leisure": "Loisirs",
    "historic": "Monument",
    "aeroway": "Aéroport",
    "railway": "Gare",
    "public_transport": "Arrêt de bus",
    "junction": "Carrefour",
    "man_made": "Ouvrage",
    "landuse": "Zone",
    "building": "Bâtiment",
}

CATEGORIES = {
    "atm": "Distributeur",
    "bank": "Banque",
    "bakery": "Boulangerie",
    "bar": "Bar",
    "bus_station": "Gare routière",
    "cafe": "Café",
    "car_repair": "Garage",
    "clinic": "Centre de santé",
    "college": "Établissement supérieur",
    "courthouse": "Tribunal",
    "doctors": "Cabinet médical",
    "embassy": "Ambassade",
    "fast_food": "Restaurant",
    "fire_station": "Pompiers",
    "fuel": "Station-service",
    "government": "Administration",
    "guest_house": "Hôtel",
    "hairdresser": "Coiffure",
    "hospital": "Hôpital",
    "hostel": "Hôtel",
    "hotel": "Hôtel",
    "kindergarten": "École",
    "library": "Bibliothèque",
    "marketplace": "Marché",
    "motel": "Hôtel",
    "nightclub": "Bar",
    "pharmacy": "Pharmacie",
    "pitch": "Terrain de sport",
    "place_of_worship": "Lieu de culte",
    "police": "Police",
    "post_office": "Poste",
    "pub": "Bar",
    "restaurant": "Restaurant",
    "school": "École",
    "sports_centre": "Terrain de sport",
    "stadium": "Stade",
    "supermarket": "Supermarché",
    "townhall": "Mairie",
    "university": "Université",
}


@dataclass
class Voie:
    identifiant: int
    nom: str | None
    noeuds: list[int]
    positions: list[Position]


@dataclass
class Bilan:
    routes: int
    routes_retirees: int
    routes_gardees: int
    lieux: int


def lire_carte(fichier: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    voies: list[Voie] = []
    # Nombre de voies qui passent par chaque nœud ; au-delà d'une, c'est un carrefour.
    passages: Counter[int] = Counter()
    coupures: set[int] = set()
    lieux: list[tuple[int, dict[str, Any]]] = []

    lecture = (
        osmium.FileProcessor(fichier, osmium.osm.NODE | osmium.osm.WAY)
        .with_locations()
        .with_filter(osmium.filter.KeyFilter("highway", "barrier", "name"))
    )
    for objet in lecture:
        if objet.is_node():
            position = (objet.lat, objet.lon)
            if "barrier" in objet.tags:
                coupures.add(objet.id)
        else:
            noeuds = [noeud for noeud in objet.nodes if noeud.location.valid()]
            if len(noeuds) < 2:
                continue
            positions = [(noeud.lat, noeud.lon) for noeud in noeuds]
            if "highway" in objet.tags:
                passages.update(noeud.ref for noeud in noeuds)
                if objet.tags["highway"] in VOIES_ROULANTES and any(
                    map(dans_lome, positions)
                ):
                    nom = objet.tags.get("name") or objet.tags.get("ref")
                    voies.append(
                        Voie(objet.id, nom, [n.ref for n in noeuds], positions)
                    )
                continue
            position = _centre(positions)
        lieu = _lieu(objet, position)
        if lieu:
            lieux.append(lieu)

    routes: dict[str, dict[str, Any]] = {}
    for voie in voies:
        for route in _decouper(voie, passages, coupures):
            # Une voie en boucle peut repasser par le même nœud.
            routes.setdefault(route["identifiant_externe"], route)
    return list(routes.values()), _sans_doublons(lieux)


def _centre(positions: list[Position]) -> Position:
    latitudes, longitudes = zip(*positions)
    return (
        (min(latitudes) + max(latitudes)) / 2,
        (min(longitudes) + max(longitudes)) / 2,
    )


def _decouper(
    voie: Voie, passages: Counter[int], coupures: set[int]
) -> Iterator[dict[str, Any]]:
    """Coupe une longue rue en routes d'environ 500 m, toujours à un carrefour.

    Un tronçon plus long, sans aucun carrefour, reste entier : qui l'emprunte le traverse
    en entier. Chaque ligne du tracé est un tronçon, comme dans Valhalla.
    """
    route: list[list[Position]] = []
    longueur = 0.0
    premier = debut = 0
    dernier = len(voie.noeuds) - 1
    for fin in range(1, len(voie.noeuds)):
        noeud = voie.noeuds[fin]
        if fin < dernier and passages[noeud] < 2 and noeud not in coupures:
            continue
        troncon = voie.positions[debut : fin + 1]
        ajout = sum(map(distance_m, troncon, troncon[1:]))
        if route and longueur + ajout > LONGUEUR_MAX_M:
            yield _route(voie, premier, route)
            route, longueur, premier = [], 0.0, debut
        route.append(troncon)
        longueur += ajout
        debut = fin
    yield _route(voie, premier, route)


def _route(voie: Voie, premier: int, troncons: list[list[Position]]) -> dict[str, Any]:
    return {
        # Le nœud de départ, plutôt qu'un numéro d'ordre : si la rue change ailleurs,
        # ce morceau garde son identifiant et ses signalements.
        "identifiant_externe": f"{voie.identifiant}/{voie.noeuds[premier]}",
        "nom_voie": voie.nom and voie.nom[:200],
        "trace_geo_json": {
            "type": "MultiLineString",
            "coordinates": [
                [[round(lon, 6), round(lat, 6)] for lat, lon in troncon]
                for troncon in troncons
            ],
        },
    }


def _lieu(objet: Any, position: Position) -> tuple[int, dict[str, Any]] | None:
    nom = objet.tags.get("name", "").strip()[:200]
    if not normaliser(nom) or not dans_lome(position):
        return None
    for rang, (etiquette, defaut) in enumerate(ETIQUETTES.items()):
        valeur = objet.tags.get(etiquette)
        if valeur:
            type_objet = "node" if objet.is_node() else "way"
            return rang, {
                "identifiant_externe": f"{type_objet}/{objet.id}",
                "nom": nom,
                # Certaines lettres en donnent deux (œ).
                "nom_recherche": normaliser(nom)[:200],
                "categorie": CATEGORIES.get(valeur, defaut),
                "latitude": round(position[0], 6),
                "longitude": round(position[1], 6),
            }
    return None


def _sans_doublons(lieux: list[tuple[int, dict[str, Any]]]) -> list[dict[str, Any]]:
    """Un même lieu est souvent dessiné deux fois, par exemple l'arrêt et son quai."""
    gardes: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for _, lieu in sorted(lieux, key=lambda element: element[0]):
        position = (lieu["latitude"], lieu["longitude"])
        memes = gardes[lieu["nom_recherche"]]
        if all(
            distance_m(position, (autre["latitude"], autre["longitude"])) > DOUBLON_M
            for autre in memes
        ):
            memes.append(lieu)
    return [lieu for memes in gardes.values() for lieu in memes]


def enregistrer(
    session: Session, routes: list[dict[str, Any]], lieux: list[dict[str, Any]]
) -> Bilan:
    """À valider par l'appelant : en cas d'erreur, l'ancienne carte reste en place."""
    for lot in batched(routes, LOT):
        ajout = inserer_ou_modifier(Route).values(
            [{"id": uuid.uuid4(), "etat": EtatRoute.PRATICABLE, **route} for route in lot]
        )
        # L'état et les interdictions, venus des livreurs, ne sont pas touchés.
        session.execute(
            ajout.on_conflict_do_update(
                index_elements=[Route.identifiant_externe],
                set_={
                    "nom_voie": ajout.excluded.nom_voie,
                    "trace_geo_json": ajout.excluded.trace_geo_json,
                },
            )
        )

    actuelles = {route["identifiant_externe"] for route in routes}
    disparues = {
        identifiant
        for identifiant, externe in session.execute(
            select(Route.id, Route.identifiant_externe)
        )
        if externe not in actuelles
    }
    retirees = 0
    for lot in batched(disparues, LOT):
        # Une rue signalée reste, même si OpenStreetMap ne la connaît plus (RG5).
        resultat = session.execute(
            delete(Route).where(
                Route.id.in_(lot),
                Route.etat == EtatRoute.PRATICABLE,
                ~Route.interdite_moto,
                ~Route.interdite_voiture,
                ~exists().where(Signalement.route_id == Route.id),
                ~exists().where(PlageEmbouteillage.route_id == Route.id),
            )
        )
        retirees += resultat.rowcount

    # Rien ne se rattache à un lieu repère : on les remplace tous.
    session.execute(delete(LieuRepere))
    session.execute(insert(LieuRepere), lieux)
    return Bilan(len(routes), retirees, len(disparues) - retirees, len(lieux))


def main() -> None:
    fichier = Path(sys.argv[1]) if len(sys.argv) > 1 else FICHIER
    if not fichier.is_file():
        sys.exit(f"Carte introuvable : {fichier}. Voir valhalla/README.md.")
    print("Lecture de la carte...")
    routes, lieux = lire_carte(fichier)
    if not routes or not lieux:
        sys.exit("Aucune rue ou aucun lieu de Lomé dans ce fichier : rien n'est changé.")
    print("Enregistrement...")
    with Session(obtenir_moteur()) as session:
        bilan = enregistrer(session, routes, lieux)
        session.commit()
    print(
        f"{bilan.routes} routes et {bilan.lieux} lieux repères chargés. "
        f"Absentes de la nouvelle carte : {bilan.routes_retirees} routes retirées, "
        f"{bilan.routes_gardees} gardées car signalées."
    )


if __name__ == "__main__":
    main()
