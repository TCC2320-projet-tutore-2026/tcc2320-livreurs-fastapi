"""L'API de l'application Flutter, côté livreur. Les corps sont ceux qu'elle envoie."""

import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import carte
from app.carte import CarteIndisponible
from app.conservation import effacer_les_anciens_lieux
from app.enumerations import (
    EtatRoute,
    JourSemaine,
    PrioriteColis,
    StatutCompte,
    TypeEngin,
)
from app.modeles import (
    LieuRepere,
    Livreur,
    Parametres,
    PlageEmbouteillage,
    SessionLivreur,
    Signalement,
    Tournee,
)
from app.v1 import rues
from main import SansParametres
from outils import (
    DEPART,
    MOT_DE_PASSE,
    CarteAVolDOiseau,
    Livra,
    ajouter_route,
    colis,
)

LUNDI_17H = datetime(2026, 12, 28, 17, 10, tzinfo=UTC)


@pytest.fixture
def livra(ouvrir: Callable[..., Livra], fausse_carte: CarteAVolDOiseau) -> Livra:
    return ouvrir()


def noms(tournee: dict[str, Any]) -> list[str]:
    return [arret["libelle"] for arret in tournee["arrets"]]


# --- Compte


def test_inscription(client: TestClient, session: Session) -> None:
    app = Livra(client, 1, "voiture")
    assert app.recu["livreur"] == {
        "id": app.recu["livreur"]["id"],
        "nom": "Kossi 1",
        "telephone": "+22890000001",
        "email": None,
        "engin": "voiture",
        "statut": "actif",
        "date_consentement": None,
        "version_consentement": None,
        "motif_suspension": None,
        "date_suspension": None,
    }
    assert app.appeler("GET", "/moi").json() == app.recu["livreur"]
    livreur = session.scalars(select(Livreur)).one()
    assert livreur.email is None and not livreur.consentement_gps
    ouverte = session.scalars(select(SessionLivreur)).one()
    assert app.recu["jeton_renouvellement"] not in (
        ouverte.jeton_hache,
        ouverte.renouvellement_hache,
    )


@pytest.mark.parametrize(
    "champ, valeur",
    [
        ("telephone", "90123456"),
        ("telephone", "+2289012345"),
        ("telephone", "+229 90 12 34 56"),
        ("mot_de_passe", "court"),
        ("engin", "velo"),
        ("nom", " "),
    ],
)
def test_inscription_refusee(client: TestClient, champ: str, valeur: str) -> None:
    corps = {
        "nom": "Afi",
        "telephone": "+22890123456",
        "mot_de_passe": MOT_DE_PASSE,
        "engin": "moto",
    }
    reponse = client.post("/v1/auth/inscription", json=corps | {champ: valeur})
    assert reponse.status_code == 422
    assert list(reponse.json()["champs"]) == [champ]


def test_numero_deja_pris(client: TestClient) -> None:
    corps = {
        "nom": "Afi",
        "telephone": "+228 90 00 00 01",
        "mot_de_passe": MOT_DE_PASSE,
        "engin": "moto",
    }
    Livra(client, 1, "moto")
    reponse = client.post("/v1/auth/inscription", json=corps)
    assert reponse.status_code == 422
    assert reponse.json()["champs"] == {"telephone": "Ce numéro a déjà un compte."}


def test_connexion(client: TestClient) -> None:
    app = Livra(client, 1, "moto")
    corps = {"telephone": app.telephone, "mot_de_passe": MOT_DE_PASSE}
    reponse = client.post("/v1/auth/connexion", json=corps)
    assert reponse.status_code == 200
    assert reponse.json()["livreur"] == app.recu["livreur"]

    faux = corps | {"mot_de_passe": "autre-chose"}
    inconnu = corps | {"telephone": "+22899999999"}
    for essai in (faux, inconnu):
        assert client.post("/v1/auth/connexion", json=essai).status_code == 401
    for _ in range(4):
        client.post("/v1/auth/connexion", json=faux)
    assert client.post("/v1/auth/connexion", json=corps).status_code == 429


# --- Email facultatif et mot de passe oublié

EMAIL = "kossi@exemple.tg"
NOUVEAU = "nouveau-mot-2027"


def connexion(app: Livra, mot_de_passe: str) -> int:
    corps = {"telephone": app.telephone, "mot_de_passe": mot_de_passe}
    return app.client.post("/v1/auth/connexion", json=corps).status_code


def demander_un_code(app: Livra, telephone: str | None = None) -> int:
    corps = {"telephone": telephone or app.telephone}
    return app.client.post("/v1/auth/mot-de-passe/code", json=corps).status_code


def test_changer_d_email(client: TestClient) -> None:
    app = Livra(client, 1, "moto")
    sans = app.appeler("PATCH", "/moi", {"email": EMAIL})
    assert sans.status_code == 422
    assert list(sans.json()["champs"]) == ["mot_de_passe_actuel"]

    preuve = {"mot_de_passe_actuel": MOT_DE_PASSE}
    recu = app.appeler("PATCH", "/moi", {"email": "Kossi@Exemple.tg"} | preuve)
    assert recu.json()["email"] == EMAIL
    # Le renvoyer tel quel ne demande rien ; ne pas l'envoyer ne l'efface pas.
    assert app.appeler("PATCH", "/moi", {"email": EMAIL}).status_code == 200
    assert app.appeler("PATCH", "/moi", {"nom": "Afi"}).json()["email"] == EMAIL
    faux = app.appeler("PATCH", "/moi", {"email": "pas-un-email"} | preuve)
    assert list(faux.json()["champs"]) == ["email"]

    autre = Livra(client, 2, "moto")
    pris = autre.appeler("PATCH", "/moi", {"email": EMAIL} | preuve)
    assert pris.json()["champs"] == {"email": "Cet email a déjà un compte."}

    assert app.appeler("PATCH", "/moi", {"email": None}).status_code == 422
    retire = app.appeler("PATCH", "/moi", {"email": None} | preuve)
    assert retire.json()["email"] is None


