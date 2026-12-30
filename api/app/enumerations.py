"""Types et statuts de l'annexe A du dossier de conception."""

from enum import StrEnum


class TypeEngin(StrEnum):
    MOTO = "MOTO"
    VOITURE = "VOITURE"


class StatutCompte(StrEnum):
    ACTIF = "ACTIF"
    SUSPENDU = "SUSPENDU"


class StatutTournee(StrEnum):
    EN_PREPARATION = "EN_PREPARATION"
    EN_COURS = "EN_COURS"
    ARCHIVEE = "ARCHIVEE"


class PrioriteColis(StrEnum):
    URGENT = "URGENT"
    NON_URGENT = "NON_URGENT"


# Les deux échelles d'un même colis : la base refuse qu'elles se contredisent.
URGENCES = {PrioriteColis.URGENT: 5, PrioriteColis.NON_URGENT: 1}
URGENT_A_PARTIR_DE = 4


def priorite_de(urgence: int) -> PrioriteColis:
    return (
        PrioriteColis.URGENT
        if urgence >= URGENT_A_PARTIR_DE
        else PrioriteColis.NON_URGENT
    )


class StatutLivraison(StrEnum):
    A_LIVRER = "A_LIVRER"
    LIVRE = "LIVRE"
    CLIENT_ABSENT = "CLIENT_ABSENT"


class TypeDecision(StrEnum):
    """Prise par un administrateur sur le compte d'un livreur."""

    SUSPENSION = "SUSPENSION"
    REACTIVATION = "REACTIVATION"


class AccesPoint(StrEnum):
    """Constaté par le dernier calcul de la tournée."""

    NORMAL = "NORMAL"
    ROUTE_DEGRADEE = "ROUTE_DEGRADEE"
    INACCESSIBLE = "INACCESSIBLE"


class EtatRoute(StrEnum):
    PRATICABLE = "PRATICABLE"
    DEGRADEE = "DEGRADEE"


class TypeSignalement(StrEnum):
    ROUTE_DEGRADEE = "ROUTE_DEGRADEE"
    EMBOUTEILLAGE = "EMBOUTEILLAGE"
    VOIE_INTERDITE = "VOIE_INTERDITE"
    ROUTE_PRATICABLE = "ROUTE_PRATICABLE"


class StatutSignalement(StrEnum):
    EN_ATTENTE = "EN_ATTENTE"
    VALIDE = "VALIDE"
    LEVE = "LEVE"
    CONTREDIT = "CONTREDIT"


class JourSemaine(StrEnum):
    """Dans l'ordre de datetime.weekday() : lundi = 0."""

    LUNDI = "LUNDI"
    MARDI = "MARDI"
    MERCREDI = "MERCREDI"
    JEUDI = "JEUDI"
    VENDREDI = "VENDREDI"
    SAMEDI = "SAMEDI"
    DIMANCHE = "DIMANCHE"


JOURS = list(JourSemaine)
