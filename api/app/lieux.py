"""Recherche d'un lieu repère de Lomé, sans tenir compte des accents ni des petites fautes."""

import unicodedata

from sqlalchemy import func, literal, or_, select
from sqlalchemy.orm import Session

from app.modeles import LieuRepere

RESULTATS_MAX = 10
# En dessous, les noms proposés n'ont plus rien à voir avec le texte cherché.
RESSEMBLANCE_MIN = 0.4

# Lettres que la décomposition Unicode laisse telles quelles, dont celles de l'éwé.
_LETTRES = str.maketrans({"œ": "oe", "æ": "ae", "ɔ": "o", "ɛ": "e", "ɖ": "d", "ŋ": "n"})


def normaliser(texte: str) -> str:
    """« Bè-Kpota » devient « be kpota ». À utiliser aussi pour remplir nom_recherche."""
    decompose = unicodedata.normalize("NFKD", texte.lower().translate(_LETTRES))
    sans_accents = (c for c in decompose if not unicodedata.combining(c))
    return " ".join("".join(c if c.isalnum() else " " for c in sans_accents).split())


def chercher_lieux(session: Session, texte: str) -> list[LieuRepere]:
    cherche = normaliser(texte)
    if not cherche:
        return []
    nom = LieuRepere.nom_recherche
    ressemblance = func.greatest(
        # À quelques mots du nom : « deckon » pour « arret dekon ».
        func.strict_word_similarity(cherche, nom),
        # Au nom entier, dans n'importe quel ordre : « hopital tokoin ».
        func.similarity(cherche, nom),
        # Sans les espaces : « eco bank » pour « ecobank ».
        func.similarity(cherche.replace(" ", ""), func.replace(nom, " ", "")),
    )
    # Un mot du nom commence par le texte : le livreur n'a pas fini de taper.
    debut_de_mot = (literal(" ") + nom).contains(" " + cherche)
    return list(
        session.scalars(
            select(LieuRepere)
            .where(or_(debut_de_mot, ressemblance >= RESSEMBLANCE_MIN))
            .order_by(
                (nom == cherche).desc(),
                nom.startswith(cherche).desc(),
                debut_de_mot.desc(),
                ressemblance.desc(),
                func.similarity(cherche, nom).desc(),
                nom,
                LieuRepere.id,
            )
            .limit(RESULTATS_MAX)
        )
    )
