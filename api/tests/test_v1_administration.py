"""L'API de l'application Flutter, côté administration."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import erreurs
from app.administrateur import NouvelAdministrateur, enregistrer_administrateur
from app.enumerations import JOURS
from app.modeles import (
    DecisionCompte,
    LieuRepere,
    Livreur,
    Parametres,
    PlageEmbouteillage,
    Route,
)
from app.v1 import rues
from outils import CarteAVolDOiseau, Livra, ajouter_route, colis

REGLAGES = {
    "seuil_obstacle": 3,
    "seuil_reintegration": 2,
    "tranche_horaire_min": 60,
    "penalite_embouteillage_min": 0,
    "ecart_recalcul_m": 50,
    "seuil_methode_approchee": 10,
    "temps_calcul_max_s": 15,
    "facteur_penalite": 1.5,
    "duree_arret_min": 5,
}


class Equipe:
    def __init__(self, client: TestClient) -> None:
        self.client = client
        corps = {"email": "ama@exemple.tg", "mot_de_passe": "mot-de-passe-admin"}
        reponse = client.post("/v1/admin/auth/connexion", json=corps)
        assert reponse.status_code == 200
        self.acces = {"Authorization": f"Bearer {reponse.json()['jeton_acces']}"}

    def appeler(self, methode: str, chemin: str, corps: Any = None) -> Response:
        return self.client.request(
            methode, f"/v1/admin{chemin}", json=corps, headers=self.acces
        )

    def lire(self, chemin: str) -> Any:
        reponse = self.appeler("GET", chemin)
        assert reponse.status_code == 200, reponse.text
        return reponse.json()


@pytest.fixture
def equipe(client: TestClient, session: Session) -> Equipe:
    enregistrer_administrateur(
        session,
        NouvelAdministrateur(
            nom="Ama", email="ama@exemple.tg", mot_de_passe="mot-de-passe-admin"
        ),
    )
    return Equipe(client)


@pytest.fixture
def rue(session: Session) -> Route:
    session.add(
        LieuRepere(
            identifiant_externe="n1",
            nom="Dékon",
            nom_recherche="dekon",
            categorie="Quartier",
            latitude=6.13,
            longitude=1.2,
        )
    )
    return ajouter_route(session, 20, 0)


@pytest.fixture
def horloge(monkeypatch: pytest.MonkeyPatch) -> list[datetime]:
    """Trois heures plus tôt, pour pouvoir avancer dans le test."""
    heure = [datetime.now(UTC) - timedelta(hours=3)]
    monkeypatch.setattr(rues, "_maintenant", lambda: heure[0])
    return heure


def test_connexion(client: TestClient, equipe: Equipe) -> None:
    corps = {"email": "ama@exemple.tg", "mot_de_passe": "faux"}
    assert client.post("/v1/admin/auth/connexion", json=corps).status_code == 401
    assert equipe.appeler("GET", "/reglages").status_code == 200
    assert equipe.appeler("POST", "/auth/deconnexion").status_code == 204
    assert equipe.appeler("GET", "/reglages").status_code == 401


def test_un_livreur_n_ouvre_pas_l_administration(ouvrir: Callable[..., Livra]) -> None:
    assert ouvrir().appeler("GET", "/admin/comptes").status_code == 401


def test_statistiques(
    session: Session,
    equipe: Equipe,
    rue: Route,
    ouvrir: Callable[..., Livra],
    fausse_carte: CarteAVolDOiseau,
) -> None:
    livreurs = [ouvrir() for _ in range(3)]
    livreurs[0].creer(colis("A", 1))
    for livreur in livreurs:
        livreur.signaler(rue, "degradee")
    livreurs[0].signaler(rue, "interdite", "moto")
    ancien = session.scalars(select(Livreur)).first()
    assert ancien
    ancien.date_inscription -= timedelta(days=30)
    rue.plages.append(
        PlageEmbouteillage(
            jour=JOURS[datetime.now(UTC).weekday()],
            heure_debut=datetime(2026, 1, 1, 7).time(),
            heure_fin=datetime(2026, 1, 1, 8).time(),
        )
    )
    session.commit()

    lues = equipe.lire("/statistiques")
    assert lues.pop("calcul_moyen_s") >= 0
    jours = lues.pop("tournees_par_jour")
    assert len(jours) == 14
    assert jours[-1] == {"date": datetime.now(UTC).date().isoformat(), "tournees": 1}
    assert lues == {
        "livreurs_inscrits": 3,
        "inscrits_semaine": 2,
        "tournees_jour": 1,
        "signalements_24h": 4,
        "valides_24h": 3,
        "en_attente_24h": 1,
        "budget_pourcent": 0,
        "plages_embouteillage": [{"rue": "Rue 20", "plages": [{"debut": 7, "fin": 8}]}],
    }


def test_signalements_groupes(
    session: Session,
    equipe: Equipe,
    rue: Route,
    ouvrir: Callable[..., Livra],
    horloge: list[datetime],
) -> None:
    livreurs = [ouvrir() for _ in range(4)]
    for livreur in livreurs[:3]:
        livreur.signaler(rue, "degradee")
        horloge[0] += timedelta(minutes=1)
    livreurs[3].signaler(rue, "interdite", "voiture")

    lue = equipe.lire("/signalements?page=1&par_page=25")
    assert lue["total"] == 2
    assert lue["synthese"] == {
        "en_attente": 1,
        "pris_en_compte": 1,
        "routes_reintegrees": 0,
        "contredits_30j": 0,
    }
    interdite, degradee = lue["elements"]
    assert (interdite["type"], interdite["engin"]) == ("interdite", "voiture")
    assert (interdite["statut"], interdite["confirmations"]) == ("en_attente", 1)
    assert degradee["rue"] == {"nom": "Rue 20", "quartier": "Dékon"}
    # Le milieu de la rue, pas l'endroit où se trouvait un livreur.
    assert degradee["position"] == {"lat": pytest.approx(6.1305), "lng": 1.2}
    assert (degradee["statut"], degradee["confirmations"]) == ("pris_en_compte", 3)
    assert [a["avis"] for a in degradee["historique"]] == [
        "confirmation",
        "confirmation",
        "premier",
    ]
    numeros = [_numero(session, livreur) for livreur in livreurs]
    assert [a["compte"] for a in degradee["historique"]] == numeros[2::-1]

    for filtre, attendu in (
        ("statut=en_attente", ["interdite"]),
        ("type=degradee", ["degradee"]),
        ("q=dekon", ["interdite", "degradee"]),
        ("q=RUE%2020", ["interdite", "degradee"]),
        ("q=ailleurs", []),
        (f"compte={numeros[3]}", ["interdite"]),
        ("page=2&par_page=1", ["degradee"]),
    ):
        elements = equipe.lire(f"/signalements?{filtre}")["elements"]
        assert [e["type"] for e in elements] == attendu, filtre

    # Les auteurs d'un groupe, depuis sa fiche.
    comptes = equipe.lire(f"/comptes?signalement={degradee['id']}")
    assert {c["numero"] for c in comptes["elements"]} == set(numeros[:3])


def _numero(session: Session, livreur: Livra) -> str:
    numero = session.scalar(
        select(Livreur.numero).where(Livreur.telephone == livreur.telephone)
    )
    return f"{numero:04d}"


def test_embouteillage_dans_l_administration(
    equipe: Equipe,
    rue: Route,
    ouvrir: Callable[..., Livra],
    horloge: list[datetime],
) -> None:
    livreur = ouvrir()
    livreur.signaler(rue, "embouteillage")
    heure = horloge[0].hour
    horloge[0] += timedelta(hours=1)
    livreur.signaler(rue, "embouteillage")
    # Deux tranches différentes : deux groupes, comme pour la validation.
    elements = equipe.lire("/signalements")["elements"]
    assert [e["plage"]["debut"] for e in elements] == [(heure + 1) % 24, heure]


def test_reparation_et_contradiction(
    session: Session,
    equipe: Equipe,
    rue: Route,
    ouvrir: Callable[..., Livra],
    horloge: list[datetime],
) -> None:
    livreurs = [ouvrir() for _ in range(4)]
    for livreur in livreurs[:3]:
        livreur.signaler(rue, "degradee")
    horloge[0] += timedelta(hours=1)
    for livreur in livreurs[:2]:
        livreur.signaler(rue, "praticable")
    lue = equipe.lire("/signalements?type=degradee")
    # Réparé, le problème n'est plus à suivre ; il reste compté.
    assert lue["total"] == 0
    assert lue["synthese"]["routes_reintegrees"] == 1

    menteur = livreurs[3]
    menteur.signaler(rue, "degradee")
    horloge[0] += timedelta(minutes=30)
    for livreur in livreurs[:3]:
        livreur.signaler(rue, "praticable")
    (contredit,) = equipe.lire("/signalements?statut=contredit")["elements"]
    assert [a["avis"] for a in contredit["historique"]] == [
        *["contradiction"] * 3,
        "premier",
    ]

    lue = equipe.lire("/comptes?statut=a_examiner")
    assert lue["synthese"] == {
        "actifs": 3,
        "a_examiner": 1,
        "suspendus": 0,
        "inscrits_mois": 4,
    }
    (compte,) = lue["elements"]
    assert compte["telephone"] == menteur.telephone
    assert (compte["signalements"], compte["contredits"], compte["tournees"]) == (1, 1, 0)
    assert compte["contredits_recents"][0]["lieu"] == "Rue 20 · Dékon"

    # Suspendu sans motif : le livreur doit quand même en lire un.
    chemin = f"/comptes/{compte['id']}/suspension"
    suspendu = equipe.appeler("POST", chemin).json()
    assert suspendu["statut"] == "suspendu" and suspendu["date_suspension"]
    moi = menteur.appeler("GET", "/moi").json()
    assert moi["motif_suspension"] == "Signalements contredits par d'autres livreurs"
    assert moi["date_suspension"] == suspendu["date_suspension"]
    assert menteur.appeler("GET", "/tournees").status_code == 403
    # Deux fois ne compte qu'une fois.
    equipe.appeler("POST", chemin)
    decisions = session.scalars(select(DecisionCompte)).all()
    assert [(d.type, d.nom_administrateur) for d in decisions] == [("SUSPENSION", "Ama")]

    assert equipe.appeler("DELETE", chemin).json()["statut"] == "a_examiner"
    assert menteur.appeler("GET", "/tournees").status_code == 200


def test_suspendre_avec_un_motif(equipe: Equipe, ouvrir: Callable[..., Livra]) -> None:
    livreur = ouvrir()
    chemin = f"/comptes/{livreur.recu['livreur']['id']}/suspension"
    equipe.appeler("POST", chemin, {"motif": "Compte partagé"})
    assert livreur.appeler("GET", "/moi").json()["motif_suspension"] == "Compte partagé"
    assert equipe.appeler("POST", f"/comptes/{uuid4()}/suspension").status_code == 404


def test_chercher_un_compte(
    session: Session,
    equipe: Equipe,
    ouvrir: Callable[..., Livra],
    inscrire: Callable[..., dict[str, str]],
) -> None:
    livreurs = [ouvrir() for _ in range(3)]
    # Un compte de l'ancienne application, sans téléphone.
    inscrire()
    assert equipe.lire("/comptes")["total"] == 4
    numero = _numero(session, livreurs[1])
    for q in (numero, "90000002", "kossi 2"):
        (trouve,) = equipe.lire(f"/comptes?q={q}")["elements"]
        assert trouve["numero"] == numero
    assert equipe.lire("/comptes?q=zzz")["total"] == 0
    lue = equipe.lire("/comptes?page=2&par_page=3")
    assert (lue["page"], lue["total"], len(lue["elements"])) == (2, 4, 1)


def test_reglages(session: Session, equipe: Equipe) -> None:
    assert equipe.lire("/reglages") == REGLAGES | {
        "modifie_par": None,
        "modifie_le": None,
    }
    nouveaux = REGLAGES | {"seuil_obstacle": 4, "penalite_embouteillage_min": 8}
    recus = equipe.appeler("PUT", "/reglages", nouveaux).json()
    assert recus["modifie_par"] == "Ama" and recus["modifie_le"]
    assert equipe.lire("/reglages") == recus
    parametres = session.get_one(Parametres, 1)
    assert (parametres.seuil_validation, parametres.penalite_min) == (4, 8)


def test_facteur_et_duree_d_arret(session: Session, equipe: Equipe) -> None:
    nouveaux = REGLAGES | {"facteur_penalite": 2, "duree_arret_min": 8}
    equipe.appeler("PUT", "/reglages", nouveaux)
    # Une version qui ne les connaît pas ne les remet pas à leur valeur de départ.
    for absent in ("facteur_penalite", "duree_arret_min"):
        del nouveaux[absent]
    recus = equipe.appeler("PUT", "/reglages", nouveaux).json()
    assert (recus["facteur_penalite"], recus["duree_arret_min"]) == (2, 8)
    parametres = session.get_one(Parametres, 1)
    assert (parametres.facteur_penalite, parametres.duree_arret_min) == (2, 8)


@pytest.mark.parametrize(
    "champ, valeur",
    [
        # RG3 veut plusieurs livreurs.
        ("seuil_obstacle", 1),
        ("seuil_reintegration", 4),
        ("tranche_horaire_min", 45),
        ("penalite_embouteillage_min", 121),
        ("ecart_recalcul_m", 10),
        ("temps_calcul_max_s", 0),
        ("facteur_penalite", 0.5),
        ("duree_arret_min", 61),
    ],
)
def test_reglage_refuse(equipe: Equipe, champ: str, valeur: int) -> None:
    reponse = equipe.appeler("PUT", "/reglages", REGLAGES | {champ: valeur})
    assert reponse.status_code == 422
    assert list(reponse.json()["champs"]) == [champ]


def test_maintenance(equipe: Equipe, monkeypatch: pytest.MonkeyPatch) -> None:
    maintenant = datetime.now(UTC)
    monkeypatch.setattr(erreurs, "_pannes", [maintenant - timedelta(days=2), maintenant])
    lue = equipe.lire("/maintenance")
    assert lue["version_publiee"] == equipe.client.app.version  # type: ignore[attr-defined]
    assert lue["erreurs_24h"] == 1