def test_mot_de_passe_oublie(client: TestClient, boite_mail: list[EmailMessage]) -> None:
    corps = {
        "nom": "Afi",
        "telephone": "+22890123456",
        "mot_de_passe": MOT_DE_PASSE,
        "engin": "moto",
        "email": EMAIL,
    }
    recu = client.post("/v1/auth/inscription", json=corps).json()
    assert recu["livreur"]["email"] == EMAIL
    sans_email = Livra(client, 1, "moto")
    # Même réponse partout, mais un seul email part.
    for telephone in ("+22890123456", sans_email.telephone, "+22899999999"):
        assert demander_un_code(sans_email, telephone) == 204
    assert [message["To"] for message in boite_mail] == [EMAIL]
    # Un code par minute, même demandé par l'ancienne application.
    client.post("/mot-de-passe/code", json={"email": EMAIL})
    assert len(boite_mail) == 1

    trouve = re.search(r"\b\d{6}\b", boite_mail[0].get_content())
    assert trouve
    demande = {
        "telephone": "+22890123456",
        "code": f"{(int(trouve.group()) + 1) % 1_000_000:06}",
        "nouveau_mot_de_passe": NOUVEAU,
    }
    faux = client.post("/v1/auth/mot-de-passe", json=demande)
    assert (faux.status_code, faux.json()["code"]) == (400, "code_invalide")
    demande["code"] = trouve.group()
    # Le code d'un compte n'ouvre pas celui d'un autre.
    volee = demande | {"telephone": sans_email.telephone}
    assert client.post("/v1/auth/mot-de-passe", json=volee).status_code == 400
    assert client.post("/v1/auth/mot-de-passe", json=demande).status_code == 204
    assert client.post("/v1/auth/mot-de-passe", json=demande).status_code == 400

    # Tous les téléphones sont déconnectés, et seul le nouveau mot de passe ouvre.
    jeton = {"jeton_renouvellement": recu["jeton_renouvellement"]}
    assert client.post("/v1/auth/renouveler", json=jeton).status_code == 401
    acces = {"telephone": "+22890123456", "mot_de_passe": MOT_DE_PASSE}
    assert client.post("/v1/auth/connexion", json=acces).status_code == 401
    acces["mot_de_passe"] = NOUVEAU
    assert client.post("/v1/auth/connexion", json=acces).status_code == 200


# --- Accord et fermeture


def test_retirer_son_accord(session: Session, livra: Livra) -> None:
    livra.creer(colis("A", 1))
    profil = livra.appeler("DELETE", "/moi/consentement").json()
    assert profil["date_consentement"] is profil["version_consentement"] is None
    assert livra.appeler("DELETE", "/moi/consentement").json() == profil
    refus = livra.creer(colis("B", 1))
    assert (refus.status_code, refus.json()["code"]) == (403, "consentement_requis")
    assert livra.signaler(ajouter_route(session, 10, 1), "degradee").status_code == 403
    # Les livraisons en cours restent consultables et se marquent.
    assert livra.appeler("GET", "/tournees/en-cours").status_code == 200


def test_fermer_son_compte(session: Session, livra: Livra) -> None:
    livra.creer(colis("Chez Afi", 1))
    assert livra.signaler(ajouter_route(session, 10, 1), "degradee").status_code == 201
    faux = livra.appeler("POST", "/moi/fermeture", {"mot_de_passe": "autre"})
    assert faux.status_code == 422
    assert list(faux.json()["champs"]) == ["mot_de_passe"]
    assert livra.appeler("GET", "/moi").status_code == 200

    corps = {"mot_de_passe": MOT_DE_PASSE}
    assert livra.appeler("POST", "/moi/fermeture", corps).status_code == 204
    assert livra.appeler("GET", "/moi").status_code == 401
    assert connexion(livra, MOT_DE_PASSE) == 401
    session.expire_all()
    livreur = session.scalars(select(Livreur)).one()
    assert livreur.date_fermeture and not livreur.consentement_gps
    assert livreur.nom is livreur.telephone is livreur.email is None
    tournee = session.scalars(select(Tournee)).one()
    assert [(p.libelle_repere, p.latitude) for p in tournee.points] == [(None, None)]
    assert session.scalar(select(func.count(Signalement.id))) == 1
    # Le numéro redevient libre.
    assert Livra(livra.client, 1, "moto").recu["livreur"]["id"] != str(livreur.id)


def test_renouveler_la_session(client: TestClient, session: Session) -> None:
    app = Livra(client, 1, "moto")
    ouverte = session.scalars(select(SessionLivreur)).one()
    assert ouverte.expire_le < datetime.now(UTC) + timedelta(minutes=16)
    # Contrairement à l'ancienne application, utiliser le jeton ne le prolonge pas.
    assert app.appeler("GET", "/moi").status_code == 200
    session.refresh(ouverte)
    assert ouverte.expire_le < datetime.now(UTC) + timedelta(minutes=16)

    ouverte.expire_le = datetime.now(UTC) - timedelta(seconds=1)
    session.commit()
    assert app.appeler("GET", "/moi").status_code == 401

    renouvellement = {"jeton_renouvellement": app.recu["jeton_renouvellement"]}
    # Deux fois, comme si la première réponse s'était perdue.
    for _ in range(2):
        reponse = client.post("/v1/auth/renouveler", json=renouvellement)
        assert reponse.status_code == 200
        ancien, app.acces = app.acces, reponse.json()["jeton_acces"]
        assert app.appeler("GET", "/moi").status_code == 200
        app.acces, dernier = ancien, app.acces
        assert app.appeler("GET", "/moi").status_code == 401
        app.acces = dernier

    # Se connecter ailleurs ne ferme pas une session dont l'accès a expiré.
    ouverte = session.scalars(select(SessionLivreur)).one()
    ouverte.expire_le = datetime.now(UTC) - timedelta(seconds=1)
    session.commit()
    corps = {"telephone": app.telephone, "mot_de_passe": MOT_DE_PASSE}
    assert client.post("/v1/auth/connexion", json=corps).status_code == 200
    assert client.post("/v1/auth/renouveler", json=renouvellement).status_code == 200


