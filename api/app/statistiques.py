"""Statistiques d'usage, pour les administrateurs (EF9.4)."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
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


class Periode(StrEnum):
    """Des jours et des mois entiers, le jour ou le mois en cours compris."""

    SEPT_JOURS = "SEPT_JOURS"
    TRENTE_JOURS = "TRENTE_JOURS"
    DOUZE_MOIS = "DOUZE_MOIS"
    TOUT = "TOUT"


class Ecart(Schema):
    """Fin réelle moins fin prévue : positif quand les tournées finissent en retard.

    Des médianes, car une seule tournée oubliée jusqu'au lendemain fausserait une moyenne.
    """

    tournees_comparees: int
    median_min: float | None
    # À ajouter à dureeArretMin pour que les prévisions deviennent justes.
    median_par_arret_min: float | None


class Activite(Schema):
    """Un jour, ou un mois pour les longues périodes ; `debut` est son premier jour."""

    debut: date
    colis_livres: int = 0
    tournees_terminees: int = 0
    signalements_recus: int = 0


class Statistiques(Schema):
    par_mois: bool
    evolution: list[Activite]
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


def calculer_statistiques(session: Session, periode: Periode) -> Statistiques:
    """La période ne s'applique pas aux comptes inscrits et suspendus, comptés à ce jour."""
    aujourd_hui = datetime.now(UTC).date()
    par_mois = periode in (Periode.DOUZE_MOIS, Periode.TOUT)
    debut = _premier_jour(periode, aujourd_hui)
    depuis = debut and datetime(debut.year, debut.month, debut.day, tzinfo=UTC)
    return Statistiques(
        par_mois=par_mois,
        evolution=_evolution(session, depuis, par_mois, aujourd_hui),
        **_comptes(session),
        livreurs_actifs=_actifs(session, depuis),
        **_tournees(session, depuis),
        **_signalements(session, depuis),
        ecart_fin=_ecart(session, depuis),
    )


def _premier_jour(periode: Periode, aujourd_hui: date) -> date | None:
    if periode == Periode.SEPT_JOURS:
        return aujourd_hui - timedelta(days=6)
    if periode == Periode.TRENTE_JOURS:
        return aujourd_hui - timedelta(days=29)
    if periode == Periode.DOUZE_MOIS:
        # Le mois suivant, un an plus tôt.
        return _mois_suivant(aujourd_hui.replace(year=aujourd_hui.year - 1, day=1))
    return None


def _mois_suivant(jour: date) -> date:
    return (jour.replace(day=1) + timedelta(days=32)).replace(day=1)


def _etapes(debut: date, fin: date, par_mois: bool) -> Iterator[date]:
    while debut <= fin:
        yield debut
        debut = _mois_suivant(debut) if par_mois else debut + timedelta(days=1)


def _evolution(
    session: Session, depuis: datetime | None, par_mois: bool, aujourd_hui: date
) -> list[Activite]:
    """Sans trou : un jour sans activité est à zéro."""

    def etape(colonne: Any) -> Any:
        # Lomé est à UTC+0 toute l'année.
        return func.date_trunc("month" if par_mois else "day", colonne, "UTC").label("e")

    livres = func.count().filter(PointLivraison.statut == StatutLivraison.LIVRE)
    tournees = session.execute(
        select(etape(Tournee.date_fin), func.count(Tournee.id.distinct()), livres)
        .join(Tournee.points)
        .where(*_terminee(depuis))
        .group_by("e")
    ).all()
    signalements = session.execute(
        select(etape(Signalement.horodatage), func.count())
        .where(*_depuis(Signalement.horodatage, depuis))
        .group_by("e")
    ).all()
    connues = [ligne[0].astimezone(UTC).date() for ligne in [*tournees, *signalements]]
    premier = depuis.date() if depuis else min(connues, default=None)
    if premier is None:
        return []
    activites = {
        jour: Activite(debut=jour) for jour in _etapes(premier, aujourd_hui, par_mois)
    }
    # Rien ne se trouve après aujourd'hui, sauf si minuit passe pendant la lecture.
    for instant, nombre, colis in tournees:
        if activite := activites.get(instant.astimezone(UTC).date()):
            activite.tournees_terminees = nombre
            activite.colis_livres = colis
    for instant, nombre in signalements:
        if activite := activites.get(instant.astimezone(UTC).date()):
            activite.signalements_recus = nombre
    return list(activites.values())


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
