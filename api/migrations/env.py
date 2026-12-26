from logging.config import fileConfig

from alembic import context

from app import modeles  # noqa: F401 : déclare les tables à Alembic
from app.base import Base, creer_moteur
from app.configuration import obtenir_configuration

if context.config.config_file_name is not None:
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)

url = obtenir_configuration().database_url


def migrer_sans_connexion() -> None:
    """Écrit le SQL au lieu de l'exécuter (alembic upgrade head --sql)."""
    context.configure(
        url=url,
        target_metadata=Base.metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def migrer() -> None:
    moteur = creer_moteur(url)
    with moteur.connect() as connexion:
        context.configure(connection=connexion, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
    moteur.dispose()


if context.is_offline_mode():
    migrer_sans_connexion()
else:
    migrer()