def test_renouvellement_refuse(client: TestClient, session: Session) -> None:
    app = Livra(client, 1, "moto")
    corps = {"jeton_renouvellement": app.recu["jeton_renouvellement"]}
    ouverte = session.scalars(select(SessionLivreur)).one()
    livreur = session.scalars(select(Livreur)).one()

    livreur.statut_compte = StatutCompte.SUSPENDU
    livreur.motif_suspension = "Faux signalements"
    session.commit()
    reponse = client.post("/v1/auth/renouveler", json=corps)
    assert (reponse.status_code, reponse.json()["code"]) == (403, "compte_suspendu")

    ouverte.renouvellement_expire_le = datetime.now(UTC) - timedelta(seconds=1)
    session.commit()
    for jeton in (corps["jeton_renouvellement"], app.acces, "faux"):
        reponse = client.post("/v1/auth/renouveler", json={"jeton_renouvellement": jeton})
        assert reponse.status_code == 401


def test_deconnexion(client: TestClient) -> None:
    app = Livra(client, 1, "moto")
    # L'application envoie null si elle n'a plus de jeton.
    sans = client.post("/v1/auth/deconnexion", json={"jeton_renouvellement": None})
    assert sans.status_code == 204
    assert app.appeler("GET", "/moi").status_code == 200
    corps = {"jeton_renouvellement": app.recu["jeton_renouvellement"]}
    assert client.post("/v1/auth/deconnexion", json=corps).status_code == 204
    assert app.appeler("GET", "/moi").status_code == 401
    assert client.post("/v1/auth/renouveler", json=corps).status_code == 401


def test_compte_suspendu(client: TestClient, session: Session, livra: Livra) -> None:
    """Il se connecte et lit le motif ; tout le reste est refusé (EF1.5)."""
    livreur = session.scalars(select(Livreur)).one()
    livreur.statut_compte = StatutCompte.SUSPENDU
    livreur.motif_suspension = "Faux signalements"
    session.commit()
    corps = {"telephone": livra.telephone, "mot_de_passe": MOT_DE_PASSE}
    recu = client.post("/v1/auth/connexion", json=corps).json()["livreur"]
    assert (recu["statut"], recu["motif_suspension"]) == ("suspendu", "Faux signalements")
    assert livra.appeler("GET", "/moi").json()["statut"] == "suspendu"
    for reponse in (
        livra.creer(colis("A", 1)),
        livra.appeler("GET", "/tournees"),
        livra.appeler("GET", "/lieux?q=dekon"),
        livra.appeler("PATCH", "/moi", {"nom": "Afi"}),
    ):
        assert (reponse.status_code, reponse.json()["code"]) == (403, "compte_suspendu")


def test_modifier_le_profil(client: TestClient, livra: Livra) -> None:
    recu = livra.appeler("PATCH", "/moi", {"nom": "Afi", "engin": "voiture"}).json()
    assert (recu["nom"], recu["engin"]) == ("Afi", "voiture")
    assert recu["telephone"] == livra.telephone

    nouveau = {"telephone": "+22891111111"}
    for essai in (nouveau, nouveau | {"mot_de_passe_actuel": "autre-chose"}):
        reponse = livra.appeler("PATCH", "/moi", essai)
        assert reponse.status_code == 422
        assert reponse.json()["champs"] == {
            "mot_de_passe_actuel": "Ce mot de passe est incorrect."
        }
    bon = nouveau | {"mot_de_passe_actuel": MOT_DE_PASSE}
    assert livra.appeler("PATCH", "/moi", bon).json()["telephone"] == "+22891111111"

    autre = Livra(client, 77, "moto")
    reponse = autre.appeler("PATCH", "/moi", bon)
    assert reponse.json()["champs"] == {"telephone": "Ce numéro a déjà un compte."}


def test_changer_le_mot_de_passe(client: TestClient, livra: Livra) -> None:
    corps = {"telephone": livra.telephone, "mot_de_passe": MOT_DE_PASSE}
    ailleurs = client.post("/v1/auth/connexion", json=corps).json()
    faux = {"mot_de_passe_actuel": "x", "nouveau_mot_de_passe": "tout-nouveau"}
    assert livra.appeler("POST", "/moi/mot-de-passe", faux).status_code == 422
    bon = faux | {"mot_de_passe_actuel": MOT_DE_PASSE}
    assert livra.appeler("POST", "/moi/mot-de-passe", bon).status_code == 204

    assert livra.appeler("GET", "/moi").status_code == 200
    renouvellement = {"jeton_renouvellement": ailleurs["jeton_renouvellement"]}
    assert client.post("/v1/auth/renouveler", json=renouvellement).status_code == 401
    assert client.post("/v1/auth/connexion", json=corps).status_code == 401


