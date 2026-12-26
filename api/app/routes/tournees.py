"""Tournées, calcul, points de livraison et historique (SS2, SS7, EF8.2)."""

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import AwareDatetime, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.base import SessionBase
from app.enumerations import (
    AccesPoint,
    EtatRoute,
    PrioriteColis,
    StatutLivraison,
    StatutTournee,
    TypeEngin,
)
from app.erreurs import ErreurApi, reponses_erreur
from app.geographie import Position, refuser_hors_de_lome
from app.modeles import Itineraire, Livreur, Parametres, PointLivraison, Route, Tournee
from app.moteur import Arret, Resultat, calculer, lire_terrain
from app.routes.rues import Rue
from app.schemas import Latitude, Longitude, Schema, Texte
from app.securite import LivreurConnecte, LivreurLocalise

# Valhalla accepte 50 positions par calcul, départ compris.
POINTS_A_LIVRER_MAX = 40
TOURNEES_PAR_PAGE = 20
# Autour de la tournée, environ un kilomètre.
MARGE_ROUTES_ECARTEES_DEG = 0.01

routeur = APIRouter(prefix="/tournees", tags=["Tournées"])


Libelle = Annotated[Texte, Field(max_length=200)]


class NouveauPoint(Schema):
    libelle_repere: Libelle
    latitude: Latitude
    longitude: Longitude
    priorite: PrioriteColis = PrioriteColis.NON_URGENT


class ModificationPoint(Schema):
    """Pour changer l'endroit, on retire le point et on en ajoute un autre."""

    libelle_repere: Libelle
    priorite: PrioriteColis


class Marquage(Schema):
    statut: StatutLivraison
    marque_le: AwareDatetime | None = Field(
        default=None,
        description="Heure du téléphone, si l'envoi a dû attendre le retour du réseau",
    )


class PositionDepart(Schema):
    latitude: Latitude
    longitude: Longitude


class Distance(Schema):
    distance_parcourue_km: Annotated[float, Field(ge=0, le=1000, allow_inf_nan=False)]


class Point(Schema):
    id: uuid.UUID
    libelle_repere: str
    latitude: float
    longitude: float
    priorite: PrioriteColis
    rang_passage: int | None
    acces: AccesPoint | None = Field(
        description="Vide si le point n'était pas dans le dernier calcul"
    )
    statut: StatutLivraison


class EtatTournee(Schema):
    id: uuid.UUID
    date_creation: datetime
    date_fin: datetime | None
    statut: StatutTournee
    engin: TypeEngin
    distance_parcourue_km: float | None


class ItineraireTrace(Schema):
    calcule_le: datetime
    distance_km: float
    duree_min: Annotated[int, Field(description="Trajets, embouteillages et arrêts")]
    trace_geo_json: Annotated[
        dict[str, Any],
        Field(
            description="FeatureCollection : une ligne par étape, dans l'ordre, avec "
            "pointId, distanceKm, dureeMin et embouteillage"
        ),
    ]


class TourneeDetaillee(EtatTournee):
    points: list[Point]
    itineraire: ItineraireTrace | None


class TourneeEnCours(TourneeDetaillee):
    """Tout ce que le téléphone affiche et garde pour continuer sans réseau."""

    routes_ecartees: Annotated[
        list[Rue], Field(description="Autour de la tournée, pour l'engin du livreur")
    ]
    ecart_max_metres: Annotated[
        int, Field(description="Écart au chemin à partir duquel demander un recalcul")
    ]


class TourneePassee(EtatTournee):
    nombre_colis: int
    nombre_livres: int


class Historique(Schema):
    """Les totaux portent sur toutes les tournées passées, pas seulement sur la page."""

    nombre_tournees: int
    distance_totale_km: float
    total_livres: int
    tournees: list[TourneePassee]


