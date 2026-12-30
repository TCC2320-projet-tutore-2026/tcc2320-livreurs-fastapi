from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.enumerations import StatutCompte, StatutTournee, TypeEngin, TypeSignalement
from app.modeles import (
    EchecConnexion,
    Livreur,
    Route,
    SessionLivreur,
    Signalement,
    Tournee,
)
from app.securite import DUREE_SESSION, empreinte
from main import app

COMPTE: dict[str, Any] = {
    "nom": "Kossi Mensah",
    "email": "kossi@exemple.tg",
    "motDePasse": "mot-de-passe-1",
    "engin": "MOTO",
    "consentementGps": True,
}
IDENTIFIANTS = {"email": COMPTE["email"], "motDePasse": COMPTE["motDePasse"]}

# Seules routes ouvertes sans connexion (EF1.1).
ROUTES_OUVERTES = {
    ("get", "/sante"),
    ("post", "/inscription"),
    ("post", "/connexion"),
    ("post", "/mot-de-passe/code"),
    ("post", "/mot-de-passe"),
    ("post", "/administration/connexion"),
    ("post", "/administration/mot-de-passe/code"),
    ("post", "/administration/mot-de-passe"),
    ("post", "/v1/auth/inscription"),
    ("post", "/v1/auth/connexion"),
    ("post", "/v1/auth/renouveler"),
    ("post", "/v1/auth/deconnexion"),
    ("post", "/v1/auth/mot-de-passe/code"),
    ("post", "/v1/auth/mot-de-passe"),
    ("post", "/v1/admin/auth/connexion"),
}


@pytest.fixture
def jeton(client: TestClient) -> str:
    return client.post("/inscription", json=COMPTE).json()["jeton"]


