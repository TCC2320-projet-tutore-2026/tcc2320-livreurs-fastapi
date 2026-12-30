"""Validation des signalements et connaissance du terrain (SS5, SS6, RG3, RG4, RG5).

On compte des livreurs différents, jamais des signalements, et tout est automatique.
"""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.enumerations import (
    JOURS,
    EtatRoute,
    JourSemaine,
    StatutCompte,
    StatutSignalement,
    TypeEngin,
    TypeSignalement,
)
from app.geographie import Position
from app.modeles import Livreur, Parametres, PlageEmbouteillage, Route, Signalement

# Un envoi répété, par exemple quand la réponse s'est perdue, ne crée pas de doublon.
DELAI_REPETITION = timedelta(minutes=5)


@dataclass(frozen=True)
class Sujet:
    """Ce dont parle un signalement : deux signalements concordent s'ils ont le même."""

    type: TypeSignalement
    engin: TypeEngin | None = None
    jour: JourSemaine | None = None
    # Tranche horaire, en minutes depuis minuit.
    debut: int = 0
    fin: int = 0


def sujet_embouteillage(instant: datetime, tranche_min: int) -> Sujet:
    lome = instant.astimezone(UTC)
    minutes = lome.hour * 60 + lome.minute
    debut = minutes - minutes % tranche_min
    return Sujet(
        TypeSignalement.EMBOUTEILLAGE,
        jour=JOURS[lome.weekday()],
        debut=debut,
        fin=debut + tranche_min,
    )


def sujets(signalement: Signalement, tranche_min: int = 60) -> set[Sujet]:
    """Un problème a un seul sujet ; « praticable » répond à tous ceux qu'il peut lever."""
    if signalement.type == TypeSignalement.EMBOUTEILLAGE:
        return {sujet_embouteillage(signalement.horodatage, tranche_min)}
    if signalement.type == TypeSignalement.VOIE_INTERDITE:
        return {Sujet(signalement.type, engin=signalement.engin_concerne)}
    if signalement.type == TypeSignalement.ROUTE_DEGRADEE:
        return {Sujet(signalement.type)}
    return {
        Sujet(TypeSignalement.ROUTE_DEGRADEE),
        # Un motard ne sait pas si la voie est ouverte aux voitures.
        Sujet(TypeSignalement.VOIE_INTERDITE, engin=signalement.engin_concerne),
        # Il n'a vu la rue dégagée que ce jour-là, à cette heure-là.
        sujet_embouteillage(signalement.horodatage, tranche_min),
    }


def _maintenant() -> datetime:
    return datetime.now(UTC)


def enregistrer_signalement(
    session: Session,
    livreur: Livreur,
    route: Route,
    type_signalement: TypeSignalement,
    engin_concerne: TypeEngin | None,
    position: Position,
    maintenant: datetime | None = None,
) -> Signalement:
    """La route doit être verrouillée, pour que deux signalements se comptent l'un l'autre."""
    maintenant = maintenant or _maintenant()
    deja_recu = session.scalar(
        select(Signalement)
        .where(
            Signalement.livreur_id == livreur.id,
            Signalement.route_id == route.id,
            Signalement.type == type_signalement,
            Signalement.engin_concerne.is_not_distinct_from(engin_concerne),
            Signalement.horodatage > maintenant - DELAI_REPETITION,
        )
        .order_by(Signalement.horodatage.desc())
        .limit(1)
    )
    nouveau = Signalement(
        livreur_id=livreur.id,
        route_id=route.id,
        type=type_signalement,
        engin_concerne=engin_concerne,
        latitude=position[0],
        longitude=position[1],
        horodatage=maintenant,
        statut=StatutSignalement.EN_ATTENTE,
    )
    parametres = session.get_one(Parametres, 1)
    tranche = parametres.tranche_horaire_min
    if deja_recu is not None and sujets(deja_recu, tranche) == sujets(nouveau, tranche):
        return deja_recu

    session.add(nouveau)
    session.flush()
    tous, suspendus = lire_les_signalements(session, route)
    appliquer(route, nouveau, tous, suspendus, parametres)
    return nouveau


