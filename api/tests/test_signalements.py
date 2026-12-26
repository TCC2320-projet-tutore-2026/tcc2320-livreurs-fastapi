from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import validation
from app.enumerations import EtatRoute, StatutCompte, TypeEngin
from app.modeles import Livreur, Parametres, Route, Signalement
from app.moteur import lire_terrain
from app.validation import compter_les_contredits

POSITION = {"latitude": 6.1319, "longitude": 1.2228}
LUNDI_7H = datetime(2026, 12, 28, 7, 10, tzinfo=UTC)

DEGRADEE, EMBOUTEILLAGE, INTERDITE, PRATICABLE = (
    "ROUTE_DEGRADEE",
    "EMBOUTEILLAGE",
    "VOIE_INTERDITE",
    "ROUTE_PRATICABLE",
)


class Rue:
    """Une rue et les livreurs qui la signalent, désignés par une lettre.

    Une minuscule est un motard, une majuscule un automobiliste.
    """

    def __init__(
        self,
        client: TestClient,
        session: Session,
        inscrire: Callable[..., dict[str, str]],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        self.client = client
        self.session = session
        self.inscrire = inscrire
        self.acces: dict[str, dict[str, str]] = {}
        self.ids: dict[str, Any] = {}
        self.route = Route(
            identifiant_externe="1/1",
            nom_voie="Rue des Hydrocarbures",
            trace_geo_json={
                "type": "MultiLineString",
                "coordinates": [[[1.2228, 6.1319], [1.2238, 6.1319]]],
            },
        )
        session.add(self.route)
        session.commit()
        self.heure = LUNDI_7H
        monkeypatch.setattr(validation, "_maintenant", lambda: self.heure)

    def attendre(self, **duree: float) -> None:
        self.heure += timedelta(**duree)

    def appeler(self, livreur: str, **corps: Any) -> Response:
        if livreur not in self.acces:
            self.acces[livreur] = self.inscrire("VOITURE" if livreur.isupper() else "MOTO")
            moi = self.client.get("/moi", headers=self.acces[livreur])
            self.ids[livreur] = moi.json()["id"]
        # Une minute entre deux signalements.
        self.attendre(minutes=1)
        return self.client.post(
            "/signalements",
            json={"routeId": str(self.route.id), **POSITION} | corps,
            headers=self.acces[livreur],
        )

    def signaler(self, livreurs: str, type_signalement: str, **corps: Any) -> str:
        """Renvoie le statut du dernier signalement."""
        for livreur in livreurs:
            reponse = self.appeler(livreur, type=type_signalement, **corps)
            assert reponse.status_code == 201, reponse.text
        return reponse.json()["statut"]

    def statuts(self, *types: str) -> list[str]:
        self.session.expire_all()
        requete = select(Signalement).order_by(Signalement.horodatage)
        return [
            signalement.statut.value
            for signalement in self.session.scalars(requete)
            if not types or signalement.type in types
        ]

    @property
    def etat(self) -> str:
        """Ce que les calculs voient."""
        self.session.expire_all()
        plages = sorted(
            f"{plage.jour.lower()} {plage.heure_debut:%H}-{plage.heure_fin:%H}"
            for plage in self.route.plages
        )
        etats = ["dégradée"] * (self.route.etat == EtatRoute.DEGRADEE)
        etats += ["interdite moto"] * self.route.interdite_moto
        etats += ["interdite voiture"] * self.route.interdite_voiture
        return ", ".join(etats + plages)


@pytest.fixture
def rue(
    client: TestClient,
    session: Session,
    inscrire: Callable[..., dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> Rue:
    return Rue(client, session, inscrire, monkeypatch)


def test_scenario_complet(rue: Rue) -> None:
    """Trois livreurs l'écartent des calculs, deux la font revenir."""
    assert rue.signaler("ab", DEGRADEE) == "EN_ATTENTE"
    assert rue.etat == ""
    assert not lire_terrain(rue.session, TypeEngin.MOTO).rues

    assert rue.signaler("c", DEGRADEE) == "VALIDE"
    assert rue.statuts() == ["VALIDE"] * 3
    assert rue.etat == "dégradée"
    assert lire_terrain(rue.session, TypeEngin.VOITURE).rues[0].degradee

    rue.attendre(days=30)
    assert rue.signaler("d", PRATICABLE) == "EN_ATTENTE"
    assert rue.etat == "dégradée"
    assert rue.signaler("e", PRATICABLE) == "VALIDE"
    assert rue.etat == ""
    assert rue.statuts() == ["LEVE"] * 3 + ["VALIDE"] * 2
    assert not lire_terrain(rue.session, TypeEngin.MOTO).rues

    # Elle peut se dégrader à nouveau ; les anciens signalements ne comptent plus.
    rue.attendre(days=30)
    assert rue.signaler("ab", DEGRADEE) == "EN_ATTENTE"
    assert rue.signaler("d", DEGRADEE) == "VALIDE"
    assert rue.etat == "dégradée"
    # Ni les anciens « praticable ».
    assert rue.signaler("e", PRATICABLE) == "EN_ATTENTE"
    assert rue.etat == "dégradée"


def test_contenu_de_la_reponse(rue: Rue) -> None:
    reponse = rue.appeler("a", type=INTERDITE)
    recu = reponse.json()
    assert recu["type"] == INTERDITE
    assert recu["enginConcerne"] == "MOTO"
    assert recu["route"]["nomVoie"] == "Rue des Hydrocarbures"
    assert recu["route"]["interditeMoto"] is False
    enregistre = rue.session.scalars(select(Signalement)).one()
    assert str(enregistre.livreur_id) == rue.ids["a"]
    assert (enregistre.latitude, enregistre.longitude) == (6.1319, 1.2228)
    assert enregistre.horodatage == rue.heure

    rue.signaler("b", INTERDITE)
    assert rue.appeler("c", type=INTERDITE).json()["route"]["interditeMoto"] is True


@pytest.mark.parametrize("type_signalement", [DEGRADEE, EMBOUTEILLAGE, INTERDITE])
def test_un_livreur_seul_ne_valide_rien(rue: Rue, type_signalement: str) -> None:
    for _ in range(5):
        # Le même jour de la semaine, à la même heure.
        rue.attendre(days=7, minutes=-1)
        assert rue.signaler("a", type_signalement) == "EN_ATTENTE"
    assert rue.etat == ""
    assert rue.signaler("bb", type_signalement) == "EN_ATTENTE"
    assert rue.signaler("c", type_signalement) == "VALIDE"


def test_un_livreur_seul_ne_reintegre_rien(rue: Rue) -> None:
    rue.signaler("abc", DEGRADEE)
    for _ in range(3):
        rue.attendre(days=1)
        assert rue.signaler("d", PRATICABLE) == "EN_ATTENTE"
    assert rue.etat == "dégradée"


def test_envoi_repete(rue: Rue) -> None:
    premier = rue.appeler("a", type=DEGRADEE).json()
    assert rue.appeler("a", type=DEGRADEE).json() == premier
    assert rue.statuts() == ["EN_ATTENTE"]
    # Un autre type, un autre livreur ou plus tard : c'est un nouveau signalement.
    rue.signaler("a", EMBOUTEILLAGE)
    rue.signaler("b", DEGRADEE)
    rue.attendre(minutes=5)
    rue.signaler("a", DEGRADEE)
    assert len(rue.statuts()) == 4
    # Deux minutes d'écart, mais deux tranches horaires.
    rue.heure = LUNDI_7H.replace(day=29, hour=9, minute=57)
    rue.signaler("aa", EMBOUTEILLAGE)
    assert len(rue.statuts()) == 5
    rue.signaler("a", EMBOUTEILLAGE)
    assert len(rue.statuts()) == 6


def test_signaler_ce_qui_est_deja_connu(rue: Rue) -> None:
    rue.signaler("abc", DEGRADEE)
    assert rue.signaler("d", DEGRADEE) == "VALIDE"
    rue.signaler("ef", PRATICABLE)
    assert rue.statuts(DEGRADEE) == ["LEVE"] * 4


def test_confirmer_un_probleme_ne_relance_pas_le_decompte(rue: Rue) -> None:
    """Sinon, un seul livreur pourrait empêcher à jamais une route de revenir."""
    rue.signaler("abc", DEGRADEE)
    rue.signaler("d", PRATICABLE)
    rue.signaler("a", DEGRADEE)
    rue.attendre(minutes=5)
    rue.signaler("a", DEGRADEE)
    assert rue.signaler("e", PRATICABLE) == "VALIDE"
    assert rue.etat == ""


def test_route_degradee_sans_signalement_valide(rue: Rue) -> None:
    """Un état posé autrement que par des signalements se lève de la même façon."""
    rue.route.etat = EtatRoute.DEGRADEE
    rue.session.commit()
    rue.signaler("ab", PRATICABLE)
    assert rue.etat == ""


def test_types_differents_ne_s_additionnent_pas(rue: Rue) -> None:
    rue.signaler("a", DEGRADEE)
    rue.signaler("b", INTERDITE)
    rue.signaler("c", EMBOUTEILLAGE)
    # Interdite aux voitures, ce n'est pas interdite aux motos.
    rue.signaler("AB", INTERDITE)
    assert rue.etat == ""
    assert set(rue.statuts()) == {"EN_ATTENTE"}


def test_routes_differentes_ne_s_additionnent_pas(rue: Rue) -> None:
    voisine = Route(identifiant_externe="2/1", trace_geo_json=rue.route.trace_geo_json)
    rue.session.add(voisine)
    rue.session.commit()
    rue.signaler("ab", DEGRADEE)
    assert rue.signaler("c", DEGRADEE, routeId=str(voisine.id)) == "EN_ATTENTE"
    assert rue.etat == ""


def test_voie_interdite_selon_l_engin(rue: Rue) -> None:
    rue.signaler("abc", INTERDITE)
    assert rue.etat == "interdite moto"
    # Un motard peut aussi avoir vu un panneau qui vise les voitures.
    rue.signaler("a", INTERDITE, enginConcerne="VOITURE")
    rue.signaler("AB", INTERDITE)
    assert rue.etat == "interdite moto, interdite voiture"

    # Deux automobilistes ne rouvrent la voie qu'aux voitures.
    rue.attendre(days=1)
    rue.signaler("CD", PRATICABLE)
    assert rue.etat == "interdite moto"
    assert rue.statuts(INTERDITE) == ["VALIDE"] * 3 + ["LEVE"] * 3
    # Un automobiliste et un motard ne suffisent pas pour les motos.
    assert rue.signaler("d", PRATICABLE) == "EN_ATTENTE"
    assert rue.etat == "interdite moto"
    rue.signaler("e", PRATICABLE)
    assert rue.etat == ""


def test_praticable_leve_l_etat_degrade_pour_tous(rue: Rue) -> None:
    rue.signaler("abc", DEGRADEE)
    rue.signaler("abc", INTERDITE)
    rue.attendre(days=1)
    rue.signaler("dD", PRATICABLE)
    # Un motard et un automobiliste : assez pour la chaussée, pas pour l'interdiction.
    assert rue.etat == "interdite moto"
    # Le « praticable » du premier motard compte encore, même s'il a déjà servi.
    rue.signaler("e", PRATICABLE)
    assert rue.etat == ""


def test_l_engin_garde_est_celui_du_moment(rue: Rue) -> None:
    rue.signaler("abc", INTERDITE)
    rue.signaler("d", PRATICABLE)
    profil = {"nom": "D", "engin": "VOITURE"}
    rue.client.put("/moi", json=profil, headers=rue.acces["d"])
    rue.signaler("e", PRATICABLE)
    assert rue.etat == ""


def test_embouteillage_meme_jour_et_meme_heure(rue: Rue) -> None:
    rue.signaler("a", EMBOUTEILLAGE)
    rue.attendre(hours=1)
    rue.signaler("b", EMBOUTEILLAGE)
    rue.attendre(days=1, hours=-1)
    rue.signaler("c", EMBOUTEILLAGE)
    assert rue.etat == ""
    # Le lundi suivant, à la même heure que le premier.
    rue.attendre(days=6)
    rue.signaler("d", EMBOUTEILLAGE)
    assert rue.etat == ""
    rue.attendre(days=7)
    assert rue.signaler("e", EMBOUTEILLAGE) == "VALIDE"
    assert rue.etat == "lundi 07-08"
    assert rue.statuts() == ["VALIDE", "EN_ATTENTE", "EN_ATTENTE", "VALIDE", "VALIDE"]

    plage = lire_terrain(rue.session, TypeEngin.MOTO).rues[0].plages[0]
    assert plage.contient(LUNDI_7H)
    assert not plage.contient(LUNDI_7H + timedelta(hours=1))


def test_embouteillage_a_cheval_sur_deux_heures(rue: Rue) -> None:
    rue.heure = LUNDI_7H.replace(minute=57)
    # 7 h 58, 7 h 59 et 8 h 00 : pas la même tranche.
    assert rue.signaler("abc", EMBOUTEILLAGE) == "EN_ATTENTE"


def test_embouteillage_avant_minuit(rue: Rue) -> None:
    rue.heure = LUNDI_7H.replace(day=27, hour=23)
    rue.signaler("abc", EMBOUTEILLAGE)
    assert rue.etat == "dimanche 23-00"


def test_embouteillage_leve_a_la_meme_heure_seulement(rue: Rue) -> None:
    rue.signaler("abc", EMBOUTEILLAGE)
    rue.attendre(hours=2)
    rue.signaler("de", PRATICABLE)
    rue.attendre(days=1, hours=-2)
    rue.signaler("fg", PRATICABLE)
    assert rue.etat == "lundi 07-08"

    rue.attendre(days=6)
    rue.signaler("d", PRATICABLE)
    rue.attendre(days=7)
    assert rue.signaler("e", PRATICABLE) == "VALIDE"
    assert rue.etat == ""
    assert rue.statuts(EMBOUTEILLAGE) == ["LEVE"] * 3


def test_contredit(rue: Rue) -> None:
    rue.signaler("ab", DEGRADEE)
    rue.signaler("cd", PRATICABLE)
    # Il faut autant de livreurs que pour valider, pas que pour réintégrer.
    assert rue.statuts(DEGRADEE) == ["EN_ATTENTE"] * 2
    rue.signaler("e", PRATICABLE)
    assert rue.statuts() == ["CONTREDIT"] * 2 + ["VALIDE"] * 3
    assert rue.etat == ""
    # Un signalement contredit ne compte plus.
    rue.attendre(days=1)
    assert rue.signaler("f", DEGRADEE) == "EN_ATTENTE"


def test_embouteillage_contredit(rue: Rue) -> None:
    rue.signaler("a", EMBOUTEILLAGE)
    rue.attendre(hours=1)
    rue.signaler("bcd", PRATICABLE)
    assert rue.statuts(EMBOUTEILLAGE) == ["EN_ATTENTE"]
    rue.attendre(days=7, hours=-1)
    rue.signaler("bcd", PRATICABLE)
    assert rue.statuts(EMBOUTEILLAGE) == ["CONTREDIT"]


def test_voie_interdite_contredite_par_le_meme_engin(rue: Rue) -> None:
    rue.signaler("a", INTERDITE)
    rue.signaler("ABC", PRATICABLE)
    assert rue.statuts(INTERDITE) == ["EN_ATTENTE"]
    rue.signaler("bcd", PRATICABLE)
    assert rue.statuts(INTERDITE) == ["CONTREDIT"]


def test_praticable_d_avant_ne_compte_pas(rue: Rue) -> None:
    """La rue allait bien, puis elle s'est abîmée : personne n'a menti."""
    rue.signaler("cde", PRATICABLE)
    rue.attendre(days=10)
    rue.signaler("a", DEGRADEE)
    rue.signaler("f", PRATICABLE)
    assert rue.statuts(DEGRADEE) == ["EN_ATTENTE"]
    rue.signaler("bg", DEGRADEE)
    assert rue.etat == "dégradée"
    # « f » s'est exprimé avant la validation.
    rue.signaler("h", PRATICABLE)
    assert rue.etat == "dégradée"


def test_seul_le_dernier_mot_compte(rue: Rue) -> None:
    # « a » revient sur son signalement : il n'est ni compté, ni contredit.
    rue.signaler("ab", DEGRADEE)
    rue.attendre(days=1)
    rue.signaler("a", PRATICABLE)
    assert rue.statuts() == ["LEVE", "EN_ATTENTE", "EN_ATTENTE"]
    assert rue.signaler("c", DEGRADEE) == "EN_ATTENTE"
    assert rue.signaler("d", DEGRADEE) == "VALIDE"

    # « e » la dit praticable, puis de nouveau dégradée.
    rue.signaler("e", PRATICABLE)
    rue.signaler("e", DEGRADEE)
    assert rue.signaler("f", PRATICABLE) == "EN_ATTENTE"
    assert rue.etat == "dégradée"
    rue.signaler("g", PRATICABLE)
    assert rue.etat == ""


def suspendre(rue: Rue, livreur: str) -> None:
    compte = rue.session.get_one(Livreur, rue.ids[livreur])
    compte.statut_compte = StatutCompte.SUSPENDU
    compte.motif_suspension = "Faux signalements"
    rue.session.commit()


def test_livreur_suspendu(rue: Rue) -> None:
    rue.signaler("ab", DEGRADEE)
    suspendre(rue, "a")
    reponse = rue.appeler("a", type=DEGRADEE)
    assert (reponse.status_code, reponse.json()["code"]) == (403, "compte_suspendu")
    # Ce qu'il avait dit ne compte plus.
    assert rue.signaler("c", DEGRADEE) == "EN_ATTENTE"
    assert rue.signaler("d", DEGRADEE) == "VALIDE"
    rue.signaler("e", PRATICABLE)
    suspendre(rue, "e")
    rue.signaler("f", PRATICABLE)
    assert rue.etat == "dégradée"


def test_compte_ferme(rue: Rue) -> None:
    """Ses signalements restent, et comptent toujours."""
    rue.signaler("ab", DEGRADEE)
    corps = {"motDePasse": "mot-de-passe"}
    reponse = rue.client.post("/moi/fermeture", json=corps, headers=rue.acces["a"])
    assert reponse.status_code == 204
    assert rue.signaler("c", DEGRADEE) == "VALIDE"


def test_seuils_lus_en_base(rue: Rue) -> None:
    parametres = rue.session.get_one(Parametres, 1)
    parametres.seuil_validation = 2
    parametres.seuil_reintegration = 1
    rue.session.commit()
    assert rue.signaler("ab", DEGRADEE) == "VALIDE"
    assert rue.signaler("c", PRATICABLE) == "VALIDE"
    assert rue.etat == ""


def test_comptes_contredits(rue: Rue) -> None:
    rue.signaler("ab", DEGRADEE)
    rue.signaler("a", INTERDITE)
    rue.signaler("cde", PRATICABLE)
    rue.signaler("f", EMBOUTEILLAGE)
    contredits = compter_les_contredits(rue.session)
    assert [(str(livreur.id), n, total) for livreur, n, total in contredits] == [
        (rue.ids["a"], 2, 2),
        (rue.ids["b"], 1, 1),
    ]
    # Repérer n'est pas suspendre (RG11).
    assert {livreur.statut_compte for livreur, _, _ in contredits} == {StatutCompte.ACTIF}

    corps = {"motDePasse": "mot-de-passe"}
    rue.client.post("/moi/fermeture", json=corps, headers=rue.acces["a"])
    assert len(compter_les_contredits(rue.session)) == 1


def test_refus(rue: Rue) -> None:
    def refus(**corps: Any) -> tuple[int, str]:
        reponse = rue.appeler("a", **({"type": DEGRADEE} | corps))
        return reponse.status_code, reponse.json()["code"]

    assert refus(routeId=str(uuid4())) == (404, "route_introuvable")
    assert refus(latitude=6.118, longitude=1.19) == (422, "hors_de_lome")
    assert refus(type="ACCIDENT") == (422, "donnees_invalides")
    assert refus(enginConcerne="MOTO") == (422, "donnees_invalides")
    assert refus(horodatage="2020-01-01T00:00:00Z") == (422, "donnees_invalides")
    rue.client.put(
        "/moi/consentement", json={"accord": False}, headers=rue.acces["a"]
    )
    assert refus() == (403, "consentement_requis")
    assert rue.statuts() == []
