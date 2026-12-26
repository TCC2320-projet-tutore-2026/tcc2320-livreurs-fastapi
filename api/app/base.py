from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Engine, MetaData, create_engine
from sqlalchemy.orm import DeclarativeBase, Session

from app.configuration import obtenir_configuration


class Base(DeclarativeBase):
    # Des noms de contraintes prévisibles, pour pouvoir les modifier dans une migration.
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


def creer_moteur(url: str) -> Engine:
    return create_engine(
        url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5},
        # Sans cela, une erreur écrirait emails et positions dans le journal.
        hide_parameters=True,
    )


@lru_cache
def obtenir_moteur() -> Engine:
    return creer_moteur(obtenir_configuration().database_url)


def obtenir_session() -> Iterator[Session]:
    with Session(obtenir_moteur()) as session:
        yield session


SessionBase = Annotated[Session, Depends(obtenir_session)]
