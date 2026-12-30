"""Moteur d'optimisation : ordre de passage et chemin d'une tournée (SS7, RG2, RG6, RG7).

Depuis sa position, le livreur va au colis le plus urgent (de 5 à 1), et à urgence égale
à celui qu'il atteint le plus vite ; puis au suivant, selon la même règle.
"""

import logging
import math
import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, time, timedelta
from itertools import groupby
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app import carte
from app.carte import CarteIndisponible, Chemin
from app.enumerations import JOURS, EtatRoute, JourSemaine, TypeEngin
from app.geographie import Position, distance_au_trace_m, distance_m
from app.modeles import Parametres, Route

journal = logging.getLogger(__name__)

# Rues cherchées autour d'un point pour savoir laquelle le dessert.
RAYON_DESSERTE_M = 200
# Une rue presque aussi proche que la plus proche dessert aussi le point (angle de rues).
MARGE_DESSERTE_M = 20
# Écarts d'arrondi entre la carte de Valhalla et la nôtre.
TOLERANCE_M = 1
# Même écart, le long d'un tronçon : moins que la distance entre deux rues parallèles.
TOLERANCE_TRACE_M = 5


@dataclass(frozen=True)
class Arret:
    id: uuid.UUID
    position: Position
    urgence: int


@dataclass(frozen=True)
class Plage:
    jour: JourSemaine
    debut: time
    fin: time

    def contient(self, instant: datetime) -> bool:
        return (
            JOURS[instant.weekday()] == self.jour
            and self.debut <= instant.time()
            # Minuit marque la fin de la journée.
            and (instant.time() < self.fin or self.fin == time(0))
        )


@dataclass(frozen=True)
class RueConnue:
    """Ce que les signalements validés disent d'une rue, pour l'engin du livreur."""

    voie: int
    trace: dict[str, Any]
    interdite: bool = False
    degradee: bool = False
    plages: tuple[Plage, ...] = ()
    nom: str | None = None


@dataclass(frozen=True)
class Terrain:
    rues: Sequence[RueConnue]
    facteur_penalite: float
    duree_arret_min: int
    penalite_min: int = 0

    def penaliser(self, duree_s: float) -> float:
        """Durée d'un trajet qui traverse un embouteillage probable (RG6)."""
        return duree_s * self.facteur_penalite + self.penalite_min * 60


@dataclass(frozen=True)
class Etape:
    arret_id: uuid.UUID
    trace: list[Position]
    distance_km: float
    duree_min: float
    # Le chemin traverse un embouteillage probable, plus rapide que le détour.
    embouteillage: bool
    # Le point n'est accessible que par une route dégradée.
    route_degradee: bool
    # Rues engorgées que le chemin emprunte, à montrer au livreur.
    engorgees: tuple[RueConnue, ...] = ()


@dataclass(frozen=True)
class Resultat:
    etapes: list[Etape]
    inaccessibles: set[uuid.UUID]
    duree_arret_min: int

    @property
    def distance_km(self) -> float:
        return sum(etape.distance_km for etape in self.etapes)

    @property
    def duree_min(self) -> int:
        """Trajets et arrêts, le dernier compris."""
        trajets = sum(etape.duree_min for etape in self.etapes)
        return math.ceil(trajets + self.duree_arret_min * len(self.etapes))


def lire_terrain(session: Session, engin: TypeEngin) -> Terrain:
    interdite = (
        Route.interdite_moto if engin == TypeEngin.MOTO else Route.interdite_voiture
    )
    routes = session.scalars(
        select(Route)
        .where(or_(interdite, Route.etat == EtatRoute.DEGRADEE, Route.plages.any()))
        .options(selectinload(Route.plages))
    )
    parametres = session.get_one(Parametres, 1)
    return Terrain(
        rues=[
            RueConnue(
                voie=int(route.identifiant_externe.split("/")[0]),
                trace=route.trace_geo_json,
                interdite=route.interdite_moto
                if engin == TypeEngin.MOTO
                else route.interdite_voiture,
                degradee=route.etat == EtatRoute.DEGRADEE,
                plages=tuple(
                    Plage(p.jour, p.heure_debut, p.heure_fin) for p in route.plages
                ),
                nom=route.nom_voie,
            )
            for route in routes
        ],
        facteur_penalite=parametres.facteur_penalite,
        duree_arret_min=parametres.duree_arret_min,
        penalite_min=parametres.penalite_min,
    )


