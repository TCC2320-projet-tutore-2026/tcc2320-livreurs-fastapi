from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
)
from pydantic.alias_generators import to_camel


class Schema(BaseModel):
    """Base des données échangées avec les applications : camelCase dans le JSON."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
        extra="forbid",
        # La donnée refusée ne doit pas finir dans le journal.
        hide_input_in_errors=True,
    )


def _sans_caractere_de_controle(texte: str) -> str:
    if not texte.isprintable():
        raise ValueError("Ce champ contient des caractères interdits.")
    return texte


# Texte d'une ligne saisi par un utilisateur, à compléter par une longueur maximale.
Texte = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1),
    AfterValidator(_sans_caractere_de_controle),
]

# Peut rester vide.
TexteFacultatif = Annotated[
    str,
    StringConstraints(strip_whitespace=True),
    AfterValidator(_sans_caractere_de_controle),
]

Nom = Annotated[Texte, Field(max_length=100)]
Email = Annotated[EmailStr, AfterValidator(str.lower)]
NouveauMotDePasse = Annotated[str, Field(min_length=8, max_length=128)]

Latitude = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
