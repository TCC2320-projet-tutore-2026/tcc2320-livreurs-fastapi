from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

FICHIER_ENV = Path(__file__).resolve().parent.parent / ".env"


class Configuration(BaseSettings):
    """Réglages lus dans api/.env ; une variable d'environnement l'emporte sur le fichier."""

    model_config = SettingsConfigDict(
        env_file=FICHIER_ENV,
        env_file_encoding="utf-8",
        extra="ignore",
        # Sans cela, une erreur de configuration afficherait le mot de passe de la base.
        hide_input_in_errors=True,
    )

    database_url: str = Field(repr=False)
    # Vides : aucun email ne part, par exemple chez un hébergeur qui bloque Gmail.
    gmail_adresse: str = ""
    gmail_mot_de_passe: SecretStr = SecretStr("")
    valhalla_url: str = "http://127.0.0.1:8002"
    # Attente la plus longue d'une réponse de la carte, en secondes.
    valhalla_delai_s: float = Field(default=15, gt=0)
    # Les deux seules adresses qu'un navigateur peut utiliser avec l'API : la page
    # d'administration, et l'application du livreur quand on l'essaie dans Chrome.
    web_url: str = "http://localhost:5173"
    mobile_web_url: str = "http://localhost:5174"
    # Sous ce numéro, l'application Flutter demande une mise à jour. 0 : jamais.
    version_min_android: int = 0

    @field_validator("database_url")
    @classmethod
    def _choisir_psycopg(cls, url: str) -> str:
        """Render donne « postgresql:// » ; SQLAlchemy y chercherait un autre pilote."""
        for debut in ("postgres://", "postgresql://"):
            if url.startswith(debut):
                return "postgresql+psycopg://" + url.removeprefix(debut)
        return url


@lru_cache
def obtenir_configuration() -> Configuration:
    return Configuration()