@pytest.fixture
def acces(jeton: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {jeton}"}


@pytest.fixture
def livreur(session: Session, jeton: str) -> Livreur:
    return session.scalars(select(Livreur)).one()


def suspendre(session: Session, livreur: Livreur) -> None:
    livreur.statut_compte = StatutCompte.SUSPENDU
    livreur.motif_suspension = "Faux signalements"
    session.commit()


def test_inscription(client: TestClient, session: Session) -> None:
    reponse = client.post(
        "/inscription", json=COMPTE | {"nom": "  Kossi Mensah ", "email": "Kossi@Exemple.TG"}
    )
    assert reponse.status_code == 201
    profil = reponse.json()["livreur"]
    assert profil["nom"] == "Kossi Mensah"
    assert profil["email"] == "kossi@exemple.tg"
    assert profil["engin"] == "MOTO"
    assert profil["consentementGps"] is True
    assert profil["dateConsentement"] is not None

    livreur = session.scalars(select(Livreur)).one()
    assert livreur.mot_de_passe_hache is not None
    assert livreur.mot_de_passe_hache.startswith("$argon2id$")
    assert COMPTE["motDePasse"] not in reponse.text
    assert "hache" not in reponse.text.lower()
    # Le jeton lui-même n'est pas en base.
    enregistre = session.scalars(select(SessionLivreur.jeton_hache)).one()
    assert enregistre == empreinte(reponse.json()["jeton"])


def test_inscription_sans_consentement(client: TestClient) -> None:
    reponse = client.post("/inscription", json=COMPTE | {"consentementGps": False})
    assert reponse.status_code == 201
    assert reponse.json()["livreur"]["dateConsentement"] is None


def test_email_deja_pris(client: TestClient, jeton: str) -> None:
    reponse = client.post("/inscription", json=COMPTE | {"email": "KOSSI@exemple.tg"})
    assert reponse.status_code == 409
    assert reponse.json()["code"] == "email_deja_pris"


@pytest.mark.parametrize(
    "champ, valeur",
    [
        ("nom", "   "),
        ("nom", "a" * 101),
        ("nom", "Kossi\x00"),
        ("email", "pas-un-email"),
        ("motDePasse", "court"),
        ("motDePasse", "a" * 129),
        ("engin", "VELO"),
        ("consentementGps", None),
        ("statutCompte", "ACTIF"),
    ],
)
def test_inscription_invalide(client: TestClient, champ: str, valeur: Any) -> None:
    reponse = client.post("/inscription", json=COMPTE | {champ: valeur})
    assert reponse.status_code == 422
    assert list(reponse.json()["champs"]) == [champ]


@pytest.mark.parametrize("champ", COMPTE)
def test_inscription_champ_manquant(client: TestClient, champ: str) -> None:
    corps = {cle: valeur for cle, valeur in COMPTE.items() if cle != champ}
    reponse = client.post("/inscription", json=corps)
    assert reponse.json()["champs"] == {champ: "Ce champ est obligatoire."}


def test_connexion_puis_deconnexion(client: TestClient, jeton: str) -> None:
    reponse = client.post("/connexion", json=IDENTIFIANTS | {"email": "KOSSI@exemple.tg"})
    assert reponse.status_code == 200
    nouveau = {"Authorization": f"Bearer {reponse.json()['jeton']}"}
    assert client.get("/moi", headers=nouveau).json()["nom"] == COMPTE["nom"]

    assert client.post("/deconnexion", headers=nouveau).status_code == 204
    assert client.get("/moi", headers=nouveau).status_code == 401
    # L'autre téléphone reste connecté.
    ancien = {"Authorization": f"Bearer {jeton}"}
    assert client.get("/moi", headers=ancien).status_code == 200


def test_connexion_refusee_sans_dire_pourquoi(client: TestClient, jeton: str) -> None:
    mauvais = client.post("/connexion", json=IDENTIFIANTS | {"motDePasse": "faux"})
    inconnu = client.post("/connexion", json=IDENTIFIANTS | {"email": "x@exemple.tg"})
    assert mauvais.status_code == inconnu.status_code == 401
    assert mauvais.json() == inconnu.json()


@pytest.mark.parametrize("email", [COMPTE["email"], "inconnu@exemple.tg"])
def test_trop_d_essais(
    client: TestClient, session: Session, jeton: str, email: str
) -> None:
    faux = {"email": email, "motDePasse": "faux"}
    for _ in range(5):
        assert client.post("/connexion", json=faux).status_code == 401
    bloque = client.post("/connexion", json=IDENTIFIANTS | {"email": email})
    assert bloque.status_code == 429
    assert "retry-after" in bloque.headers
    # Un autre email n'est pas touché.
    autre = client.post("/connexion", json=faux | {"email": "autre@exemple.tg"})
    assert autre.status_code == 401

    # Un quart d'heure plus tard, l'essai est de nouveau possible.
    for echec in session.scalars(select(EchecConnexion)):
        echec.horodatage = datetime.now(UTC) - timedelta(minutes=16)
    session.commit()
    attendu = 200 if email == COMPTE["email"] else 401
    reponse = client.post("/connexion", json=IDENTIFIANTS | {"email": email})
    assert reponse.status_code == attendu


def test_une_connexion_reussie_remet_les_essais_a_zero(
    client: TestClient, jeton: str
) -> None:
    for _ in range(2):
        for _ in range(4):
            client.post("/connexion", json=IDENTIFIANTS | {"motDePasse": "faux"})
        assert client.post("/connexion", json=IDENTIFIANTS).status_code == 200


def test_toutes_les_autres_routes_sont_fermees(client: TestClient) -> None:
    routes = {
        (methode, chemin)
        for chemin, methodes in app.openapi()["paths"].items()
        for methode in methodes
    }
    assert routes >= ROUTES_OUVERTES
    for methode, chemin in routes - ROUTES_OUVERTES:
        for entetes in ({}, {"Authorization": "Bearer faux"}):
            reponse = client.request(methode, chemin, headers=entetes, json={})
            assert reponse.status_code == 401, (methode, chemin)
            assert reponse.json()["code"] == "non_connecte"
            assert reponse.headers["www-authenticate"] == "Bearer"


def test_session_expiree_ou_prolongee(
    client: TestClient, session: Session, acces: dict[str, str]
) -> None:
    ouverte = session.scalars(select(SessionLivreur)).one()
    ouverte.expire_le = datetime.now(UTC) + timedelta(days=1)
    session.commit()
    assert client.get("/moi", headers=acces).status_code == 200
    restant = ouverte.expire_le - datetime.now(UTC)
    assert restant > DUREE_SESSION - timedelta(minutes=1)

    ouverte.expire_le = datetime.now(UTC) - timedelta(seconds=1)
    session.commit()
    assert client.get("/moi", headers=acces).status_code == 401


def test_modifier_le_profil(client: TestClient, acces: dict[str, str]) -> None:
    reponse = client.put("/moi", headers=acces, json={"nom": "Afi", "engin": "VOITURE"})
    assert reponse.status_code == 200
    relu = client.get("/moi", headers=acces).json()
    assert (relu["nom"], relu["engin"]) == ("Afi", "VOITURE")


def test_retirer_puis_redonner_le_consentement(
    client: TestClient, acces: dict[str, str]
) -> None:
    def changer(accord: bool) -> dict[str, Any]:
        corps = {"accord": accord}
        return client.put("/moi/consentement", headers=acces, json=corps).json()

    date_initiale = client.get("/moi", headers=acces).json()["dateConsentement"]
    # Confirmer un accord déjà donné ne change pas sa date.
    assert changer(True)["dateConsentement"] == date_initiale
    retire = changer(False)
    assert (retire["consentementGps"], retire["dateConsentement"]) == (False, None)
    redonne = changer(True)
    assert redonne["consentementGps"] is True
    assert redonne["dateConsentement"] > date_initiale


def test_compte_suspendu(
    client: TestClient, session: Session, livreur: Livreur, acces: dict[str, str]
) -> None:
    suspendre(session, livreur)
    # Dès la requête suivante, avec le jeton déjà obtenu.
    appels: list[Callable[[], Any]] = [
        lambda: client.get("/moi", headers=acces),
        lambda: client.put("/moi", headers=acces, json={"nom": "A", "engin": "MOTO"}),
        lambda: client.post("/connexion", json=IDENTIFIANTS),
    ]
    for appel in appels:
        reponse = appel()
        assert reponse.status_code == 403
        assert reponse.json()["code"] == "compte_suspendu"
        assert "Faux signalements" in reponse.json()["message"]
    # Le motif n'est donné qu'avec le bon mot de passe.
    reponse = client.post("/connexion", json=IDENTIFIANTS | {"motDePasse": "faux"})
    assert reponse.status_code == 401


def test_fermer_le_compte(
    client: TestClient, session: Session, livreur: Livreur, acces: dict[str, str]
) -> None:
    route = Route(identifiant_externe="1", trace_geo_json={})
    session.add(route)
    session.flush()
    session.add(
        Signalement(
            livreur_id=livreur.id,
            route_id=route.id,
            type=TypeSignalement.ROUTE_DEGRADEE,
            latitude=6.13,
            longitude=1.22,
        )
    )
    session.add(Tournee(livreur_id=livreur.id, engin=TypeEngin.MOTO))
    session.commit()

    faux = client.post("/moi/fermeture", headers=acces, json={"motDePasse": "faux"})
    assert faux.status_code == 403
    assert client.get("/moi", headers=acces).status_code == 200

    corps = {"motDePasse": COMPTE["motDePasse"]}
    assert client.post("/moi/fermeture", headers=acces, json=corps).status_code == 204

    assert (livreur.nom, livreur.email, livreur.mot_de_passe_hache) == (None,) * 3
    assert livreur.consentement_gps is False
    assert session.scalars(select(Signalement.livreur_id)).one() == livreur.id
    tournee = session.scalars(select(Tournee)).one()
    assert tournee.statut == StatutTournee.ARCHIVEE
    assert session.scalar(select(func.count()).select_from(SessionLivreur)) == 0

    assert client.get("/moi", headers=acces).status_code == 401
    assert client.post("/connexion", json=IDENTIFIANTS).status_code == 401
    # L'adresse peut resservir pour un nouveau compte.
    assert client.post("/inscription", json=COMPTE).status_code == 201


def test_fermeture_limitee_en_essais(
    client: TestClient, acces: dict[str, str]
) -> None:
    for _ in range(5):
        client.post("/moi/fermeture", headers=acces, json={"motDePasse": "faux"})
    corps = {"motDePasse": COMPTE["motDePasse"]}
    assert client.post("/moi/fermeture", headers=acces, json=corps).status_code == 429