def test_consentement_exige(client: TestClient, fausse_carte: CarteAVolDOiseau) -> None:
    app = Livra(client, 1, "moto")
    for reponse in (
        app.creer(colis("A", 1)),
        app.appeler("GET", "/rues/proches?lat=6.13&lng=1.2"),
    ):
        assert reponse.json()["code"] == "consentement_requis"
    corps = {"version": "2026-12", "date": "2020-01-01T00:00:00.000Z"}
    recu = app.appeler("POST", "/moi/consentement", corps).json()
    assert recu["version_consentement"] == "2026-12"
    # L'horloge du téléphone peut être fausse.
    assert recu["date_consentement"] > "2026"
    assert app.creer(colis("A", 1)).status_code == 201


def test_fermer_le_compte_efface_le_telephone(session: Session, livra: Livra) -> None:
    reponse = livra.client.post(
        "/moi/fermeture",
        json={"motDePasse": MOT_DE_PASSE},
        headers={"Authorization": f"Bearer {livra.acces}"},
    )
    assert reponse.status_code == 204
    livreur = session.scalars(select(Livreur)).one()
    assert (livreur.telephone, livreur.version_consentement) == (None, None)


def test_reglages_du_telephone(session: Session, livra: Livra) -> None:
    session.get_one(Parametres, 1).ecart_max_metres = 70
    session.commit()
    assert livra.appeler("GET", "/config").json() == {
        "ecart_recalcul_m": 70,
        "lectures_ecart": 3,
        "temps_calcul_max_s": 15,
        "version_min_android": 0,
        "version_texte_consentement": "2026-12",
    }


# --- Tournée


def test_creer_une_tournee(livra: Livra) -> None:
    reponse = livra.creer(
        colis("Loin", 4, 5),
        colis("Moyen", 2, 1),
        colis("Près", 1, 1),
        colis("Assez", 3, 4),
    )
    assert reponse.status_code == 201
    recue = reponse.json()
    # RG2 sur cinq niveaux : 5, puis 4, puis les deux « 1 », le plus vite atteint d'abord.
    assert noms(recue) == ["Loin", "Assez", "Moyen", "Près"]
    assert [a["rang"] for a in recue["arrets"]] == [1, 2, 3, 4]
    assert [a["distance_km"] for a in recue["arrets"]] == pytest.approx(
        [4, 1, 1, 1], abs=0.05
    )
    assert {a["statut"] for a in recue["arrets"]} == {"a_livrer"}
    assert recue["arrets"][0]["quartier"] == "Bè"
    assert recue["statut"] == "en_cours"
    assert recue["depart"] == {"lat": 6.13, "lng": 1.2}
    assert recue["distance_km"] == pytest.approx(7, abs=0.1)
    assert recue["duree_min"] == pytest.approx(14 + 4 * 5, abs=1)
    # Une seule ligne, sans point répété, en [longitude, latitude].
    ligne = recue["geometrie"]
    assert ligne["type"] == "LineString"
    assert len(ligne["coordinates"]) == 5
    assert ligne["coordinates"][0] == [1.2, 6.13]
    assert livra.appeler("GET", "/tournees/en-cours").json() == recue
    assert livra.appeler("GET", f"/tournees/{recue['id']}").json() == recue


def test_decrire_un_colis(session: Session, livra: Livra) -> None:
    decrit = colis("A", 1) | {"description": "  Carton bleu, portail vert  "}
    recue = livra.creer(decrit, colis("B", 2)).json()
    assert [a["description"] for a in recue["arrets"]] == ["Carton bleu, portail vert", ""]

    # Deux colis pour le même endroit se distinguent par leur description ; la même
    # demande renvoyée n'en ajoute toujours qu'un.
    for description, nombre in (("Sac", 3), ("Sac", 3), ("Enveloppe", 4)):
        ajout = colis("C", 3) | {"description": description}
        reponse = livra.recalculer(recue["id"], "ajout", colis_ajoute=ajout)
        assert len(reponse.json()["arrets"]) == nombre


@pytest.mark.parametrize("description", ["x" * 201, "deux\nlignes", None])
def test_description_refusee(livra: Livra, description: str | None) -> None:
    reponse = livra.creer(colis("A", 1) | {"description": description})
    assert reponse.status_code == 422


def test_l_ancienne_application_lit_la_meme_tournee(livra: Livra) -> None:
    livra.creer(colis("A", 1, 4), colis("B", 2, 3))
    acces = {"Authorization": f"Bearer {livra.acces}"}
    lue = livra.client.get("/tournees/en-cours", headers=acces).json()
    assert [p["priorite"] for p in lue["points"]] == [
        PrioriteColis.URGENT,
        PrioriteColis.NON_URGENT,
    ]


def test_remplacer_une_tournee_pas_commencee(session: Session, livra: Livra) -> None:
    premiere = livra.creer(colis("A", 1), colis("B", 2)).json()
    seconde = livra.creer(colis("C", 3)).json()
    assert noms(seconde) == ["C"]
    assert noms(livra.appeler("GET", "/tournees/en-cours").json()) == ["C"]
    assert session.scalar(select(func.count()).select_from(Tournee)) == 1

    assert premiere["id"] == seconde["id"]
    arret = seconde["arrets"][0]["id"]
    assert livra.marquer(seconde["id"], arret, "livre").status_code == 204
    reponse = livra.creer(colis("D", 1))
    assert reponse.status_code == 409
    assert noms(livra.appeler("GET", "/tournees/en-cours").json()) == ["C"]


@pytest.mark.parametrize(
    "liste, code",
    [
        ([], "tournee_vide"),
        ([colis("A", 1)] * 41, "trop_de_points"),
        ([colis("Accra", 1) | {"lat": 5.6, "lng": -0.2}], "hors_de_lome"),
        ([colis("A", 1, 6)], "donnees_invalides"),
        ([colis(" ", 1)], "donnees_invalides"),
    ],
)
def test_creation_refusee(
    session: Session, livra: Livra, liste: list[dict[str, Any]], code: str
) -> None:
    # Jamais 409 : l'application y lirait « tournée déjà en cours ».
    reponse = livra.creer(*liste)
    assert (reponse.status_code, reponse.json()["code"]) == (422, code)
    assert session.scalar(select(func.count()).select_from(Tournee)) == 0


