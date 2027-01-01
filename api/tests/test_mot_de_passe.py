import logging
import re
import smtplib
from collections.abc import Callable
from datetime import timedelta
from email.message import EmailMessage
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.codes import CODES_PAR_HEURE, DUREE_CODE, ESSAIS_PAR_CODE
from app.configuration import obtenir_configuration
from app.modeles import CodeOtp, SessionLivreur

EMAIL = "kossi@exemple.tg"
ANCIEN = "mot-de-passe-1"
NOUVEAU = "mot-de-passe-2"

Changer = Callable[..., Response]


@pytest.fixture(autouse=True)
def jeton(client: TestClient) -> str:
    compte = {
        "nom": "Kossi Mensah",
        "email": EMAIL,
        "motDePasse": ANCIEN,
        "engin": "MOTO",
        "consentementGps": True,
    }
    return client.post("/inscription", json=compte).json()["jeton"]


@pytest.fixture
def demander(client: TestClient, boite_mail: list[EmailMessage]) -> Callable[[], str]:
    def _demander() -> str:
        assert client.post("/mot-de-passe/code", json={"email": EMAIL}).status_code == 204
        trouve = re.search(r"\b\d{6}\b", boite_mail[-1].get_content())
        assert trouve
        return trouve.group()

    return _demander


@pytest.fixture
def changer(client: TestClient) -> Changer:
    def _changer(code: str, **autres: Any) -> Response:
        corps = {"email": EMAIL, "code": code, "motDePasse": NOUVEAU} | autres
        return client.post("/mot-de-passe", json=corps)

    return _changer


def connexion(client: TestClient, mot_de_passe: str) -> int:
    corps = {"email": EMAIL, "motDePasse": mot_de_passe}
    return client.post("/connexion", json=corps).status_code


def vieillir_les_codes(session: Session, duree: timedelta) -> None:
    session.execute(
        update(CodeOtp).values(
            cree_le=CodeOtp.cree_le - duree, expire_le=CodeOtp.expire_le - duree
        )
    )
    session.commit()


def autre_que(code: str) -> str:
    return f"{(int(code) + 1) % 1_000_000:06}"


def assert_refuse(reponse: Response) -> None:
    assert reponse.status_code == 400
    assert reponse.json()["code"] == "code_invalide"


def test_changement(
    client: TestClient,
    session: Session,
    boite_mail: list[EmailMessage],
    jeton: str,
    demander: Callable[[], str],
    changer: Changer,
) -> None:
    code = demander()
    assert boite_mail[0]["To"] == EMAIL
    assert "Kossi" not in boite_mail[0].get_content()
    enregistre = session.scalars(select(CodeOtp)).one()
    assert enregistre.code_hache.startswith("$argon2id$")

    assert changer(code, email="KOSSI@exemple.tg").status_code == 204
    # Tous les téléphones sont déconnectés.
    assert session.scalars(select(SessionLivreur)).all() == []
    acces = {"Authorization": f"Bearer {jeton}"}
    assert client.get("/moi", headers=acces).status_code == 401
    assert connexion(client, ANCIEN) == 401
    assert connexion(client, NOUVEAU) == 200


def test_email_inconnu(client: TestClient, boite_mail: list[EmailMessage]) -> None:
    connu = client.post("/mot-de-passe/code", json={"email": EMAIL})
    inconnu = client.post("/mot-de-passe/code", json={"email": "x@exemple.tg"})
    assert connu.status_code == inconnu.status_code == 204
    assert connu.content == inconnu.content
    assert [message["To"] for message in boite_mail] == [EMAIL]


def test_code_faux(
    client: TestClient, demander: Callable[[], str], changer: Changer
) -> None:
    code = demander()
    faux = changer(autre_que(code))
    inconnu = changer(code, email="x@exemple.tg")
    assert_refuse(faux)
    assert faux.json() == inconnu.json()
    assert connexion(client, ANCIEN) == 200
    # Une erreur de frappe n'empêche pas de recommencer.
    assert changer(code).status_code == 204


