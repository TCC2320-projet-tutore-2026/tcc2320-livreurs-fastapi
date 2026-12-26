import os
from collections.abc import Iterator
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


_preparer_base_de_test()

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.base import obtenir_moteur, obtenir_session  # noqa: E402
from main import app  # noqa: E402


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


@pytest.fixture
def client(session: Session) -> Iterator[TestClient]:
    app.dependency_overrides[obtenir_session] = lambda: session
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()