def test_carte_en_panne(
    session: Session, livra: Livra, monkeypatch: pytest.MonkeyPatch
) -> None:
    def panne(*_: Any) -> None:
        raise CarteIndisponible

    tournee = livra.creer(colis("A", 1)).json()
    monkeypatch.setattr(carte, "calculer_matrice", panne)
    for reponse in (
        livra.creer(colis("B", 2)),
        livra.recalculer(tournee["id"], "ajout", colis_ajoute=colis("B", 2)),
    ):
        assert reponse.status_code == 503
    # Rien n'a bougé : la tournée tracée reste utilisable.
    assert livra.appeler("GET", "/tournees/en-cours").json() == tournee


def test_sans_tournee_en_cours(livra: Livra) -> None:
    assert livra.appeler("GET", "/tournees/en-cours").status_code == 404
    # Ouverte par l'ancienne application et pas encore calculée.
    acces = {"Authorization": f"Bearer {livra.acces}"}
    assert livra.client.post("/tournees", headers=acces).status_code == 201
    assert livra.appeler("GET", "/tournees/en-cours").status_code == 404
    assert livra.creer(colis("A", 1)).status_code == 201


def test_recalculer_apres_un_ecart_un_ajout_ou_un_retrait(livra: Livra) -> None:
    tournee = livra.creer(colis("A", 1), colis("B", 2)).json()
    a, b = (arret["id"] for arret in tournee["arrets"])
    livra.marquer(tournee["id"], a, "client_absent")

    ailleurs = DEPART | {"lng": 1.21}
    recue = livra.recalculer(tournee["id"], "ecart", position=ailleurs).json()
    assert [(x["id"], x["statut"]) for x in recue["arrets"]] == [
        (a, "client_absent"),
        (b, "a_livrer"),
    ]
    assert recue["depart"] == {"lat": 6.13, "lng": 1.21}

    urgent = colis("Urgent", 3, 5)
    recue = livra.recalculer(tournee["id"], "ajout", colis_ajoute=urgent).json()
    assert noms(recue) == ["A", "Urgent", "B"]
    # Renvoyé parce que la réponse s'est perdue : pas de doublon.
    recue = livra.recalculer(tournee["id"], "ajout", colis_ajoute=urgent).json()
    assert noms(recue) == ["A", "Urgent", "B"]

    for _ in range(2):
        recue = livra.recalculer(tournee["id"], "retrait", arret_retire=b).json()
        assert noms(recue) == ["A", "Urgent"]
    reponse = livra.recalculer(tournee["id"], "retrait", arret_retire=a)
    assert (reponse.status_code, reponse.json()["code"]) == (422, "point_deja_marque")

    # Le dernier à livrer retiré, il ne reste qu'à terminer.
    dernier = recue["arrets"][1]["id"]
    recue = livra.recalculer(tournee["id"], "retrait", arret_retire=dernier).json()
    assert noms(recue) == ["A"]
    assert recue["statut"] == "en_cours"
    fin = livra.appeler("POST", f"/tournees/{tournee['id']}/terminer")
    assert fin.json()["statut"] == "terminee"


def test_retirer_le_seul_colis_est_refuse(livra: Livra) -> None:
    tournee = livra.creer(colis("A", 1)).json()
    seul = tournee["arrets"][0]["id"]
    reponse = livra.recalculer(tournee["id"], "retrait", arret_retire=seul)
    assert (reponse.status_code, reponse.json()["code"]) == (422, "tournee_vide")


def test_marquage_pendant_un_recalcul(
    livra: Livra,
    fausse_carte: CarteAVolDOiseau,
) -> None:
    tournee = livra.creer(colis("A", 1), colis("B", 2)).json()
    a = tournee["arrets"][0]["id"]
    fausse_carte.pendant = lambda: livra.marquer(tournee["id"], a, "livre")
    reponse = livra.recalculer(tournee["id"], "ecart")
    assert (reponse.status_code, reponse.json()["code"]) == (409, "tournee_modifiee")


def test_marquer_annuler_terminer(session: Session, livra: Livra) -> None:
    tournee = livra.creer(colis("A", 1), colis("B", 3)).json()
    chemin = f"/tournees/{tournee['id']}"
    a, b = (arret["id"] for arret in tournee["arrets"])
    livra.marquer(tournee["id"], a, "livre")
    assert livra.appeler("POST", f"{chemin}/terminer").status_code == 422
    livra.marquer(tournee["id"], b, "livre")
    # Tout est marqué, mais l'application laisse encore cinq secondes pour annuler.
    assert livra.appeler("GET", chemin).json()["statut"] == "en_cours"
    livra.marquer(tournee["id"], b, "a_livrer")
    livra.marquer(tournee["id"], b, "client_absent")

    fin = livra.appeler("POST", f"{chemin}/terminer").json()
    assert fin["statut"] == "terminee"
    assert fin["distance_km"] == pytest.approx(3, abs=0.05)
    assert fin["duree_min"] >= 1 and fin["fin"] >= fin["debut"]
    assert livra.appeler("POST", f"{chemin}/terminer").json() == fin
    assert livra.appeler("GET", "/tournees/en-cours").status_code == 404

    assert livra.marquer(tournee["id"], b, "client_absent").status_code == 204
    assert livra.marquer(tournee["id"], b, "livre").status_code == 409
    assert livra.recalculer(tournee["id"], "ecart").status_code == 409


