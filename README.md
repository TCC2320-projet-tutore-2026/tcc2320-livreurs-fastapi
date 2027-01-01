# Application d'optimisation des livraisons

Livra est une application Android gratuite pour les livreurs de Lomé. Le livreur saisit ses colis, et l'application lui donne l'ordre de passage et le chemin à suivre, colis urgents d'abord. Les livreurs signalent aussi les problèmes de route, et ces signalements corrigent les calculs de tous.

Ce dépôt contient le serveur et une page d'administration. L'application Livra est dans le dépôt [tcc2320_front_end_flutter](https://github.com/TCC2320-projet-tutore-2026/tcc2320_front_end_flutter).

Projet de groupe, version 1.0.0. Tout tourne pour l'instant sur un PC ; la [mise en ligne sur Render](docs/documentation_technique.md#13-mise-en-ligne-sur-render) est prête, et l'application n'est pas encore publiée.

<table>
<tr>
<td width="25%"><img src="docs/captures/recherche.png" alt="Recherche d'un lieu"></td>
<td width="25%"><img src="docs/captures/ordre.png" alt="Colis dans l'ordre de passage"></td>
<td width="25%"><img src="docs/captures/navigation.png" alt="Carte avec le chemin à suivre"></td>
<td width="25%"><img src="docs/captures/signaler.png" alt="Choix du problème à signaler"></td>
</tr>
<tr>
<td align="center">Chercher un lieu</td>
<td align="center">Voir l'ordre de passage</td>
<td align="center">Suivre le chemin</td>
<td align="center">Signaler une route</td>
</tr>
</table>

## Sommaire

- [Fonctionnalités](#fonctionnalités)
- [Comment ça marche](#comment-ça-marche)
- [Technologies](#technologies)
- [Installer et essayer](#installer-et-essayer)
- [Lancer les tests](#lancer-les-tests)
- [Organisation du dépôt](#organisation-du-dépôt)
- [Limites](#limites)
- [Documentation](#documentation)
- [Le groupe](#le-groupe)
- [Données et licences](#données-et-licences)

## Fonctionnalités

**Pour le livreur, dans l'application**

- Créer un compte avec son téléphone, choisir son engin (moto ou voiture), retrouver son mot de passe par email.
- Ajouter ses colis en cherchant un lieu connu, même mal écrit, ou en plaçant une épingle sur la carte. Chacun a une urgence de 1 à 5.
- Obtenir l'ordre de passage et le chemin, recalculés s'il s'écarte de la route ou change ses colis.
- Marquer chaque colis « livré » ou « client absent ».
- Signaler une route dégradée, un embouteillage, une voie interdite ou une route redevenue praticable.
- Continuer sans Internet une tournée déjà calculée : les livraisons marquées partent au retour du réseau.
- Revoir ses tournées passées.

**Pour l'administrateur, dans la page web ou dans Livra**

- Consulter les statistiques.
- Voir les comptes dont les signalements ont été contredits, les suspendre ou les réactiver.
- Régler les paramètres du calcul et des signalements.
- Inviter ou retirer d'autres administrateurs, dans la page web seulement.

## Comment ça marche

```mermaid
flowchart LR
    M["Livra<br>application du livreur"] <--> A["API<br>moteur de calcul"]
    W["Page d'administration"] <--> A
    A <--> B[("Base de données")]
    A --> V["Valhalla<br>temps et chemins"]
    A --> G["Gmail<br>codes par email"]
    M --> O["OpenFreeMap<br>fond de carte"]
```

### Le calcul d'une tournée

1. Notre moteur lit dans la base les routes à éviter : celles qui sont dégradées, et celles qui sont interdites à l'engin du livreur.
2. Valhalla, un calculateur d'itinéraires libre, donne les temps entre tous les points sans passer par ces routes.
3. Notre moteur corrige ces temps quand un embouteillage est probable à cette heure-là.
4. Il choisit l'ordre : les colis les plus urgents d'abord. À urgence égale, il va toujours au point atteint le plus vite.
5. Valhalla trace le chemin dans cet ordre, et l'application l'affiche.

Exemple : A est à 6 minutes et B à 8 minutes, mais un embouteillage est connu sur la route de A. La traverser prend 6 × 1,5 = 9 minutes, et la contourner 10. Le livreur va donc d'abord en B.

### Les signalements

Un seul livreur ne suffit pas à changer la carte. La validation est automatique :

| Ce qui se passe | Livreurs différents | Effet |
|---|---|---|
| Une route est signalée dégradée | 3 | Évitée pour tous |
| Une voie est signalée interdite à un engin | 3 | Évitée pour cet engin |
| Un embouteillage est signalé, même jour de la semaine et même heure | 3 | Temps multiplié par 1,5 à ce moment-là |
| La route est déclarée praticable | 2 | Le problème est levé |

Ces nombres se règlent dans la page d'administration. Un signalement n'expire jamais tout seul.

### Les données personnelles

Sans l'accord du livreur, sa position n'est pas utilisée. Elle n'est envoyée au serveur que quand il en a besoin pour répondre, par exemple pour un calcul ou un signalement, jamais en continu. Les lieux et les trajets sont effacés douze mois après la fin d'une tournée, ou à la fermeture du compte. Voir [données personnelles](docs/donnees_personnelles.md).

## Technologies

| Partie | Dossier | Outils |
|---|---|---|
| API | `api/` | Python 3.12 ou plus récent, FastAPI, SQLAlchemy, Alembic |
| Base de données | | PostgreSQL 18 |
| Application du livreur (Livra) | dans son dépôt | Flutter 3.50 |
| Page d'administration | `web/` | React 19, TypeScript 6, Vite 8 |
| Temps et chemins | `valhalla/` | Valhalla, dans Docker |
| Carte, rues et lieux | | OpenStreetMap |

## Installer et essayer

Ces commandes lancent le projet avec des données inventées : huit livreurs, leurs tournées et leurs signalements, sur les vraies rues de Lomé. Elles sont pour PowerShell, sous Windows. Compter une petite heure, surtout en téléchargements.

Il faut Git, Python 3.12 ou plus récent, PostgreSQL 18, Docker Desktop, Node.js 24 avec pnpm (`npm install -g pnpm`), Flutter 3.50 et Chrome.

**1. Récupérer le projet**

```powershell
git clone https://github.com/TCC2320-projet-tutore-2026/tcc2320-livreurs.git
cd tcc2320-livreurs
```

**2. Télécharger la carte et lancer Valhalla**, Docker Desktop ouvert

```powershell
mkdir valhalla\donnees
curl.exe -L -o valhalla\donnees\togo-latest.osm.pbf https://download.geofabrik.de/africa/togo-latest.osm.pbf
docker compose up -d
```

Attendre que http://localhost:8002/status réponde, environ une minute la première fois.

**3. Lancer l'API**

```powershell
cd api
copy .env.example .env
notepad .env
```

Dans `.env`, remplacer `MOT_DE_PASSE` par celui de PostgreSQL, aux deux endroits. Le compte Gmail ne sert qu'aux codes envoyés par email : on peut laisser l'exemple.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m app.demonstration
```

La dernière commande crée la base `tcc2320_demo`, affiche les comptes à utiliser et démarre l'API. Laisser cette fenêtre ouverte. Avant une présentation, ajouter `--neuve` pour repartir de données fraîches.

**4. Lancer Livra**, dans une autre fenêtre, depuis le dossier où ranger son dépôt

```powershell
git clone https://github.com/TCC2320-projet-tutore-2026/tcc2320_front_end_flutter.git
cd tcc2320_front_end_flutter
flutter pub get
```

```powershell
# Application du livreur, dans Chrome
flutter run -d chrome --web-port 5174 --dart-define=API_URL=http://localhost:8000
# Application du livreur, dans l'émulateur Android
flutter run --dart-define=API_URL=http://10.0.2.2:8000
# Administration
flutter run -d chrome -t lib/main_admin.dart --web-port 5173 --dart-define=API_URL=http://localhost:8000
```

Garder ces ports, l'API refuse les autres. Le livreur se connecte avec un téléphone : l'étape 3 affiche le numéro et le mot de passe à utiliser. Si la base de démonstration date d'avant, la recréer avec `--neuve`.

**5. Lancer la page d'administration**, dans une autre fenêtre, depuis la racine de ce dépôt

```powershell
cd web
pnpm install
pnpm dev
```

Elle s'ouvre sur http://localhost:5173, comme l'administration de Livra : fermer l'une avant d'ouvrir l'autre.

Pour travailler avec ses propres données, ou si quelque chose bloque, suivre la [documentation technique](docs/documentation_technique.md#2-installation).

## Lancer les tests

Ceux de l'API demandent une base vide, à créer une seule fois :

```powershell
& "C:\Program Files\PostgreSQL\18\bin\createdb.exe" -U postgres tcc2320_test
```

| Dossier | Commandes | Tests |
|---|---|---|
| `api/` | `pytest` (environnement activé) | 438 |
| `web/` | `pnpm lint`, `pnpm test`, `pnpm build` | 18 |
| Livra | `dart analyze`, `flutter test` | 98 |

Le [rapport de tests](docs/verification.md) donne la preuve de chaque exigence du cahier des charges.

## Organisation du dépôt

```
api/        API : comptes, signalements, calcul des tournées
web/        Page d'administration
valhalla/   Réglages du calcul de chemin
docs/       Rapports, guide et documentation
```

Le développement se fait sur la branche `develop`. La branche `main` contient les versions terminées.

## Limites

- Lomé seulement, Android seulement, 40 colis à livrer au plus par tournée.
- L'ordre proposé est bon, mais pas toujours le plus court possible : la règle choisie est simple et rapide à calculer.
- Les temps sont des estimations. L'application ne connaît pas le trafic en direct, seulement les embouteillages signalés.
- Sans Internet, on ne peut ni recalculer ni signaler.
- Livra a été essayée dans Chrome, pas encore sur Android ni dans la rue.

## Documentation

| Document | Contenu |
|---|---|
| [Guide du livreur](docs/guide_livreur.md) | Se servir de l'application, avec des captures |
| [Documentation technique](docs/documentation_technique.md) | Installation détaillée, base de données, API, problèmes courants |
| [Rapport de tests](docs/verification.md) | Ce qui a été vérifié, et comment |
| [Données personnelles](docs/donnees_personnelles.md) | Ce qui est gardé, et ce que demande la loi togolaise |
| [Analyse systémique](docs/analyse_systemique_application_optimisation_livraisons.pdf) | Objectifs, contraintes et limites du système |
| [Cahier des charges](docs/cahier_des_charges.pdf) | Exigences et règles de gestion |
| [Dossier de conception](docs/dossier_de_conception.pdf) | Architecture, modèle et scénarios |

## Le groupe

- AMEDODZI Kokou Mawufe
- EKLU Charly
- BALI Mandjamana
- BANITO Mendéwa Olivia
- MANI Emmanuel
- OURO-BANG'NA Taoufik

## Données et licences

- Carte, rues et lieux : © les contributeurs d'[OpenStreetMap](https://www.openstreetmap.org/copyright), sous licence ODbL. Fond de carte de Livra : [OpenFreeMap](https://openfreemap.org/), © [OpenMapTiles](https://openmaptiles.org/).
- Police Urbanist, dans la page d'administration : [licence OFL](https://openfontlicense.org).
