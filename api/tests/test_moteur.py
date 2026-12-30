"""Moteur d'optimisation, sur de petites villes imaginaires."""

import heapq
import random
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest

from app import carte
from app.carte import CarteIndisponible, Chemin, Trajet
from app.enumerations import JOURS, JourSemaine, TypeEngin
from app.geographie import Position, distance_m
from app.moteur import Arret, Plage, Resultat, RueConnue, Terrain, calculer

LUNDI_7H = datetime(2026, 12, 28, 7, 0, tzinfo=UTC)
POINTE = Plage(JourSemaine.LUNDI, time(7), time(8))
ARRET_MIN = 5


@dataclass(frozen=True)
class RueVille:
    nom: str
    bouts: tuple[str, str]
    minutes: float


class Ville:
    """Remplace Valhalla : des lieux, des rues et leur durée, et le plus court chemin.

    Comme Valhalla, elle ne connaît que des positions et des tracés à éviter.
    """

    def __init__(
        self, lieux: dict[str, Position], rues: list[tuple[str, str, str, float]]
    ) -> None:
        self.lieux = lieux
        self.rues = {nom: RueVille(nom, (a, b), minutes) for nom, a, b, minutes in rues}
        self.voies = {nom: numero for numero, nom in enumerate(self.rues, start=1)}
        self.demandes = 0

    def trace(self, nom: str) -> dict[str, Any]:
        a, b = (self.lieux[bout] for bout in self.rues[nom].bouts)
        return {
            "type": "MultiLineString",
            "coordinates": [[[a[1], a[0]], [b[1], b[0]]]],
        }

    def connue(self, nom: str, **etat: Any) -> RueConnue:
        return RueConnue(voie=self.voies[nom], trace=self.trace(nom), **etat)

    def nom_du_lieu(self, position: Position) -> str:
        return min(self.lieux, key=lambda nom: distance_m(self.lieux[nom], position))

    def aller(
        self, depart: str, evitees: Sequence[dict[str, Any]]
    ) -> dict[str, tuple[float, list[str]]]:
        voisins: dict[str, list[tuple[str, float]]] = {nom: [] for nom in self.lieux}
        for nom, rue in self.rues.items():
            if self.trace(nom) not in evitees:
                a, b = rue.bouts
                voisins[a].append((b, rue.minutes))
                voisins[b].append((a, rue.minutes))
        atteints: dict[str, tuple[float, list[str]]] = {}
        file = [(0.0, [depart])]
        while file:
            minutes, chemin = heapq.heappop(file)
            if chemin[-1] in atteints:
                continue
            atteints[chemin[-1]] = (minutes, chemin)
            for voisin, duree in voisins[chemin[-1]]:
                heapq.heappush(file, (minutes + duree, [*chemin, voisin]))
        return atteints

    def _trajet(self, minutes: float, chemin: list[str]) -> Trajet:
        metres = sum(
            distance_m(self.lieux[a], self.lieux[b]) for a, b in zip(chemin, chemin[1:])
        )
        return Trajet(duree_s=minutes * 60, distance_km=metres / 1000)

    def calculer_matrice(
        self,
        departs: Sequence[Position],
        arrivees: Sequence[Position],
        engin: TypeEngin,
        traces_a_eviter: Sequence[dict[str, Any]] = (),
    ) -> list[list[Trajet | None]]:
        self.demandes += 1
        lignes = []
        for depart in departs:
            atteints = self.aller(self.nom_du_lieu(depart), traces_a_eviter)
            noms = [self.nom_du_lieu(arrivee) for arrivee in arrivees]
            lignes.append(
                [self._trajet(*atteints[n]) if n in atteints else None for n in noms]
            )
        return lignes

    def tracer_chemins(
        self,
        arrets: Sequence[Position],
        engin: TypeEngin,
        traces_a_eviter: Sequence[dict[str, Any]] = (),
    ) -> list[Chemin] | None:
        chemins = []
        for a, b in zip(arrets, arrets[1:]):
            atteints = self.aller(self.nom_du_lieu(a), traces_a_eviter)
            trouve = atteints.get(self.nom_du_lieu(b))
            if trouve is None:
                return None
            trace = [self.lieux[nom] for nom in trouve[1]]
            chemins.append(Chemin(trajet=self._trajet(*trouve), trace=trace))
        return chemins

    def trouver_voies_proches(
        self, positions: Sequence[Position], engin: TypeEngin, rayon_m: int
    ) -> list[list[tuple[int, Position]]]:
        """Chaque lieu est au bout de ses rues : elles le desservent toutes."""
        return [
            [
                (self.voies[nom], self.lieux[lieu])
                for nom, rue in self.rues.items()
                if lieu in rue.bouts
            ]
            for lieu in map(self.nom_du_lieu, positions)
        ]