def test_terminer_avec_ses_mesures(session: Session, livra: Livra) -> None:
    def finir(**mesures: Any) -> Response:
        tournee = livra.creer(colis("A", 1)).json()
        livra.marquer(tournee["id"], tournee["arrets"][0]["id"], "livre")
        ouverte = session.get_one(Tournee, UUID(tournee["id"]))
        ouverte.date_creation -= timedelta(hours=2)
        session.commit()
        return livra.appeler("POST", f"/tournees/{tournee['id']}/terminer", mesures)

    # Sans réseau pendant une heure : la fin est celle de la dernière livraison.
    il_y_a_une_heure = datetime.now(UTC) - timedelta(hours=1)
    fin = finir(distance_km=7.25, fin=il_y_a_une_heure.isoformat()).json()
    assert fin["distance_km"] == 7.25
    assert datetime.fromisoformat(fin["fin"]) == il_y_a_une_heure
    assert fin["duree_min"] == 60

    # Une horloge fausse ne donne ni une fin future, ni une fin avant le début.
    for decalage in (timedelta(days=3), timedelta(days=-3)):
        fin = finir(fin=(datetime.now(UTC) + decalage).isoformat()).json()
        assert fin["debut"] <= fin["fin"]
        assert datetime.fromisoformat(fin["fin"]) <= datetime.now(UTC)
        assert fin["distance_km"] == pytest.approx(1, abs=0.05)

    assert finir(distance_km=-1).status_code == 422


def test_tournee_d_un_autre(livra: Livra, ouvrir: Callable[..., Livra]) -> None:
    tournee = livra.creer(colis("A", 1)).json()
    autre = ouvrir()
    chemin = f"/tournees/{tournee['id']}"
    for reponse in (
        autre.appeler("GET", chemin),
        autre.appeler("POST", f"{chemin}/terminer"),
        autre.recalculer(tournee["id"], "ecart"),
        autre.marquer(tournee["id"], tournee["arrets"][0]["id"], "livre"),
    ):
        assert reponse.status_code == 404


def test_routes_ecartees_et_acces(
    session: Session,
    livra: Livra,
    fausse_carte: CarteAVolDOiseau,
) -> None:
    ajouter_route(session, 10, 1, etat=EtatRoute.DEGRADEE)
    ajouter_route(session, 11, 2, interdite_moto=True)
    # Interdite aux voitures seulement, puis trop loin du chemin.
    ajouter_route(session, 12, 1.5, interdite_voiture=True)
    ajouter_route(session, 13, 9, etat=EtatRoute.DEGRADEE)
    ferme = colis("Fermé", 2)
    fausse_carte.voies[ferme["lat"], ferme["lng"]] = 11

    recue = livra.creer(colis("A", 3), ferme).json()
    # Un arrêt inaccessible garde un rang, après les autres.
    assert [(a["libelle"], a["rang"]) for a in recue["arrets"]] == [
        ("A", 1),
        ("Fermé", 2),
    ]
    assert [(r["nom"], r["motif"], r["type"]) for r in recue["routes_ecartees"]] == [
        ("Fermé", "inaccessible : seul accès interdit aux motos", "interdite"),
        ("Rue 10", "route dégradée", "degradee"),
        ("Rue 11", "interdit aux motos", "interdite"),
    ]
    assert len(recue["routes_ecartees"][1]["geometrie"]["coordinates"]) == 2


def test_embouteillage_traverse(session: Session, livra: Livra) -> None:
    """La fausse carte n'a pas de détour plus lent : on impose une rue sur le chemin."""
    tournee = livra.creer(colis("A", 2)).json()
    enregistree = session.scalars(select(Tournee)).one()
    trace = {"type": "MultiLineString", "coordinates": [[[1.205, 6.13], [1.206, 6.13]]]}
    contenu = dict(enregistree.itineraire.trace_geo_json)
    etape = contenu["features"][0]
    propriete = etape["properties"] | {
        "ruesEngorgees": [{"nom": "Bd du 13 Janvier", "trace": trace}]
    }
    contenu["features"] = [etape | {"properties": propriete}] * 2
    enregistree.itineraire.trace_geo_json = contenu
    session.commit()
    (traverse,) = livra.appeler("GET", f"/tournees/{tournee['id']}").json()[
        "embouteillages_traverses"
    ]
    assert traverse["nom"] == "Bd du 13 Janvier"
    assert traverse["geometrie"]["coordinates"] == [[1.205, 6.13], [1.206, 6.13]]


def test_historique_et_resume(session: Session, livra: Livra) -> None:
    for n in range(3):
        tournee = livra.creer(colis("A", 1), colis("B", 2)).json()
        for arret, statut in zip(
            tournee["arrets"], ("livre", "client_absent"), strict=True
        ):
            livra.marquer(tournee["id"], arret["id"], statut)
        livra.appeler("POST", f"/tournees/{tournee['id']}/terminer")
        enregistree = session.get_one(Tournee, tournee["id"])
        jours = timedelta(days=20 * n)
        enregistree.date_creation -= jours
        enregistree.date_fin -= jours
        session.commit()

    page = livra.appeler("GET", "/tournees?page=1&par_page=2").json()
    assert (page["page"], page["total"], len(page["elements"])) == (1, 3, 2)
    assert page["elements"][0]["fin"] > page["elements"][1]["fin"]
    assert len(page["elements"][0]["arrets"]) == 2
    # Une page reste légère : le chemin vient avec le détail.
    assert page["elements"][0]["geometrie"]["coordinates"] == []
    assert (
        len(livra.appeler("GET", "/tournees?page=2&par_page=2").json()["elements"]) == 1
    )

    for periode, tournees, jours in (("semaine", 1, 7), ("mois", 2, 30), ("tout", 3, 41)):
        resume = livra.appeler("GET", f"/moi/resume?periode={periode}").json()
        assert (resume["tournees"], resume["colis_livres"]) == (tournees, tournees)
        assert resume["distance_km"] == pytest.approx(2 * tournees, abs=0.1)
        assert len(resume["jours"]) == jours
        assert resume["jours"][-1] == {
            "date": datetime.now(UTC).date().isoformat(),
            "colis": 1,
        }