def calculer(
    depart: Position,
    arrets: Sequence[Arret],
    engin: TypeEngin,
    terrain: Terrain,
    debut: datetime,
) -> Resultat:
    """Lève CarteIndisponible si le service de carte ne répond pas."""
    return _Calcul(depart, arrets, engin, terrain).lancer(debut)


# Rues désignées par leur rang dans terrain.rues.
type Rues = frozenset[int]


@dataclass(frozen=True)
class _Trajet:
    """Façon retenue d'aller d'un lieu à un autre."""

    depart: int
    arrivee: int
    duree_s: float
    distance_km: float
    evitees: Rues
    embouteillage: bool = False
    route_degradee: bool = False
    engorgees: Rues = frozenset()


@dataclass
class _Lieu:
    """Le départ ou un arrêt, avec la façon dont les rues le desservent."""

    position: Position
    # Rues écartées qu'il faut quand même emprunter pour atteindre ou quitter ce lieu.
    acces: Rues = frozenset()
    inaccessible: bool = False
    ecarts: dict[int, float] = field(default_factory=dict)


class _Calcul:
    def __init__(
        self,
        depart: Position,
        arrets: Sequence[Arret],
        engin: TypeEngin,
        terrain: Terrain,
    ) -> None:
        self.arrets = arrets
        self.engin = engin
        self.terrain = terrain
        self.rues = terrain.rues
        # Le lieu 0 est le départ ; l'arrêt n est au rang n + 1.
        self.lieux = [_Lieu(depart), *(_Lieu(arret.position) for arret in arrets)]
        self.interdites = self._choisir(lambda rue: rue.interdite)
        self.ecartees = self._choisir(lambda rue: rue.interdite or rue.degradee)
        self.temps: dict[tuple[int, int], carte.Trajet | None] = {}

    def lancer(self, debut: datetime) -> Resultat:
        self._chercher_les_acces()
        restants = [
            rang
            for rang in range(1, len(self.lieux))
            if not self.lieux[rang].inaccessible
        ]
        self._mesurer(restants)

        trajets: list[_Trajet] = []
        ici, instant = 0, debut
        urgences = {self.arrets[r - 1].urgence for r in restants}
        for urgence in sorted(urgences, reverse=True):
            groupe = [r for r in restants if self.arrets[r - 1].urgence == urgence]
            while groupe:
                trajet = self._plus_rapide(ici, groupe, instant)
                if trajet is None:
                    # Rien ne mène à ceux qui restent, même par une route dégradée.
                    for rang in groupe:
                        self.lieux[rang].inaccessible = True
                    break
                trajets.append(trajet)
                ici = trajet.arrivee
                groupe.remove(ici)
                instant += timedelta(
                    seconds=trajet.duree_s, minutes=self.terrain.duree_arret_min
                )
        return Resultat(
            etapes=self._tracer(trajets),
            inaccessibles={
                arret.id
                for arret, lieu in zip(self.arrets, self.lieux[1:], strict=True)
                if lieu.inaccessible
            },
            duree_arret_min=self.terrain.duree_arret_min,
        )

    def _choisir(self, condition: Any) -> Rues:
        return frozenset(k for k, rue in enumerate(self.rues) if condition(rue))

    def _traces(self, rues: Rues) -> list[dict[str, Any]]:
        return [self.rues[k].trace for k in sorted(rues)]

    def _chercher_les_acces(self) -> None:
        """Voit quelles rues desservent chaque lieu.

        Valhalla accepte souvent de finir un trajet sur une rue écartée, sans le dire.
        """
        if not self.ecartees:
            return
        par_voie: dict[int, list[int]] = defaultdict(list)
        for k in self.ecartees:
            par_voie[self.rues[k].voie].append(k)

        proches = carte.trouver_voies_proches(
            [lieu.position for lieu in self.lieux], self.engin, RAYON_DESSERTE_M
        )
        for rang, (lieu, voies) in enumerate(zip(self.lieux, proches, strict=True)):
            if not voies:
                continue
            limite = distance_m(lieu.position, voies[0][1]) + MARGE_DESSERTE_M
            dessertes = [
                (
                    point,
                    frozenset(
                        k
                        for k in par_voie[voie]
                        if distance_au_trace_m(point, self.rues[k].trace) < TOLERANCE_M
                    ),
                )
                for voie, point in voies
                if distance_m(lieu.position, point) <= limite
            ]
            libre = next((point for point, rues in dessertes if not rues), None)
            if libre is not None:
                if dessertes[0][1]:
                    # Vise la rue libre, pas la rue écartée un peu plus proche.
                    lieu.position = libre
                continue
            permises = [
                (point, rues) for point, rues in dessertes if not rues & self.interdites
            ]
            if permises:
                lieu.position, lieu.acces = permises[0]
            elif rang == 0:
                # Le livreur est déjà sur une voie interdite : il faut bien qu'il en sorte.
                lieu.acces = dessertes[0][1]
            else:
                lieu.inaccessible = True

    def _mesurer(self, rangs: list[int]) -> None:
        if not rangs:
            return
        departs = [0, *rangs]
        matrice = self._matrice(departs, rangs, self.ecartees)
        for i, ligne in zip(departs, matrice, strict=True):
            for j, trajet in zip(rangs, ligne, strict=True):
                self.temps[i, j] = trajet

    def _matrice(
        self, departs: list[int], arrivees: list[int], evitees: Rues
    ) -> list[list[carte.Trajet | None]]:
        return carte.calculer_matrice(
            [self.lieux[i].position for i in departs],
            [self.lieux[j].position for j in arrivees],
            self.engin,
            self._traces(evitees),
        )

    def _plus_rapide(
        self, ici: int, groupe: list[int], instant: datetime
    ) -> _Trajet | None:
        trajets = self._atteindre(ici, groupe)
        if not trajets:
            return None
        engorgees = (
            self._choisir(
                lambda rue: any(plage.contient(instant) for plage in rue.plages)
            )
            - self.ecartees
        )
        if engorgees:
            # Au pire, le premier est pénalisé : au-delà de ce temps, aucun autre ne gagne.
            limite = self.terrain.penaliser(min(t.duree_s for t in trajets))
            trajets = self._comparer_aux_detours(
                [t for t in trajets if t.duree_s <= limite], engorgees
            )
        return min(trajets, key=lambda trajet: trajet.duree_s)

    def _atteindre(self, ici: int, groupe: list[int]) -> list[_Trajet]:
        """Trajets possibles vers le groupe, sans tenir compte des embouteillages."""
        trajets = []
        perdus: dict[Rues, list[int]] = defaultdict(list)
        for j in groupe:
            trajet = self.temps[ici, j]
            if trajet is None:
                perdus[self.lieux[ici].acces | self.lieux[j].acces].append(j)
            else:
                trajets.append(self._trajet(ici, j, trajet, self.ecartees))

        for acces, rangs in perdus.items():
            # D'abord en rouvrant seulement la rue du départ ou de l'arrivée, puis toutes
            # les routes dégradées. Les voies interdites restent écartées.
            for evitees, degradee in (
                (self.ecartees - acces, False),
                (self.interdites - acces, True),
            ):
                if not rangs or evitees == self.ecartees:
                    continue
                ligne = self._matrice([ici], rangs, evitees)[0]
                trouves = dict(zip(rangs, ligne, strict=True))
                trajets += [
                    self._trajet(ici, j, trajet, evitees, degradee)
                    for j, trajet in trouves.items()
                    if trajet is not None
                ]
                rangs = [j for j in rangs if trouves[j] is None]
        # Dans l'ordre de saisie, pour départager deux temps égaux toujours pareil.
        return sorted(trajets, key=lambda trajet: trajet.arrivee)

    def _trajet(
        self,
        i: int,
        j: int,
        trajet: carte.Trajet,
        evitees: Rues,
        degradee: bool = False,
    ) -> _Trajet:
        return _Trajet(
            depart=i,
            arrivee=j,
            duree_s=trajet.duree_s,
            distance_km=trajet.distance_km,
            evitees=evitees,
            route_degradee=degradee or bool(self.lieux[j].acces),
        )

    def _comparer_aux_detours(
        self, trajets: list[_Trajet], engorgees: Rues
    ) -> list[_Trajet]:
        """RG6 : traverser l'embouteillage avec la pénalité, ou le contourner."""
        compares = []
        a_comparer: dict[Rues, list[_Trajet]] = defaultdict(list)
        for trajet in trajets:
            if any(self._peut_passer_par(trajet, k) for k in engorgees):
                a_comparer[trajet.evitees].append(trajet)
            else:
                compares.append(trajet)

        for evitees, groupe in a_comparer.items():
            detours = self._matrice(
                [groupe[0].depart], [t.arrivee for t in groupe], evitees | engorgees
            )[0]
            for trajet, detour in zip(groupe, detours, strict=True):
                penalisee = self.terrain.penaliser(trajet.duree_s)
                # Un trajet qui ne croise pas l'embouteillage est son propre « détour ».
                if detour is not None and detour.duree_s <= penalisee:
                    compares.append(
                        replace(
                            trajet,
                            duree_s=detour.duree_s,
                            distance_km=detour.distance_km,
                            evitees=evitees | engorgees,
                        )
                    )
                else:
                    compares.append(
                        replace(
                            trajet,
                            duree_s=penalisee,
                            embouteillage=True,
                            engorgees=engorgees,
                        )
                    )
        return sorted(compares, key=lambda trajet: trajet.arrivee)

    def _peut_passer_par(self, trajet: _Trajet, k: int) -> bool:
        """Faux si passer par cette rue ferait, même à vol d'oiseau, plus que le trajet."""
        ecart = self._ecart(trajet.depart, k) + self._ecart(trajet.arrivee, k)
        return ecart <= trajet.distance_km * 1000 * 1.05 + 2 * RAYON_DESSERTE_M

    def _ecart(self, rang: int, k: int) -> float:
        lieu = self.lieux[rang]
        if k not in lieu.ecarts:
            lieu.ecarts[k] = distance_au_trace_m(lieu.position, self.rues[k].trace)
        return lieu.ecarts[k]

    def _tracer(self, trajets: list[_Trajet]) -> list[Etape]:
        etapes = []
        # Une seule demande pour les trajets successifs qui évitent les mêmes rues.
        for evitees, groupe in groupby(trajets, key=lambda trajet: trajet.evitees):
            suite = list(groupe)
            chemins = self._demander_les_chemins(suite, evitees)
            for trajet, chemin in zip(suite, chemins, strict=True):
                duree_s = chemin.trajet.duree_s
                if trajet.embouteillage:
                    duree_s = self.terrain.penaliser(duree_s)
                etapes.append(
                    Etape(
                        arret_id=self.arrets[trajet.arrivee - 1].id,
                        trace=chemin.trace,
                        distance_km=chemin.trajet.distance_km,
                        duree_min=duree_s / 60,
                        embouteillage=trajet.embouteillage,
                        route_degradee=trajet.route_degradee,
                        engorgees=self._traversees(chemin, trajet.engorgees),
                    )
                )
        return etapes

    def _traversees(self, chemin: Chemin, rues: Rues) -> tuple[RueConnue, ...]:
        """Celles dont le chemin suit au moins un tronçon : il passe alors en son milieu."""
        trace = {"coordinates": [[(lon, lat) for lat, lon in chemin.trace]]}
        return tuple(
            self.rues[k]
            for k in sorted(rues)
            if any(
                distance_au_trace_m(milieu, trace) < TOLERANCE_TRACE_M
                for milieu in carte.points_a_exclure(self.rues[k].trace)
            )
        )

    def _demander_les_chemins(
        self, suite: list[_Trajet], evitees: Rues
    ) -> Iterable[Chemin]:
        lieux = [suite[0].depart, *(trajet.arrivee for trajet in suite)]
        chemins = carte.tracer_chemins(
            [self.lieux[rang].position for rang in lieux],
            self.engin,
            self._traces(evitees),
        )
        if chemins is not None:
            return chemins
        if len(suite) > 1:
            # Un seul trajet pose problème : les autres gardent leur chemin.
            return [
                chemin
                for trajet in suite
                for chemin in self._demander_les_chemins([trajet], evitees)
            ]
        # La matrice a pourtant trouvé un temps pour ce trajet.
        journal.error("Valhalla donne un temps mais aucun chemin")
        raise CarteIndisponible
