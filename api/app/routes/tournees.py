"""Tournées, points de livraison et historique (SS2, EF8.2)."""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import AwareDatetime, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.base import SessionBase
from app.enumerations import PrioriteColis, StatutLivraison, StatutTournee, TypeEngin
from app.erreurs import ErreurApi, reponses_erreur
from app.geographie import refuser_hors_de_lome
from app.modeles import Livreur, PointLivraison, Tournee
from app.schemas import Latitude, Longitude, Schema, Texte
from app.securite import LivreurConnecte

# Valhalla accepte 50 positions par calcul, départ compris.
POINTS_A_LIVRER_MAX = 40
TOURNEES_PAR_PAGE = 20

routeur = APIRouter(prefix="/tournees", tags=["Tournées"])


class NouveauPoint(Schema):
    libelle_repere: Annotated[Texte, Field(max_length=200)]
    latitude: Latitude
    longitude: Longitude
    priorite: PrioriteColis = PrioriteColis.NON_URGENT


class Marquage(Schema):
    statut: StatutLivraison
    marque_le: AwareDatetime | None = Field(
        default=None,
        description="Heure du téléphone, si l'envoi a dû attendre le retour du réseau",
    )


class Distance(Schema):
    distance_parcourue_km: Annotated[float, Field(ge=0, le=1000, allow_inf_nan=False)]


class Point(Schema):
    id: uuid.UUID
    libelle_repere: str
    latitude: float
    longitude: float
    priorite: PrioriteColis
    rang_passage: int | None
    statut: StatutLivraison


class EtatTournee(Schema):
    id: uuid.UUID
    date_creation: datetime
    date_fin: datetime | None
    statut: StatutTournee
    engin: TypeEngin
    distance_parcourue_km: float | None


class TourneeDetaillee(EtatTournee):
    points: list[Point]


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
) -> TourneeDetaillee:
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
    return TourneeDetaillee.model_validate(tournee)


@routeur.get("/{tournee_id}", responses=reponses_erreur(401, 403, 404))
def consulter_une_tournee(
    tournee_id: uuid.UUID, livreur: LivreurConnecte, session: SessionBase
) -> TourneeDetaillee:
    return TourneeDetaillee.model_validate(
        _tournee_du_livreur(session, livreur, tournee_id)
    )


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