def lire_les_signalements(
    session: Session, route: Route
) -> tuple[Sequence[Signalement], set[uuid.UUID]]:
    """Ceux de la route, du plus ancien au plus récent, et leurs auteurs suspendus."""
    tous = session.scalars(
        select(Signalement)
        .where(Signalement.route_id == route.id)
        .order_by(Signalement.horodatage, Signalement.id)
    ).all()
    suspendus = session.scalars(
        select(Livreur.id).where(
            Livreur.statut_compte == StatutCompte.SUSPENDU,
            Livreur.id.in_({signalement.livreur_id for signalement in tous}),
        )
    )
    return tous, set(suspendus)


def appliquer(
    route: Route,
    nouveau: Signalement,
    tous: Sequence[Signalement],
    suspendus: set[uuid.UUID],
    parametres: Parametres,
) -> None:
    """Met à jour les statuts et la route après un nouveau signalement.

    `tous` contient les signalements de la route, le nouveau compris, du plus ancien au plus
    récent. La parole d'un livreur suspendu ne compte plus.
    """
    tranche = parametres.tranche_horaire_min
    for sujet in sujets(nouveau, tranche):
        problemes = [
            signalement
            for signalement in tous
            if signalement.type == sujet.type and sujet in sujets(signalement, tranche)
        ]
        if nouveau.type != TypeSignalement.ROUTE_PRATICABLE:
            _confirmer(route, sujet, nouveau, problemes, suspendus, parametres)
            continue

        for signalement in problemes:
            if (
                signalement.livreur_id == nouveau.livreur_id
                and signalement.statut == StatutSignalement.EN_ATTENTE
            ):
                # Il constate lui-même que c'est fini : il n'avait pas menti.
                signalement.statut = StatutSignalement.LEVE
        votes = [
            s
            for s in tous
            if s.livreur_id not in suspendus and sujet in sujets(s, tranche)
        ]
        if est_connu(route, sujet):
            _lever(route, sujet, problemes, votes, nouveau, parametres)
        else:
            _contredire(problemes, votes, nouveau, parametres)


def _confirmer(
    route: Route,
    sujet: Sujet,
    nouveau: Signalement,
    problemes: list[Signalement],
    suspendus: set[uuid.UUID],
    parametres: Parametres,
) -> None:
    """RG3 : validé quand assez de livreurs différents disent la même chose."""
    en_attente = [s for s in problemes if s.statut == StatutSignalement.EN_ATTENTE]
    auteurs = {s.livreur_id for s in en_attente} - suspendus
    if not est_connu(route, sujet):
        if len(auteurs) < parametres.seuil_validation:
            return
        _retenir(route, sujet)
    for signalement in en_attente:
        _valider(signalement, nouveau.horodatage)


def _lever(
    route: Route,
    sujet: Sujet,
    problemes: list[Signalement],
    votes: list[Signalement],
    nouveau: Signalement,
    parametres: Parametres,
) -> None:
    """RG4 : la route revient dans les calculs, et ses auteurs avaient raison."""
    praticables = praticables_depuis_validation(problemes, votes)
    if len(praticables) < parametres.seuil_reintegration:
        return
    _oublier(route, sujet)
    for signalement in problemes:
        if signalement.statut in (
            StatutSignalement.VALIDE,
            StatutSignalement.EN_ATTENTE,
        ):
            signalement.statut = StatutSignalement.LEVE
    for signalement in praticables:
        _valider(signalement, nouveau.horodatage)


def praticables_depuis_validation(
    problemes: list[Signalement], votes: list[Signalement]
) -> list[Signalement]:
    validations = [
        s.valide_le
        for s in problemes
        if s.statut == StatutSignalement.VALIDE and s.valide_le is not None
    ]
    # Avant la validation, « praticable » ne disait pas que la route est réparée.
    depuis = min(validations, default=datetime.min.replace(tzinfo=UTC))
    return _derniers_mots_praticables(votes, depuis)


def _contredire(
    problemes: list[Signalement],
    votes: list[Signalement],
    nouveau: Signalement,
    parametres: Parametres,
) -> None:
    """Autant de livreurs qu'il en faut pour valider disent le contraire, depuis."""
    for signalement in problemes:
        if signalement.statut != StatutSignalement.EN_ATTENTE:
            continue
        praticables = _derniers_mots_praticables(votes, signalement.horodatage)
        if len(praticables) >= parametres.seuil_validation:
            signalement.statut = StatutSignalement.CONTREDIT
            for praticable in praticables:
                _valider(praticable, nouveau.horodatage)