def test_tournee_dont_les_lieux_sont_effaces(session: Session, livra: Livra) -> None:
    tournee = livra.creer(colis("A", 1) | {"description": "Carton"}).json()
    livra.marquer(tournee["id"], tournee["arrets"][0]["id"], "livre")
    livra.appeler("POST", f"/tournees/{tournee['id']}/terminer")
    enregistree = session.scalars(select(Tournee)).one()
    enregistree.date_creation -= timedelta(days=400)
    enregistree.date_fin -= timedelta(days=400)
    session.commit()
    assert effacer_les_anciens_lieux(session) == 1
    session.commit()
    session.expire_all()
    recue = livra.appeler("GET", f"/tournees/{tournee['id']}").json()
    assert noms(recue) == ["Lieu effacé"]
    assert recue["arrets"][0]["quartier"] == recue["arrets"][0]["description"] == ""
    assert recue["geometrie"]["coordinates"] == []


# --- Lieux, rues et signalements


def lieu(session: Session, nom: str, lng: float, categorie: str = "Marché") -> None:
    session.add(
        LieuRepere(
            identifiant_externe=nom,
            nom=nom,
            nom_recherche=nom.lower(),
            categorie=categorie,
            latitude=6.13,
            longitude=lng,
        )
    )
    session.commit()


def test_lieux(session: Session, livra: Livra) -> None:
    lieu(session, "Lome", 1.2, "Quartier")
    lieu(session, "Nyekonakpoe", 1.203, "Quartier")
    lieu(session, "Assigame", 1.21)
    lieu(session, "Kpogan", 1.38)

    (trouve,) = livra.appeler("GET", "/lieux?q=asigame&lat=6.13&lng=1.2").json()
    assert (trouve["nom"], trouve["quartier"]) == ("Assigame", "Nyekonakpoe")
    assert (trouve["lat"], trouve["lng"]) == (6.13, 1.21)
    assert trouve["distance_km"] == pytest.approx(1.11, abs=0.01)
    assert livra.appeler("GET", "/lieux?q=asigame").json()[0]["distance_km"] is None

    proches = livra.appeler("GET", "/lieux?lat=6.13&lng=1.2").json()
    assert [p["nom"] for p in proches] == ["Lome", "Nyekonakpoe", "Assigame", "Kpogan"]
    assert proches[-1]["quartier"] == ""
    assert livra.appeler("GET", "/lieux").json() == []


@pytest.fixture
def horloge(monkeypatch: pytest.MonkeyPatch) -> list[datetime]:
    """L'heure des signalements : horloge[0], à changer dans le test."""
    heure = [LUNDI_17H]
    monkeypatch.setattr(rues, "_maintenant", lambda: heure[0])
    return heure


def test_rues_proches(
    session: Session,
    livra: Livra,
    fausse_carte: CarteAVolDOiseau,
) -> None:
    ici = ajouter_route(session, 20, 0)
    ajouter_route(session, 21, 2, etat=EtatRoute.DEGRADEE)
    ajouter_route(session, 22, 1, interdite_moto=True)
    ajouter_route(session, 23, 0.5)
    ajouter_route(session, 24, 8, etat=EtatRoute.DEGRADEE)
    fausse_carte.voies[6.13, 1.2] = 20
    recues = livra.appeler("GET", "/rues/proches?lat=6.13&lng=1.2").json()
    # La rue touchée d'abord, puis les rues signalées, de la plus proche à la plus loin.
    assert [r["nom"] for r in recues] == ["Rue 20", "Rue 22", "Rue 21"]
    assert recues[0] == {
        "id": str(ici.id),
        "nom": "Rue 20",
        "quartier": "",
        "geometrie": {
            "type": "LineString",
            "coordinates": [[1.2, 6.13], [1.2, 6.131]],
        },
        "etats": [],
        "interdictions": [],
        "probabilites_embouteillage": [],
        "plages_embouteillage": [],
        "nb_signalements": 0,
    }
    assert recues[1]["interdictions"] == ["moto"]
    assert livra.appeler("GET", "/rues/proches?lat=6.13&lng=1.3").status_code == 404
    assert livra.appeler("GET", "/rues/proches?lat=5.6&lng=-0.2").status_code == 422
    assert livra.appeler("GET", f"/rues/{uuid4()}").status_code == 404


def test_rue_sans_nom_en_plusieurs_troncons(session: Session, livra: Livra) -> None:
    rue = ajouter_route(session, 20, 0)
    rue.nom_voie = None
    rue.trace_geo_json = {
        "type": "MultiLineString",
        "coordinates": [[[1.2, 6.13], [1.21, 6.13]], [[1.21, 6.13], [1.22, 6.13]]],
    }
    session.commit()
    recue = livra.appeler("GET", f"/rues/{rue.id}").json()
    assert recue["nom"] == "Rue sans nom"
    assert recue["geometrie"]["coordinates"] == [[1.2, 6.13], [1.21, 6.13], [1.22, 6.13]]