@pytest.fixture
def installer(monkeypatch: pytest.MonkeyPatch) -> Callable[[Ville], Ville]:
    def _installer(ville: Ville) -> Ville:
        for nom in ("calculer_matrice", "tracer_chemins", "trouver_voies_proches"):
            monkeypatch.setattr(carte, nom, getattr(ville, nom))
        return ville

    return _installer


def en_ligne(*noms: str) -> dict[str, Position]:
    """Des lieux tous les 1 km environ, d'ouest en est."""
    return {nom: (6.15, 1.18 + 0.009 * rang) for rang, nom in enumerate(noms)}


def arrets(ville: Ville, urgents: str = "", autres: str = "") -> list[Arret]:
    return [
        Arret(uuid.uuid5(uuid.NAMESPACE_DNS, nom), ville.lieux[nom], 5 if urgent else 1)
        for noms, urgent in ((autres, False), (urgents, True))
        for nom in noms
    ]


def lancer(
    ville: Ville,
    points: list[Arret],
    *rues: RueConnue,
    debut: datetime = LUNDI_7H,
    facteur: float = 1.5,
    penalite_min: int = 0,
) -> Resultat:
    terrain = Terrain(
        rues,
        facteur_penalite=facteur,
        duree_arret_min=ARRET_MIN,
        penalite_min=penalite_min,
    )
    return calculer(ville.lieux["D"], points, TypeEngin.MOTO, terrain, debut)


def passage(ville: Ville, resultat: Resultat) -> str:
    noms = {uuid.uuid5(uuid.NAMESPACE_DNS, nom): nom for nom in ville.lieux}
    return "".join(noms[etape.arret_id] for etape in resultat.etapes)


def chemin(ville: Ville, resultat: Resultat, rang: int = 0) -> str:
    return "".join(ville.nom_du_lieu(p) for p in resultat.etapes[rang].trace)


@pytest.fixture
def dossier(installer: Callable[[Ville], Ville]) -> Ville:
    """Exemple de la section 5.2 : A à 6 min ou 10 par le détour M, B à 8 min."""
    lieux = {
        "D": (6.150, 1.200),
        "A": (6.150, 1.220),
        "M": (6.160, 1.210),
        "B": (6.140, 1.190),
    }
    return installer(
        Ville(
            lieux,
            [("directe", "D", "A", 6), ("m1", "D", "M", 5), ("m2", "M", "A", 5)]
            + [("b", "D", "B", 8)],
        )
    )


def test_exemple_du_dossier(dossier: Ville) -> None:
    points = arrets(dossier, urgents="AB")
    assert passage(dossier, lancer(dossier, points)) == "AB"

    resultat = lancer(dossier, points, dossier.connue("directe", plages=(POINTE,)))
    assert passage(dossier, resultat) == "BA"
    # Ensuite, de B vers A : 14 min pénalisées en 21, ou 18 par le détour.
    assert [etape.duree_min for etape in resultat.etapes] == [8, 18]
    assert chemin(dossier, resultat, 1) == "BDMA"
    assert not any(etape.embouteillage for etape in resultat.etapes)
    assert resultat.duree_min == 8 + 18 + 2 * ARRET_MIN


def test_traverser_l_embouteillage_peut_etre_plus_rapide(dossier: Ville) -> None:
    """RG6 : A vaut 9 min en traversant et 10 par le détour."""
    points = arrets(dossier, urgents="A")
    engorgee = dossier.connue("directe", plages=(POINTE,))
    resultat = lancer(dossier, points, engorgee)
    assert chemin(dossier, resultat) == "DA"
    assert resultat.etapes[0].duree_min == 9
    assert resultat.etapes[0].embouteillage

    # Avec une pénalité double, le détour l'emporte.
    resultat = lancer(dossier, points, engorgee, facteur=2)
    assert chemin(dossier, resultat) == "DMA"
    assert resultat.etapes[0].duree_min == 10
    assert not resultat.etapes[0].embouteillage


