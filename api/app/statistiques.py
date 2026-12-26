"""Statistiques d'usage, pour les administrateurs (EF9.4)."""

from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, func, select, union
from sqlalchemy.orm import Session

from app.enumerations import (
    StatutCompte,
    StatutLivraison,
    StatutSignalement,
    StatutTournee,
)
from app.modeles import Itineraire, Livreur, PointLivraison, Signalement, Tournee
from app.schemas import Schema


class Ecart(Schema):
    """Fin réelle moins fin prévue : positif quand les tournées finissent en retard.

    Des médianes, car une seule tournée oubliée jusqu'au lendemain fausserait une moyenne.
    """

    tournees_comparees: int
    median_min: float | None
    # À ajouter à dureeArretMin pour que les prévisions deviennent justes.
    median_par_arret_min: float | None


class Statistiques(Schema):
    livreurs_inscrits: int
    livreurs_suspendus: int
    livreurs_actifs: int
    tournees_terminees: int
    colis_livres: int
    clients_absents: int
    signalements_recus: int
    signalements_valides: int
    signalements_contredits: int
    ecart_fin: Ecart


def calculer_statistiques(session: Session, depuis: datetime | None) -> Statistiques:
    """`depuis` ne s'applique pas aux comptes inscrits et suspendus, comptés à ce jour."""
    return Statistiques(
        **_comptes(session),
        livreurs_actifs=_actifs(session, depuis),
        **_tournees(session, depuis),
        **_signalements(session, depuis),
        ecart_fin=_ecart(session, depuis),
    )


def _depuis(colonne: Any, depuis: datetime | None) -> list[ColumnElement[bool]]:
    return [] if depuis is None else [colonne >= depuis]


def _terminee(depuis: datetime | None) -> list[ColumnElement[bool]]:
    """Fermer son compte archive aussi la tournée en cours : elle n'est pas terminée."""
    return [
        Tournee.statut == StatutTournee.ARCHIVEE,
        Tournee.points.any(),
        ~Tournee.points.any(PointLivraison.statut == StatutLivraison.A_LIVRER),
        *_depuis(Tournee.date_fin, depuis),
    ]


def _comptes(session: Session) -> dict[str, int]:
    inscrits, suspendus = session.execute(
        select(
            func.count(),
            func.count().filter(Livreur.statut_compte == StatutCompte.SUSPENDU),
        ).where(Livreur.date_fermeture.is_(None))
    ).one()
    return {"livreurs_inscrits": inscrits, "livreurs_suspendus": suspendus}


def _actifs(session: Session, depuis: datetime | None) -> int:
    """Livreurs qui ont commencé une tournée ou envoyé un signalement."""
    actifs = union(
        select(Tournee.livreur_id).where(*_depuis(Tournee.date_creation, depuis)),
        select(Signalement.livreur_id).where(*_depuis(Signalement.horodatage, depuis)),
    ).subquery()
    return session.scalar(select(func.count()).select_from(actifs)) or 0


def _tournees(session: Session, depuis: datetime | None) -> dict[str, int]:
    tournees, livres, absents = session.execute(
        select(
            func.count(Tournee.id.distinct()),
            func.count().filter(PointLivraison.statut == StatutLivraison.LIVRE),
            func.count().filter(PointLivraison.statut == StatutLivraison.CLIENT_ABSENT),
        )
        .join(Tournee.points)
        .where(*_terminee(depuis))
    ).one()
    return {
        "tournees_terminees": tournees,
        "colis_livres": livres,
        "clients_absents": absents,
    }


def _signalements(session: Session, depuis: datetime | None) -> dict[str, int]:
    recus, valides, contredits = session.execute(
        select(
            func.count(),
            # Un signalement validé puis levé avait bien été validé.
            func.count(Signalement.valide_le),
            func.count().filter(Signalement.statut == StatutSignalement.CONTREDIT),
        ).where(*_depuis(Signalement.horodatage, depuis))
    ).one()
    return {
        "signalements_recus": recus,
        "signalements_valides": valides,
        "signalements_contredits": contredits,
    }


def _ecart(session: Session, depuis: datetime | None) -> Ecart:
    """La fin prévue est celle du dernier calcul, le seul que la base garde."""
    reelle = func.extract("epoch", Tournee.date_fin - Itineraire.calcule_le) / 60
    ecart = reelle - Itineraire.duree_min
    arrets = func.jsonb_array_length(Itineraire.trace_geo_json["features"])
    nombre, median, par_arret = session.execute(
        select(
            func.count(),
            func.percentile_cont(0.5).within_group(ecart),
            func.percentile_cont(0.5).within_group(ecart / arrets),
        )
        .select_from(Tournee)
        .join(Tournee.itineraire)
        # Une fin avant le calcul vient d'un téléphone mal à l'heure.
        .where(*_terminee(depuis), Tournee.date_fin >= Itineraire.calcule_le)
    ).one()
    return Ecart(
        tournees_comparees=nombre,
        median_min=None if median is None else round(median, 1),
        median_par_arret_min=None if par_arret is None else round(par_arret, 1),
    )
