import re
from collections.abc import Callable
from datetime import timedelta
from email.message import EmailMessage

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.administrateur import NouvelAdministrateur, enregistrer_administrateur
from app.modeles import Administrateur, CodeOtp

COMPTE = {"email": "ama@exemple.tg", "motDePasse": "mot-de-passe-admin"}
INVITE = {"nom": "Kodjo", "email": "kodjo@exemple.tg"}
MEMBRES = "/administration/administrateurs"
Acces = dict[str, str]


def connecter(client: TestClient, email: str, mot_de_passe: str) -> Acces:
    corps = {"email": email, "motDePasse": mot_de_passe}
    reponse = client.post("/administration/connexion", json=corps)
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['jeton']}"}


def code_recu(boite_mail: list[EmailMessage]) -> str:
    trouve = re.search(r"\b\d{6}\b", boite_mail[-1].get_content())
    assert trouve
    return trouve.group()


def choisir(client: TestClient, code: str, mot_de_passe: str = "mot-de-kodjo") -> int:
    corps = {"email": INVITE["email"], "code": code, "motDePasse": mot_de_passe}
    return client.post("/administration/mot-de-passe", json=corps).status_code


def vieillir(session: Session, duree: timedelta) -> None:
    session.execute(
        update(CodeOtp).values(
            cree_le=CodeOtp.cree_le - duree, expire_le=CodeOtp.expire_le - duree
        )
    )
    session.commit()


@pytest.fixture
def ama(client: TestClient, session: Session) -> Acces:
    enregistrer_administrateur(session, NouvelAdministrateur(nom="Ama", **COMPTE))
    return connecter(client, *COMPTE.values())


def test_inviter_puis_choisir_son_mot_de_passe(
    client: TestClient, session: Session, ama: Acces, boite_mail: list[EmailMessage]
) -> None:
    reponse = client.post(MEMBRES, headers=ama, json=INVITE)
    assert reponse.status_code == 201
    assert reponse.json()["enAttente"] is True
    assert boite_mail[0]["To"] == INVITE["email"]
    texte = boite_mail[0].get_content()
    assert "Ama" in texte
    assert "http://localhost:5173" in texte
    code = code_recu(boite_mail)
    # Le code n'apparaît que dans l'email.
    assert code not in reponse.text

    corps = {"email": INVITE["email"], "motDePasse": code}
    refus = client.post("/administration/connexion", json=corps)
    assert refus.status_code == 401
    assert choisir(client, code) == 204
    assert choisir(client, code) == 400
    kodjo = connecter(client, INVITE["email"], "mot-de-kodjo")

    membres = client.get(MEMBRES, headers=kodjo).json()
    assert [(m["nom"], m["enAttente"]) for m in membres] == [
        ("Ama", False),
        ("Kodjo", False),
    ]


def test_invitation_valable_24_heures(
    client: TestClient, session: Session, ama: Acces, boite_mail: list[EmailMessage]
) -> None:
    client.post(MEMBRES, headers=ama, json=INVITE)
    code = code_recu(boite_mail)
    vieillir(session, timedelta(hours=23))
    # Le ménage des vieux codes, fait à chaque demande, épargne l'invitation.
    demande = "/administration/mot-de-passe/code"
    client.post(demande, json={"email": COMPTE["email"]})
    vieillir(session, timedelta(minutes=59))
    assert choisir(client, code) == 204

    autre = INVITE | {"email": "afi@exemple.tg"}
    client.post(MEMBRES, headers=ama, json=autre)
    vieillir(session, timedelta(hours=24))
    corps = {"email": autre["email"], "code": code_recu(boite_mail), "motDePasse": "x" * 8}
    reponse = client.post("/administration/mot-de-passe", json=corps)
    assert (reponse.status_code, reponse.json()["code"]) == (400, "code_invalide")


def test_mot_de_passe_oublie(
    client: TestClient,
    session: Session,
    ama: Acces,
    boite_mail: list[EmailMessage],
    inscrire: Callable[..., Acces],
) -> None:
    demande = "/administration/mot-de-passe/code"
    # L'adresse d'un livreur n'est pas celle d'un administrateur, et inversement.
    inscrire()
    for email in ("inconnu@exemple.tg", "livreur1@exemple.tg"):
        assert client.post(demande, json={"email": email}).status_code == 204
    client.post("/mot-de-passe/code", json={"email": COMPTE["email"]})
    assert boite_mail == []

    client.post(demande, json={"email": COMPTE["email"]})
    # Un code par minute au plus.
    client.post(demande, json={"email": COMPTE["email"]})
    assert len(boite_mail) == 1
    corps = {
        "email": COMPTE["email"],
        "code": code_recu(boite_mail),
        "motDePasse": "un-nouveau-mot",
    }
    assert client.post("/mot-de-passe", json=corps).status_code == 400
    assert client.post("/administration/mot-de-passe", json=corps).status_code == 204
    # Les sessions ouvertes sont fermées.
    assert client.get("/administration/moi", headers=ama).status_code == 401
    connecter(client, COMPTE["email"], "un-nouveau-mot")


def test_ajout_refuse(
    client: TestClient, ama: Acces, boite_mail: list[EmailMessage]
) -> None:
    deja = client.post(
        MEMBRES, headers=ama, json={"nom": "Ama", "email": "AMA@exemple.tg"}
    )
    assert (deja.status_code, deja.json()["code"]) == (409, "email_deja_pris")
    for corps in ({"nom": " ", "email": "a@exemple.tg"}, {"nom": "A", "email": "a"}):
        assert client.post(MEMBRES, headers=ama, json=corps).status_code == 422
    assert boite_mail == []


def test_retirer_un_administrateur(
    client: TestClient, session: Session, ama: Acces, boite_mail: list[EmailMessage]
) -> None:
    kodjo_id = client.post(MEMBRES, headers=ama, json=INVITE).json()["id"]
    choisir(client, code_recu(boite_mail))
    kodjo = connecter(client, INVITE["email"], "mot-de-kodjo")
    soi = client.delete(f"{MEMBRES}/{kodjo_id}", headers=kodjo)
    assert (soi.status_code, soi.json()["code"]) == (409, "retrait_de_soi")

    assert client.delete(f"{MEMBRES}/{kodjo_id}", headers=ama).status_code == 204
    # Déconnecté aussitôt, et sans moyen de revenir.
    assert client.get("/administration/moi", headers=kodjo).status_code == 401
    client.post("/administration/mot-de-passe/code", json={"email": INVITE["email"]})
    assert len(boite_mail) == 1
    assert client.delete(f"{MEMBRES}/{kodjo_id}", headers=ama).status_code == 404
    assert session.scalars(select(Administrateur)).one().nom == "Ama"


def test_acces_depuis_un_navigateur(client: TestClient) -> None:
    def demander(origine: str) -> str | None:
        reponse = client.options(
            "/administration/parametres",
            headers={
                "Origin": origine,
                "Access-Control-Request-Method": "PUT",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
        return reponse.headers.get("access-control-allow-origin")

    assert demander("http://localhost:5173") == "http://localhost:5173"
    assert demander("http://localhost:5174") == "http://localhost:5174"
    assert demander("https://ailleurs.example") is None