def test_sans_demande(changer: Changer) -> None:
    assert_refuse(changer("123456"))


def test_code_expire(
    session: Session, demander: Callable[[], str], changer: Changer
) -> None:
    code = demander()
    vieillir_les_codes(session, DUREE_CODE)
    assert_refuse(changer(code))


def test_code_deja_utilise(demander: Callable[[], str], changer: Changer) -> None:
    code = demander()
    assert changer(code).status_code == 204
    assert_refuse(changer(code, motDePasse="mot-de-passe-3"))


def test_code_trop_essaye(demander: Callable[[], str], changer: Changer) -> None:
    code = demander()
    for _ in range(ESSAIS_PAR_CODE):
        assert_refuse(changer(autre_que(code)))
    assert_refuse(changer(code))


def test_seul_le_dernier_code_compte(
    session: Session, demander: Callable[[], str], changer: Changer
) -> None:
    premier = demander()
    vieillir_les_codes(session, timedelta(minutes=2))
    second = demander()
    if premier != second:
        assert_refuse(changer(premier))
    assert changer(second).status_code == 204


def test_demandes_limitees(
    session: Session,
    boite_mail: list[EmailMessage],
    demander: Callable[[], str],
    changer: Changer,
) -> None:
    demander()
    demander()
    assert len(boite_mail) == 1, "un seul code par minute"

    for _ in range(CODES_PAR_HEURE + 2):
        vieillir_les_codes(session, timedelta(minutes=2))
        code = demander()
    assert len(boite_mail) == CODES_PAR_HEURE
    # Une demande ignorée laisse le dernier code reçu utilisable.
    assert changer(code).status_code == 204

    vieillir_les_codes(session, timedelta(hours=1))
    demander()
    assert len(boite_mail) == CODES_PAR_HEURE + 1


def test_debloque_apres_trop_d_essais(
    client: TestClient, demander: Callable[[], str], changer: Changer
) -> None:
    for _ in range(5):
        connexion(client, "faux")
    assert connexion(client, ANCIEN) == 429
    assert changer(demander()).status_code == 204
    assert connexion(client, NOUVEAU) == 200


@pytest.mark.parametrize(
    "champ, valeur",
    [
        ("email", "pas-un-email"),
        ("code", "12345"),
        ("code", "1234567"),
        ("code", "12345a"),
        ("code", "123456\n"),
        ("motDePasse", "court"),
    ],
)
def test_donnees_invalides(
    demander: Callable[[], str], changer: Changer, champ: str, valeur: str
) -> None:
    code = demander()
    reponse = changer(**({"code": code} | {champ: valeur}))
    assert reponse.status_code == 422
    assert list(reponse.json()["champs"]) == [champ]
    # Le code n'est pas consommé.
    assert changer(code).status_code == 204


def test_gmail_en_panne(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def refuser(*_: object, **__: object) -> None:
        raise smtplib.SMTPRecipientsRefused({EMAIL: (550, b"refus")})

    monkeypatch.setattr(smtplib, "SMTP_SSL", refuser)
    with caplog.at_level(logging.ERROR):
        reponse = client.post("/mot-de-passe/code", json={"email": EMAIL})
    assert reponse.status_code == 204
    assert "Email non envoyé : SMTPRecipientsRefused" in caplog.text
    assert EMAIL not in caplog.text


def test_aucun_compte_gmail(
    client: TestClient,
    boite_mail: list[EmailMessage],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """L'hébergement gratuit bloque Gmail : rien ne part, et la réponse reste la même."""
    monkeypatch.setattr(obtenir_configuration(), "gmail_adresse", "")
    reponse = client.post("/mot-de-passe/code", json={"email": EMAIL})
    assert reponse.status_code == 204
    assert boite_mail == []
    assert "aucun compte Gmail" in caplog.text
    assert EMAIL not in caplog.text
