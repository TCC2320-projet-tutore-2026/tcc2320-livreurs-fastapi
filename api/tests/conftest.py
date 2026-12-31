# Python 3.12 : une classe peut se citer dans ses propres types.
from __future__ import annotations

import os
import smtplib
from collections.abc import Callable, Iterator
from email.message import EmailMessage
from itertools import count
from pathlib import Path

import pytest
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

DOSSIER_API = Path(__file__).resolve().parent.parent


def _preparer_base_de_test() -> None:
    """Remplace la base de développement par celle de test, avant tout import de l'API."""
    url = os.environ.get("TEST_DATABASE_URL") or dotenv_values(
        DOSSIER_API / ".env", encoding="utf-8"
    ).get("TEST_DATABASE_URL")
    if not url:
        pytest.exit("TEST_DATABASE_URL manque dans api/.env", returncode=1)
    if not (make_url(url).database or "").endswith("_test"):
        pytest.exit("Le nom de la base de test doit finir par _test", returncode=1)
    os.environ["DATABASE_URL"] = url
    # Le vrai compte Gmail ne doit jamais servir pendant les tests.
    os.environ["GMAIL_ADRESSE"] = "projet@exemple.tg"
    os.environ["GMAIL_MOT_DE_PASSE"] = "mot-de-passe-gmail"
    # Seuls les tests de test_carte_reelle.py parlent au vrai Valhalla.
    os.environ["VALHALLA_URL"] = "http://127.0.0.1:9"
    os.environ["WEB_URL"] = "http://localhost:5173"


_preparer_base_de_test()

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from argon2 import PasswordHasher  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app import securite  # noqa: E402
from app.base import obtenir_moteur, obtenir_session  # noqa: E402
from main import app  # noqa: E402
from outils import fausse_carte, ouvrir  # noqa: E402, F401

# Le même algorithme, sans sa lenteur voulue : chaque test crée au moins un compte.
securite._hacheur = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)


@pytest.fixture(scope="session")
def alembic_config() -> Config:
    return Config(DOSSIER_API / "alembic.ini")


@pytest.fixture(scope="session")
def base_migree(alembic_config: Config) -> None:
    """Repart d'une base vide, quel que soit l'état laissé par un lancement précédent."""
    with obtenir_moteur().begin() as connexion:
        connexion.execute(text("DROP SCHEMA public CASCADE"))
        connexion.execute(text("CREATE SCHEMA public"))
    command.upgrade(alembic_config, "head")


@pytest.fixture
def session(base_migree: None) -> Iterator[Session]:
    """Session annulée à la fin du test, même si le code testé fait un commit."""
    with obtenir_moteur().connect() as connexion:
        transaction = connexion.begin()
        with Session(connexion, join_transaction_mode="create_savepoint") as session:
            yield session
        transaction.rollback()


@pytest.fixture(autouse=True)
def boite_mail(monkeypatch: pytest.MonkeyPatch) -> list[EmailMessage]:
    """Remplace Gmail dans tous les tests ; contient les emails « envoyés »."""
    recus: list[EmailMessage] = []

    class FauxGmail:
        def __init__(self, *_: object, **__: object) -> None: ...

        def __enter__(self) -> FauxGmail:
            return self

        def __exit__(self, *_: object) -> None: ...

        def login(self, *_: object) -> None: ...

        def send_message(self, message: EmailMessage) -> None:
            recus.append(message)

    monkeypatch.setattr(smtplib, "SMTP_SSL", FauxGmail)
    return recus


@pytest.fixture
def client(session: Session) -> Iterator[TestClient]:
    app.dependency_overrides[obtenir_session] = lambda: session
    # Avec « with », toutes les requêtes d'un test partagent la même boucle : bien plus rapide.
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def inscrire(client: TestClient) -> Callable[..., dict[str, str]]:
    """Crée un livreur et renvoie les en-têtes qui le connectent."""
    numeros = count(1)

    def _inscrire(engin: str = "MOTO") -> dict[str, str]:
        numero = next(numeros)
        reponse = client.post(
            "/inscription",
            json={
                "nom": f"Livreur {numero}",
                "email": f"livreur{numero}@exemple.tg",
                "motDePasse": "mot-de-passe",
                "engin": engin,
                "consentementGps": True,
            },
        )
        return {"Authorization": f"Bearer {reponse.json()['jeton']}"}

    return _inscrire