def test_penalite_en_minutes(dossier: Ville) -> None:
    """Réglée dans l'administration Flutter, elle s'ajoute au facteur."""
    engorgee = replace(
        dossier.connue("directe", plages=(POINTE,)), nom="Bd du 13 Janvier"
    )
    points = arrets(dossier, urgents="A")
    resultat = lancer(dossier, points, engorgee, facteur=1, penalite_min=3)
    assert chemin(dossier, resultat) == "DA"
    assert resultat.etapes[0].duree_min == 9
    assert [rue.nom for rue in resultat.etapes[0].engorgees] == ["Bd du 13 Janvier"]

    # Cinq minutes de plus en font 11, et le détour 10.
    resultat = lancer(dossier, points, engorgee, facteur=1, penalite_min=5)
    assert chemin(dossier, resultat) == "DMA"
    assert resultat.etapes[0].engorgees == ()

    # Le point le plus proche ne cache pas un point à peine plus loin, sans bouchon.
    points = arrets(dossier, urgents="AB")
    resultat = lancer(dossier, points, engorgee, facteur=1, penalite_min=3)
    assert passage(dossier, resultat) == "BA"


def test_embouteillage_sans_detour(dossier: Ville) -> None:
    resultat = lancer(
        dossier, arrets(dossier, "B"), dossier.connue("b", plages=(POINTE,))
    )
    assert resultat.etapes[0].duree_min == 12
    assert resultat.etapes[0].embouteillage


@pytest.mark.parametrize(
    "debut, engorge",
    [
        (LUNDI_7H, True),
        (LUNDI_7H + timedelta(minutes=59), True),
        (LUNDI_7H - timedelta(seconds=1), False),
        (LUNDI_7H + timedelta(hours=1), False),
        (LUNDI_7H + timedelta(days=1), False),
        (LUNDI_7H + timedelta(days=7), True),
    ],
)
def test_jour_et_heure_de_l_embouteillage(
    dossier: Ville, debut: datetime, engorge: bool
) -> None:
    rue = dossier.connue("b", plages=(POINTE,))
    resultat = lancer(dossier, arrets(dossier, "B"), rue, debut=debut)
    assert resultat.etapes[0].embouteillage is engorge


def test_derniere_heure_de_la_journee() -> None:
    plage = Plage(JourSemaine.LUNDI, time(23), time(0))
    assert plage.contient(LUNDI_7H.replace(hour=23, minute=59))
    assert not plage.contient(LUNDI_7H.replace(hour=0))
    assert not plage.contient(LUNDI_7H.replace(hour=0) + timedelta(days=1))


def test_embouteillage_a_l_heure_ou_le_livreur_y_passe(
    installer: Callable[[Ville], Ville],
) -> None:
    """Parti à 7 h 45, il quitte A à 8 h : la rue suivante n'est plus engorgée à 7 h."""
    ville = installer(
        Ville(en_ligne("D", "A", "B"), [("a", "D", "A", 10), ("b", "A", "B", 10)])
    )
    points = arrets(ville, autres="AB")
    huit_heures = Plage(JourSemaine.LUNDI, time(8), time(9))
    debut = LUNDI_7H + timedelta(minutes=45)
    for plage, attendu in ((POINTE, False), (huit_heures, True)):
        resultat = lancer(ville, points, ville.connue("b", plages=(plage,)), debut=debut)
        assert resultat.etapes[1].embouteillage is attendu


def test_urgents_d_abord_puis_le_plus_vite_atteint(
    installer: Callable[[Ville], Ville],
) -> None:
    ville = installer(
        Ville(
            en_ligne("D", "A", "B", "C", "E"),
            [("1", "D", "A", 2), ("2", "A", "B", 2), ("3", "B", "C", 2)]
            + [("4", "C", "E", 2)],
        )
    )
    # A est tout près, mais les urgents passent avant, même au prix d'un détour.
    assert passage(ville, lancer(ville, arrets(ville, "EC", "AB"))) == "CEBA"
    assert passage(ville, lancer(ville, arrets(ville, "", "EBCA"))) == "ABCE"


def test_cinq_niveaux_d_urgence(installer: Callable[[Ville], Ville]) -> None:
    lieux = en_ligne("D", "A", "B", "C", "E")
    ville = installer(
        Ville(lieux, [(a + b, a, b, 2) for a, b in zip("DABC", "ABCE", strict=True)])
    )
    niveaux = {"A": 1, "B": 3, "C": 2, "E": 3}
    points = [
        replace(p, urgence=niveaux[nom])
        for nom, p in zip("ABCE", arrets(ville, "ABCE"), strict=True)
    ]
    # B avant E : même urgence, plus vite atteint. Puis 2, puis 1.
    assert passage(ville, lancer(ville, points)) == "BECA"


