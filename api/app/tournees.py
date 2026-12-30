"""Ce que les deux versions de l'API font d'une tournée : la lire, la calculer, la clore."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.enumerations import AccesPoint, StatutLivraison, StatutTournee
from app.erreurs import ErreurApi
from app.geographie import Position
from app.modeles import Itineraire, Livreur, PointLivraison, Tournee
from app.moteur import Arret, Resultat

# Valhalla accepte 50 positions par calcul, départ compris.
POINTS_A_LIVRER_MAX = 40


def tournee_du_livreur(
    session: Session, livreur: Livreur, tournee_id: uuid.UUID, *, modifier: bool = False
) -> Tournee:
    """La tournée d'un autre livreur est « introuvable », comme si elle n'existait pas."""
    requete = select(Tournee).where(
        Tournee.id == tournee_id, Tournee.livreur_id == livreur.id
    )
    if modifier:
        # Une modification à la fois : sinon, deux derniers colis marqués ensemble
        # laisseraient la tournée ouverte.
        requete = requete.with_for_update()
    tournee = session.scalar(requete)
    if tournee is None:
        raise ErreurApi(404, "tournee_introuvable", "Cette tournée n'existe pas.")
    return tournee


def point_de(tournee: Tournee, point_id: uuid.UUID) -> PointLivraison:
    for point in tournee.points:
        if point.id == point_id:
            return point
    raise ErreurApi(404, "point_introuvable", "Ce point de livraison n'existe pas.")


def refuser_si_archivee(tournee: Tournee) -> None:
    if tournee.statut == StatutTournee.ARCHIVEE:
        raise ErreurApi(409, "tournee_archivee", "Cette tournée est terminée.")


def archiver_si_terminee(tournee: Tournee, fin: datetime) -> None:
    """EF2.5 : terminée quand il y a des livraisons et qu'elles sont toutes marquées."""
    if tournee.points and all(
        point.statut != StatutLivraison.A_LIVRER for point in tournee.points
    ):
        tournee.statut = StatutTournee.ARCHIVEE
        tournee.date_fin = fin


def arrets_restants(tournee: Tournee) -> list[Arret]:
    points = [p for p in tournee.points if p.statut == StatutLivraison.A_LIVRER]
    return [
        Arret(p.id, (p.latitude, p.longitude), p.urgence)
        for p in sorted(points, key=lambda point: point.ajoute_le)
    ]


def ranger_les_points(tournee: Tournee, resultat: Resultat) -> None:
    """Les colis déjà marqués gardent leur ordre et passent devant."""
    acces = dict.fromkeys(resultat.inaccessibles, AccesPoint.INACCESSIBLE)
    for etape in resultat.etapes:
        acces[etape.arret_id] = (
            AccesPoint.ROUTE_DEGRADEE if etape.route_degradee else AccesPoint.NORMAL
        )
    marques = [p.id for p in tournee.points if p.statut != StatutLivraison.A_LIVRER]
    ordre = marques + [etape.arret_id for etape in resultat.etapes]
    rangs = {identifiant: rang for rang, identifiant in enumerate(ordre, start=1)}
    distances = {etape.arret_id: etape.distance_km for etape in resultat.etapes}
    for point in tournee.points:
        point.rang_passage = rangs.get(point.id)
        point.acces = acces.get(point.id, point.acces)
        if point.statut == StatutLivraison.A_LIVRER:
            point.distance_km = distances.get(point.id)


def enregistrer_l_itineraire(
    tournee: Tournee, resultat: Resultat, debut: datetime
) -> None:
    """À appeler juste après le calcul, commencé à `debut`."""
    if not resultat.etapes:
        tournee.itineraire = None
        return
    valeurs = {
        "calcule_le": debut,
        "distance_km": round(resultat.distance_km, 2),
        "duree_min": resultat.duree_min,
        "calcul_s": round((datetime.now(UTC) - debut).total_seconds(), 2),
        "trace_geo_json": {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "LineString",
                        "coordinates": _en_geojson(etape.trace),
                    },
                    "properties": {
                        "pointId": str(etape.arret_id),
                        "distanceKm": round(etape.distance_km, 2),
                        "dureeMin": round(etape.duree_min, 1),
                        "embouteillage": etape.embouteillage,
                        "ruesEngorgees": [
                            {"nom": rue.nom, "trace": rue.trace}
                            for rue in etape.engorgees
                        ],
                    },
                }
                for etape in resultat.etapes
            ],
        },
    }
    if tournee.itineraire is None:
        tournee.itineraire = Itineraire(**valeurs)
    else:
        for nom, valeur in valeurs.items():
            setattr(tournee.itineraire, nom, valeur)


def _en_geojson(trace: list[Position]) -> list[list[float]]:
    return [[longitude, latitude] for latitude, longitude in trace]