def test_signaler_puis_reintegrer(
    session: Session,
    ouvrir: Callable[..., Livra],
    horloge: list[datetime],
) -> None:
    rue = ajouter_route(session, 20, 0)
    livreurs = [ouvrir() for _ in range(3)]
    for n, livreur in enumerate(livreurs, start=1):
        # Renvoyé aussitôt, il ne compte qu'une fois.
        for _ in range(2):
            reponse = livreur.signaler(rue, "degradee")
            assert reponse.status_code == 201
            assert reponse.json() == {"confirmations": n, "seuil": 3}
    etat = livreurs[0].appeler("GET", f"/rues/{rue.id}").json()["etats"]
    assert etat == [
        {
            "type": "degradee",
            "statut": "pris_en_compte",
            "confirmations": 3,
            "seuil": 3,
            "engin": None,
        }
    ]

    horloge[0] += timedelta(hours=1)
    recu = livreurs[0].signaler(rue, "praticable").json()
    assert recu == {"confirmations": 1, "seuil": 2}
    etats = livreurs[0].appeler("GET", f"/rues/{rue.id}").json()["etats"]
    assert [(e["type"], e["confirmations"], e["seuil"]) for e in etats] == [
        ("degradee", 3, 3),
        ("praticable", 1, 2),
    ]
    recu = livreurs[1].signaler(rue, "praticable").json()
    assert recu == {"confirmations": 2, "seuil": 2}
    assert livreurs[0].appeler("GET", f"/rues/{rue.id}").json()["etats"] == []
    assert session.scalar(select(func.count()).select_from(Signalement)) == 5


def test_embouteillage_d_une_rue(
    session: Session, ouvrir: Callable[..., Livra], horloge: list[datetime]
) -> None:
    rue = ajouter_route(session, 20, 0)
    premier, deuxieme = ouvrir(), ouvrir("voiture")
    premier.signaler(rue, "embouteillage")
    horloge[0] += timedelta(hours=1)
    for livreur in (premier, deuxieme):
        livreur.signaler(rue, "embouteillage")
    recue = premier.appeler("GET", f"/rues/{rue.id}").json()
    # Le créneau le plus signalé, pas la somme des deux.
    assert [(e["type"], e["confirmations"]) for e in recue["etats"]] == [
        ("embouteillage", 2)
    ]
    assert len(recue["probabilites_embouteillage"]) == 16
    assert recue["probabilites_embouteillage"][11:13] == [0.33, 0.67]
    assert recue["nb_signalements"] == 3

    for debut in (17, 18):
        rue.plages.append(
            PlageEmbouteillage(
                jour=JourSemaine.LUNDI,
                heure_debut=datetime(2026, 1, 1, debut).time(),
                heure_fin=datetime(2026, 1, 1, debut + 1).time(),
            )
        )
    session.commit()
    recue = premier.appeler("GET", f"/rues/{rue.id}").json()
    assert recue["plages_embouteillage"] == [{"debut": 17, "fin": 19}]
    assert recue["probabilites_embouteillage"][11:13] == [1, 1]
    assert recue["etats"][0]["statut"] == "pris_en_compte"

    # Un autre jour de la semaine, cette rue n'a rien.
    horloge[0] += timedelta(days=1)
    recue = premier.appeler("GET", f"/rues/{rue.id}").json()
    assert (recue["etats"], recue["plages_embouteillage"]) == ([], [])


def test_tranche_de_deux_heures(
    session: Session, ouvrir: Callable[..., Livra], horloge: list[datetime]
) -> None:
    """16 h 10 et 17 h 50 concordent quand la tranche dure deux heures."""
    session.get_one(Parametres, 1).tranche_horaire_min = 120
    session.commit()
    rue = ajouter_route(session, 20, 0)
    horloge[0] = LUNDI_17H - timedelta(hours=1)
    livreurs = [ouvrir() for _ in range(3)]
    livreurs[0].signaler(rue, "embouteillage")
    horloge[0] += timedelta(minutes=100)
    for livreur in livreurs[1:]:
        recu = livreur.signaler(rue, "embouteillage").json()
    assert recu == {"confirmations": 3, "seuil": 3}
    (plage,) = rue.plages
    assert (plage.heure_debut.hour, plage.heure_fin.hour) == (16, 18)

    # Revenue à une heure, la réparation porte sur la plage déjà apprise.
    session.get_one(Parametres, 1).tranche_horaire_min = 60
    session.commit()
    horloge[0] += timedelta(days=7)
    for livreur in livreurs[:2]:
        recu = livreur.signaler(rue, "praticable").json()
    assert recu == {"confirmations": 2, "seuil": 2}
    assert rue.plages == []


def test_voie_interdite_a_un_engin(
    session: Session, ouvrir: Callable[..., Livra]
) -> None:
    rue = ajouter_route(session, 20, 0)
    livreurs = [ouvrir("voiture") for _ in range(3)]
    for livreur in livreurs:
        livreur.signaler(rue, "interdite", "moto")
    recue = livreurs[0].appeler("GET", f"/rues/{rue.id}").json()
    assert recue["interdictions"] == ["moto"]
    assert recue["etats"][0]["engin"] == "moto"
    # Un automobiliste ne lève pas l'interdiction faite aux motos.
    recu = livreurs[0].signaler(rue, "praticable").json()
    assert recu == {"confirmations": 1, "seuil": 3}
    assert livreurs[0].signaler(rue, "degradee", "moto").status_code == 422


def test_le_journal_ne_garde_pas_la_position() -> None:
    ligne = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        "",
        0,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1", "GET", "/v1/lieux?lat=6.1319&lng=1.2228", "1.1", 200),
        None,
    )
    assert SansParametres().filter(ligne)
    assert ligne.getMessage() == '127.0.0.1:1 - "GET /v1/lieux HTTP/1.1" 200'


def test_engin_du_profil(livra: Livra, fausse_carte: CarteAVolDOiseau) -> None:
    livra.appeler("PATCH", "/moi", {"engin": "voiture"})
    livra.creer(colis("A", 1))
    assert fausse_carte.engins == {TypeEngin.VOITURE}