def _tournee_du_livreur(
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


def _point(tournee: Tournee, point_id: uuid.UUID) -> PointLivraison:
    for point in tournee.points:
        if point.id == point_id:
            return point
    raise ErreurApi(404, "point_introuvable", "Ce point de livraison n'existe pas.")


def _refuser_si_archivee(tournee: Tournee) -> None:
    if tournee.statut == StatutTournee.ARCHIVEE:
        raise ErreurApi(409, "tournee_archivee", "Cette tournée est terminée.")


def _archiver_si_terminee(tournee: Tournee, fin: datetime) -> None:
    """EF2.5 : terminée quand il y a des livraisons et qu'elles sont toutes marquées."""
    if tournee.points and all(
        point.statut != StatutLivraison.A_LIVRER for point in tournee.points
    ):
        tournee.statut = StatutTournee.ARCHIVEE
        tournee.date_fin = fin


def _en_cours(session: Session, tournee: Tournee) -> TourneeEnCours:
    return TourneeEnCours(
        **TourneeDetaillee.model_validate(tournee).model_dump(),
        routes_ecartees=_routes_ecartees(session, tournee),
        ecart_max_metres=session.get_one(Parametres, 1).ecart_max_metres,
    )


def _routes_ecartees(session: Session, tournee: Tournee) -> list[Rue]:
    """EF4.5, limité aux environs : le livreur n'a pas besoin de toute la ville."""
    if tournee.itineraire is None:
        return []
    etapes = tournee.itineraire.trace_geo_json["features"]
    trace = [point for e in etapes for point in e["geometry"]["coordinates"]]
    trace += [[point.longitude, point.latitude] for point in tournee.points]
    longitudes, latitudes = zip(*trace, strict=True)
    marge = MARGE_ROUTES_ECARTEES_DEG
    ouest, est = min(longitudes) - marge, max(longitudes) + marge
    sud, nord = min(latitudes) - marge, max(latitudes) + marge

    interdite = (
        Route.interdite_moto
        if tournee.engin == TypeEngin.MOTO
        else Route.interdite_voiture
    )
    routes = session.scalars(
        select(Route).where(or_(interdite, Route.etat == EtatRoute.DEGRADEE))
    )
    return [
        Rue.model_validate(route)
        for route in routes
        if any(
            ouest <= longitude <= est and sud <= latitude <= nord
            for ligne in route.trace_geo_json["coordinates"]
            for longitude, latitude in ligne
        )
    ]


@routeur.post("", status_code=201, responses=reponses_erreur(401, 403, 409))
def creer_une_tournee(livreur: LivreurConnecte, session: SessionBase) -> TourneeDetaillee:
    tournee = Tournee(livreur_id=livreur.id, engin=livreur.engin)
    session.add(tournee)
    try:
        session.commit()
    except IntegrityError as erreur:
        session.rollback()
        raise ErreurApi(
            409, "tournee_deja_ouverte", "Vous avez déjà une tournée en cours."
        ) from erreur
    return TourneeDetaillee.model_validate(tournee)


@routeur.get("", responses=reponses_erreur(401, 403))
def consulter_l_historique(
    livreur: LivreurConnecte,
    session: SessionBase,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
) -> Historique:
    """Tournées passées, de la plus récente à la plus ancienne, par pages de 20."""
    passees = (
        Tournee.livreur_id == livreur.id,
        Tournee.statut == StatutTournee.ARCHIVEE,
    )
    livre = PointLivraison.statut == StatutLivraison.LIVRE
    nombre, distance = session.execute(
        select(
            func.count(), func.coalesce(func.sum(Tournee.distance_parcourue_km), 0)
        ).where(*passees)
    ).one()
    total_livres = session.scalar(
        select(func.count(PointLivraison.id)).join(Tournee).where(*passees, livre)
    )
    lignes = session.execute(
        select(
            Tournee,
            func.count(PointLivraison.id),
            func.count(PointLivraison.id).filter(livre),
        )
        .outerjoin(Tournee.points)
        .where(*passees)
        .group_by(Tournee.id)
        .order_by(Tournee.date_creation.desc(), Tournee.id)
        .limit(TOURNEES_PAR_PAGE)
        .offset((page - 1) * TOURNEES_PAR_PAGE)
    ).all()
    return Historique(
        nombre_tournees=nombre,
        distance_totale_km=distance,
        total_livres=total_livres or 0,
        tournees=[
            TourneePassee(
                **EtatTournee.model_validate(tournee).model_dump(),
                nombre_colis=colis,
                nombre_livres=livres,
            )
            for tournee, colis, livres in lignes
        ],
    )


@routeur.get("/en-cours", responses=reponses_erreur(401, 403, 404))
def consulter_la_tournee_en_cours(
    livreur: LivreurConnecte, session: SessionBase
) -> TourneeEnCours:
    """La seule tournée non archivée du livreur, qu'elle soit calculée ou non."""
    tournee = session.scalar(
        select(Tournee).where(
            Tournee.livreur_id == livreur.id, Tournee.statut != StatutTournee.ARCHIVEE
        )
    )
    if tournee is None:
        raise ErreurApi(
            404, "aucune_tournee_en_cours", "Vous n'avez pas de tournée en cours."
        )
    return _en_cours(session, tournee)


@routeur.get("/{tournee_id}", responses=reponses_erreur(401, 403, 404))
def consulter_une_tournee(
    tournee_id: uuid.UUID, livreur: LivreurConnecte, session: SessionBase
) -> TourneeDetaillee:
    """Après douze mois, `points` est vide : les lieux ont été effacés."""
    tournee = _tournee_du_livreur(session, livreur, tournee_id)
    if any(point.libelle_repere is None for point in tournee.points):
        etat = EtatTournee.model_validate(tournee).model_dump()
        return TourneeDetaillee(**etat, points=[], itineraire=None)
    return TourneeDetaillee.model_validate(tournee)


@routeur.post(
    "/{tournee_id}/calcul", responses=reponses_erreur(401, 403, 404, 409, 503)
)
def calculer_la_tournee(
    tournee_id: uuid.UUID,
    donnees: PositionDepart,
    livreur: LivreurLocalise,
    session: SessionBase,
) -> TourneeEnCours:
    """Calcule l'ordre de passage et le chemin des colis restants (EF7.1).

    À rappeler après un ajout ou un retrait, ou si le livreur s'écarte du chemin (RG8).
    Si la carte ne répond pas, la tournée et son dernier itinéraire restent en place.
    """
    depart = (donnees.latitude, donnees.longitude)
    refuser_hors_de_lome(depart)
    tournee = _tournee_du_livreur(session, livreur, tournee_id)
    _refuser_si_archivee(tournee)
    arrets = _arrets(tournee)
    if not arrets:
        raise ErreurApi(409, "tournee_vide", "Ajoutez au moins un colis à livrer.")
    engin = livreur.engin
    terrain = lire_terrain(session, engin)
    # Le calcul dure quelques secondes : la base n'attend pas pendant ce temps.
    session.commit()
    debut = datetime.now(UTC)
    resultat = calculer(depart, arrets, engin, terrain, debut)

    tournee = _tournee_du_livreur(session, livreur, tournee_id, modifier=True)
    if tournee.statut == StatutTournee.ARCHIVEE or set(_arrets(tournee)) != set(arrets):
        raise ErreurApi(
            409, "tournee_modifiee", "La tournée a changé pendant le calcul. Réessayez."
        )
    tournee.statut = StatutTournee.EN_COURS
    tournee.engin = engin
    _ranger_les_points(tournee, resultat)
    _enregistrer_l_itineraire(tournee, resultat, debut)
    session.commit()
    return _en_cours(session, tournee)


def _arrets(tournee: Tournee) -> list[Arret]:
    points = [p for p in tournee.points if p.statut == StatutLivraison.A_LIVRER]
    return [
        Arret(p.id, (p.latitude, p.longitude), p.priorite == PrioriteColis.URGENT)
        for p in sorted(points, key=lambda point: point.ajoute_le)
    ]


def _ranger_les_points(tournee: Tournee, resultat: Resultat) -> None:
    """Les colis déjà marqués gardent leur ordre et passent devant."""
    acces = dict.fromkeys(resultat.inaccessibles, AccesPoint.INACCESSIBLE)
    for etape in resultat.etapes:
        acces[etape.arret_id] = (
            AccesPoint.ROUTE_DEGRADEE if etape.route_degradee else AccesPoint.NORMAL
        )
    marques = [p.id for p in tournee.points if p.statut != StatutLivraison.A_LIVRER]
    ordre = marques + [etape.arret_id for etape in resultat.etapes]
    rangs = {identifiant: rang for rang, identifiant in enumerate(ordre, start=1)}
    for point in tournee.points:
        point.rang_passage = rangs.get(point.id)
        point.acces = acces.get(point.id, point.acces)


def _enregistrer_l_itineraire(
    tournee: Tournee, resultat: Resultat, debut: datetime
) -> None:
    if not resultat.etapes:
        tournee.itineraire = None
        return
    valeurs = {
        "calcule_le": debut,
        "distance_km": round(resultat.distance_km, 2),
        "duree_min": resultat.duree_min,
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


@routeur.post(
    "/{tournee_id}/points",
    status_code=201,
    responses=reponses_erreur(401, 403, 404, 409),
)
def ajouter_un_point(
    tournee_id: uuid.UUID,
    donnees: NouveauPoint,
    livreur: LivreurConnecte,
    session: SessionBase,
) -> Point:
    """Le point reste sans rang de passage jusqu'au prochain calcul."""
    refuser_hors_de_lome((donnees.latitude, donnees.longitude))
    tournee = _tournee_du_livreur(session, livreur, tournee_id, modifier=True)
    _refuser_si_archivee(tournee)
    restants = sum(p.statut == StatutLivraison.A_LIVRER for p in tournee.points)
    if restants >= POINTS_A_LIVRER_MAX:
        raise ErreurApi(
            409,
            "trop_de_points",
            f"Une tournée compte au plus {POINTS_A_LIVRER_MAX} colis à livrer.",
        )
    point = PointLivraison(**donnees.model_dump())
    tournee.points.append(point)
    session.commit()
    return Point.model_validate(point)


@routeur.put(
    "/{tournee_id}/points/{point_id}", responses=reponses_erreur(401, 403, 404, 409)
)
def modifier_un_point(
    tournee_id: uuid.UUID,
    point_id: uuid.UUID,
    donnees: ModificationPoint,
    livreur: LivreurConnecte,
    session: SessionBase,
) -> Point:
    """Changer la priorité retire le rang de passage jusqu'au prochain calcul."""
    tournee = _tournee_du_livreur(session, livreur, tournee_id, modifier=True)
    point = _point(tournee, point_id)
    _refuser_si_archivee(tournee)
    if point.statut != StatutLivraison.A_LIVRER:
        raise ErreurApi(
            409, "point_deja_marque", "Une livraison déjà marquée ne se modifie pas."
        )
    point.libelle_repere = donnees.libelle_repere
    if point.priorite != donnees.priorite:
        point.priorite = donnees.priorite
        point.rang_passage = None
        point.acces = None
    session.commit()
    return Point.model_validate(point)


@routeur.delete(
    "/{tournee_id}/points/{point_id}", responses=reponses_erreur(401, 403, 404, 409)
)
def retirer_un_point(
    tournee_id: uuid.UUID,
    point_id: uuid.UUID,
    livreur: LivreurConnecte,
    session: SessionBase,
) -> EtatTournee:
    """Retirer le dernier colis à livrer termine la tournée si d'autres sont marqués."""
    tournee = _tournee_du_livreur(session, livreur, tournee_id, modifier=True)
    point = _point(tournee, point_id)
    _refuser_si_archivee(tournee)
    if point.statut != StatutLivraison.A_LIVRER:
        raise ErreurApi(
            409, "point_deja_marque", "Une livraison déjà marquée ne se retire pas."
        )
    tournee.points.remove(point)
    if not tournee.points:
        tournee.itineraire = None
        tournee.statut = StatutTournee.EN_PREPARATION
    _archiver_si_terminee(tournee, datetime.now(UTC))
    session.commit()
    return EtatTournee.model_validate(tournee)


@routeur.put(
    "/{tournee_id}/points/{point_id}/statut",
    responses=reponses_erreur(401, 403, 404, 409),
)
def marquer_une_livraison(
    tournee_id: uuid.UUID,
    point_id: uuid.UUID,
    donnees: Marquage,
    livreur: LivreurConnecte,
    session: SessionBase,
) -> EtatTournee:
    """Peut être renvoyé sans risque, même quand la tournée vient d'être archivée (RG9)."""
    tournee = _tournee_du_livreur(session, livreur, tournee_id, modifier=True)
    point = _point(tournee, point_id)
    if point.statut != donnees.statut:
        _refuser_si_archivee(tournee)
        point.statut = donnees.statut
        tournee.statut = StatutTournee.EN_COURS
        maintenant = datetime.now(UTC)
        # L'horloge du téléphone peut être fausse.
        fin = max(donnees.marque_le or maintenant, tournee.date_creation)
        _archiver_si_terminee(tournee, min(fin, maintenant))
        session.commit()
    return EtatTournee.model_validate(tournee)


@routeur.put("/{tournee_id}/distance", responses=reponses_erreur(401, 403, 404, 409))
def enregistrer_la_distance(
    tournee_id: uuid.UUID,
    donnees: Distance,
    livreur: LivreurConnecte,
    session: SessionBase,
) -> EtatTournee:
    """Total additionné par le téléphone, envoyé une fois la tournée archivée."""
    tournee = _tournee_du_livreur(session, livreur, tournee_id, modifier=True)
    if tournee.statut != StatutTournee.ARCHIVEE:
        raise ErreurApi(409, "tournee_non_terminee", "Cette tournée n'est pas terminée.")
    tournee.distance_parcourue_km = donnees.distance_parcourue_km
    session.commit()
    return EtatTournee.model_validate(tournee)