def _derniers_mots_praticables(
    votes: Iterable[Signalement], depuis: datetime
) -> list[Signalement]:
    """Un par livreur, si son dernier mot sur le sujet est « praticable »."""
    derniers = {s.livreur_id: s for s in votes if s.horodatage > depuis}
    return [
        s for s in derniers.values() if s.type == TypeSignalement.ROUTE_PRATICABLE
    ]


def _valider(signalement: Signalement, instant: datetime) -> None:
    if signalement.statut == StatutSignalement.EN_ATTENTE:
        signalement.statut = StatutSignalement.VALIDE
        signalement.valide_le = instant


def en_minutes(plage: PlageEmbouteillage) -> tuple[int, int]:
    """Début et fin depuis minuit ; une fin à 00:00 est celle de la journée."""
    debut = plage.heure_debut.hour * 60 + plage.heure_debut.minute
    fin = plage.heure_fin.hour * 60 + plage.heure_fin.minute
    return debut, fin or 24 * 60


def _plages(route: Route, sujet: Sujet) -> list[PlageEmbouteillage]:
    """Celles que touche la tranche : sa durée a pu changer depuis leur validation."""
    touchees = []
    for plage in route.plages:
        debut, fin = en_minutes(plage)
        if plage.jour == sujet.jour and debut < sujet.fin and sujet.debut < fin:
            touchees.append(plage)
    return touchees


def est_connu(route: Route, sujet: Sujet) -> bool:
    """Le problème est déjà validé et pris en compte par le moteur."""
    if sujet.type == TypeSignalement.ROUTE_DEGRADEE:
        return route.etat == EtatRoute.DEGRADEE
    if sujet.type == TypeSignalement.EMBOUTEILLAGE:
        return bool(_plages(route, sujet))
    if sujet.engin == TypeEngin.MOTO:
        return route.interdite_moto
    return route.interdite_voiture


def _retenir(route: Route, sujet: Sujet) -> None:
    if sujet.type == TypeSignalement.EMBOUTEILLAGE:
        route.plages.append(
            PlageEmbouteillage(
                jour=sujet.jour,
                heure_debut=time(*divmod(sujet.debut, 60)),
                # Minuit (00:00) marque la fin de la dernière plage de la journée.
                heure_fin=time(*divmod(sujet.fin % (24 * 60), 60)),
            )
        )
    else:
        _changer_l_etat(route, sujet, True)


def _oublier(route: Route, sujet: Sujet) -> None:
    if sujet.type == TypeSignalement.EMBOUTEILLAGE:
        for plage in _plages(route, sujet):
            route.plages.remove(plage)
    else:
        _changer_l_etat(route, sujet, False)


def _changer_l_etat(route: Route, sujet: Sujet, probleme: bool) -> None:
    if sujet.type == TypeSignalement.ROUTE_DEGRADEE:
        route.etat = EtatRoute.DEGRADEE if probleme else EtatRoute.PRATICABLE
    elif sujet.engin == TypeEngin.MOTO:
        route.interdite_moto = probleme
    else:
        route.interdite_voiture = probleme


def compter_les_contredits(session: Session) -> list[tuple[Livreur, int, int]]:
    """EF6.4 : les comptes à surveiller, du plus au moins contredit.

    Avec le nombre de signalements contredits, puis le total. Les comptes suspendus y
    restent, pour pouvoir être réactivés. La suspension est décidée par le groupe (RG11).
    """
    contredits = func.count().filter(Signalement.statut == StatutSignalement.CONTREDIT)
    lignes = session.execute(
        select(Livreur, contredits, func.count(Signalement.id))
        .outerjoin(Signalement, Signalement.livreur_id == Livreur.id)
        .where(Livreur.date_fermeture.is_(None))
        .group_by(Livreur.id)
        .having(or_(contredits > 0, Livreur.statut_compte == StatutCompte.SUSPENDU))
        .order_by(contredits.desc(), Livreur.nom, Livreur.id)
    )
    return [(livreur, nombre, total) for livreur, nombre, total in lignes]