def test_le_plus_proche_n_est_pas_la_tournee_la_plus_courte(
    installer: Callable[[Ville], Ville],
) -> None:
    """RG2 : on ne remplace pas la règle par une optimisation de la distance totale."""
    ville = installer(
        Ville(
            en_ligne("B", "D", "A", "C"),
            [("1", "B", "D", 4), ("2", "D", "A", 3), ("3", "A", "C", 9)],
        )
    )
    # Commencer par B ferait 4 + 7 + 9 = 20 min. La règle donne 3 + 7 + 16 = 26 min.
    resultat = lancer(ville, arrets(ville, "", "ABC"))
    assert passage(ville, resultat) == "ABC"
    assert sum(etape.duree_min for etape in resultat.etapes) == pytest.approx(26)


def test_routes_ecartees_contournees(dossier: Ville) -> None:
    for etat in ({"degradee": True}, {"interdite": True}):
        resultat = lancer(
            dossier, arrets(dossier, "A"), dossier.connue("directe", **etat)
        )
        assert chemin(dossier, resultat) == "DMA"
        assert not resultat.etapes[0].route_degradee
        assert resultat.inaccessibles == set()


def test_point_sur_une_seule_rue_degradee(dossier: Ville) -> None:
    resultat = lancer(
        dossier, arrets(dossier, "AB"), dossier.connue("b", degradee=True)
    )
    assert passage(dossier, resultat) == "AB"
    assert [etape.route_degradee for etape in resultat.etapes] == [False, True]


def test_point_sur_une_seule_voie_interdite(dossier: Ville) -> None:
    points = arrets(dossier, "AB")
    for etat in ({"interdite": True}, {"interdite": True, "degradee": True}):
        resultat = lancer(dossier, points, dossier.connue("b", **etat))
        assert passage(dossier, resultat) == "A"
        assert resultat.inaccessibles == {points[1].id}
    # Seul point de la tournée : rien à tracer.
    resultat = lancer(dossier, points[1:], dossier.connue("b", interdite=True))
    assert resultat.etapes == []
    assert resultat.duree_min == 0


@pytest.fixture
def impasse(installer: Callable[[Ville], Ville]) -> Ville:
    """C est dans un quartier dont la seule entrée est la rue D-A."""
    return installer(
        Ville(
            en_ligne("E", "D", "A", "C"),
            [("entree", "D", "A", 3), ("interieure", "A", "C", 3), ("e", "E", "D", 9)],
        )
    )


def test_quartier_derriere_une_route_degradee(impasse: Ville) -> None:
    resultat = lancer(
        impasse, arrets(impasse, "CE"), impasse.connue("entree", degradee=True)
    )
    assert passage(impasse, resultat) == "CE"
    assert chemin(impasse, resultat) == "DAC"
    assert resultat.etapes[0].route_degradee


def test_quartier_derriere_une_voie_interdite(impasse: Ville) -> None:
    points = arrets(impasse, "C", "E")
    resultat = lancer(impasse, points, impasse.connue("entree", interdite=True))
    assert passage(impasse, resultat) == "E"
    assert resultat.inaccessibles == {
        point.id for point in points if point.position == impasse.lieux["C"]
    }


def test_livreur_deja_sur_une_voie_ecartee(impasse: Ville) -> None:
    """Il part de D, qui n'est relié au reste que par des rues écartées."""
    for etat in ({"interdite": True}, {"degradee": True}):
        rues = [impasse.connue("e", **etat), impasse.connue("entree", degradee=True)]
        resultat = lancer(impasse, arrets(impasse, "C"), *rues)
        assert passage(impasse, resultat) == "C"


def test_angle_de_rues(
    dossier: Ville, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le point est un peu plus près d'une voie interdite, mais une rue libre le dessert."""
    a = dossier.lieux["A"]
    a_10m, a_25m, a_60m = ((a[0] + metres / 111_320, a[1]) for metres in (10, 25, 60))
    interdite = replace(
        dossier.connue("m2", interdite=True),
        trace={"coordinates": [[[a[1], a_10m[0]], [a[1] + 0.01, a_10m[0]]]]},
    )
    libre = dossier.voies["directe"]
    for autre, accessible in ((a_25m, True), (a_60m, False)):
        monkeypatch.setattr(
            carte,
            "trouver_voies_proches",
            lambda positions, *_, autre=autre: [
                [],
                [(interdite.voie, a_10m), (libre, autre)],
            ],
        )
        points = arrets(dossier, "A")
        resultat = lancer(dossier, points, interdite)
        assert (resultat.inaccessibles == set()) is accessible


def test_sans_rue_ecartee_pas_de_recherche_d_acces(
    dossier: Ville, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(carte, "trouver_voies_proches", None)
    assert len(lancer(dossier, arrets(dossier, "AB")).etapes) == 2


def test_temps_sans_chemin(dossier: Ville, monkeypatch: pytest.MonkeyPatch) -> None:
    """Valhalla se contredit : mieux vaut une erreur qu'une tournée sans tracé."""
    monkeypatch.setattr(carte, "tracer_chemins", lambda *_: None)
    with pytest.raises(CarteIndisponible):
        lancer(dossier, arrets(dossier, "AB"))


def test_un_chemin_refuse_ne_prive_pas_les_autres(
    dossier: Ville, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        carte,
        "tracer_chemins",
        lambda arrets, *reste: None
        if len(arrets) > 2
        else dossier.tracer_chemins(arrets, *reste),
    )
    assert passage(dossier, lancer(dossier, arrets(dossier, "AB"))) == "AB"


def ville_au_hasard(hasard: random.Random) -> Ville:
    """Un quadrillage de 5 x 5 carrefours, avec des vitesses différentes selon la rue."""
    lettres = [chr(ord("D") + n) for n in range(25)]
    lieux = {
        lettre: (6.15 + 0.006 * (n // 5), 1.19 + 0.006 * (n % 5))
        for n, lettre in enumerate(lettres)
    }
    rues = []
    for n, a in enumerate(lettres):
        for voisin, existe in ((n + 1, n % 5 < 4), (n + 5, n < 20)):
            if existe:
                minutes = round(hasard.uniform(1, 6), 3)
                rues.append((f"{n}-{voisin}", a, lettres[voisin], minutes))
    return Ville(lieux, rues)


@pytest.mark.parametrize("graine", range(40))
def test_contre_un_calcul_naif(
    installer: Callable[[Ville], Ville], graine: int
) -> None:
    """Le moteur saute des comparaisons inutiles ; ici, on les fait toutes."""
    hasard = random.Random(graine)
    ville = installer(ville_au_hasard(hasard))
    noms = hasard.sample(list(ville.lieux)[1:], 9)
    points = arrets(ville, "".join(noms[:4]), "".join(noms[4:]))
    etats: list[dict[str, Any]] = [{"plages": (POINTE,)}, {"degradee": True}]
    etats += [{"interdite": True}, {"plages": (POINTE,)}]
    rues = [
        ville.connue(nom, **hasard.choice(etats)) for nom in hasard.sample(list(ville.rues), 14)
    ]
    ecartees = [rue.trace for rue in rues if rue.interdite or rue.degradee]
    engorgees = [rue.trace for rue in rues if rue.plages]

    resultat = lancer(ville, points, *rues)
    if any(etape.route_degradee for etape in resultat.etapes) or resultat.inaccessibles:
        # Les points mal desservis ont leurs propres tests.
        points = [
            point
            for point in points
            if point.id
            in {e.arret_id for e in resultat.etapes if not e.route_degradee}
        ]
        resultat = lancer(ville, points, *rues)

    ici, instant, attendu, durees = "D", LUNDI_7H, "", []
    for urgence in range(5, 0, -1):
        groupe = [ville.nom_du_lieu(p.position) for p in points if p.urgence == urgence]
        while groupe:
            normal = ville.aller(ici, ecartees)
            engorge = instant < LUNDI_7H + timedelta(hours=1)
            detour = ville.aller(ici, ecartees + engorgees)
            temps = {}
            for nom in groupe:
                minutes, trajet = normal[nom]
                croise = any(
                    ville.trace(rue) in engorgees
                    for rue, bouts in ((n, set(r.bouts)) for n, r in ville.rues.items())
                    for a, b in zip(trajet, trajet[1:])
                    if bouts == {a, b}
                )
                if engorge and croise:
                    minutes *= 1.5
                    if nom in detour:
                        minutes = min(minutes, detour[nom][0])
                temps[nom] = minutes
            ici = min(groupe, key=lambda nom: temps[nom])
            attendu += ici
            durees.append(temps[ici])
            groupe.remove(ici)
            instant += timedelta(minutes=temps[ici] + ARRET_MIN)

    assert passage(ville, resultat) == attendu
    assert [e.duree_min for e in resultat.etapes] == pytest.approx(durees)


def test_jours_dans_l_ordre_de_python() -> None:
    assert JOURS[LUNDI_7H.weekday()] == JourSemaine.LUNDI
    assert JOURS[6] == JourSemaine.DIMANCHE
