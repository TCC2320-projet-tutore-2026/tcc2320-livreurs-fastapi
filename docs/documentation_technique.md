# Documentation technique

1. [Vue d'ensemble](#1-vue-densemble)
2. [Installation](#2-installation)
3. [Organisation du code](#3-organisation-du-code)
4. [Base de données](#4-base-de-données)
5. [API](#5-api)
6. [Comptes et accès](#6-comptes-et-accès)
7. [Calcul d'une tournée](#7-calcul-dune-tournée)
8. [Validation des signalements](#8-validation-des-signalements)
9. [Application du livreur](#9-application-du-livreur)
10. [Page d'administration](#10-page-dadministration)
11. [Entretien](#11-entretien)
12. [En cas de problème](#12-en-cas-de-problème)

## 1. Vue d'ensemble

Le livreur saisit ses colis. Le serveur calcule l'ordre de passage et le chemin, colis urgents d'abord. Les routes signalées par plusieurs livreurs sont ensuite évitées pour tous.

```mermaid
flowchart LR
    M["Livra, application du livreur<br>Flutter, Android"] <--> A["API<br>Python, FastAPI"]
    W["Page d'administration<br>React"] <--> A
    A <--> B[("PostgreSQL")]
    A --> V["Valhalla<br>temps et chemins"]
    A --> G["Gmail<br>codes par email"]
    M --> O["OpenFreeMap<br>fond de carte"]
```

- L'application et la page web ne parlent qu'à l'API, jamais à la base.
- Le calcul se fait toujours sur le serveur. Le téléphone suit le chemin et demande un nouveau calcul si le livreur s'en écarte.
- Les rues et les lieux de Lomé viennent d'OpenStreetMap. Valhalla et notre base partent du même fichier de carte.

Le projet tourne sur un PC. Il est prêt pour deux offres gratuites : Render, où l'API et Valhalla partagent un seul service, et Neon pour la base : voir [Mise en ligne](#13-mise-en-ligne-sur-render).

## 2. Installation

Compter une petite heure, surtout en téléchargements. Les commandes sont pour PowerShell, sous Windows.

### Ce qu'il faut avoir

| Programme | Pour |
|---|---|
| Git | Récupérer le projet |
| Python 3.12 ou plus récent | L'API. Essayée avec 3.12 et 3.14 |
| PostgreSQL 18 | La base de données. Retenir le mot de passe choisi pendant l'installation |
| Docker Desktop | Valhalla |
| Node.js 24 et pnpm (`npm install -g pnpm`) | La page d'administration |
| Flutter 3.50 et Chrome | Livra, l'application du livreur |
| Android Studio | Seulement pour l'essayer sur Android |

### Étape 1. Récupérer le projet

```powershell
git clone https://github.com/TCC2320-projet-tutore-2026/tcc2320-livreurs.git
cd tcc2320-livreurs
```

### Étape 2. La carte et Valhalla

Lancer Docker Desktop, puis, depuis la racine du projet :

```powershell
mkdir valhalla\donnees
curl.exe -L -o valhalla\donnees\togo-latest.osm.pbf https://download.geofabrik.de/africa/togo-latest.osm.pbf
docker compose up -d
```

Attendre que http://localhost:8002/status réponde, environ une minute la première fois.

### Étape 3. La base

Le mot de passe PostgreSQL est demandé à chaque commande.

```powershell
& "C:\Program Files\PostgreSQL\18\bin\createdb.exe" -U postgres tcc2320
& "C:\Program Files\PostgreSQL\18\bin\createdb.exe" -U postgres tcc2320_test
```

### Étape 4. L'API

```powershell
cd api
copy .env.example .env
notepad .env
```

Dans `.env`, remplacer `MOT_DE_PASSE` par celui de PostgreSQL, aux deux endroits. Le compte Gmail ne sert qu'à envoyer les codes par email : on peut laisser les valeurs d'exemple pour un premier essai.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head          # crée les tables
python -m app.chargement      # charge les rues et les lieux, 20 secondes
python -m app.administrateur  # crée le premier administrateur
fastapi dev main.py
```

Le mot de passe de l'administrateur ne s'affiche pas pendant la saisie : c'est normal.

http://127.0.0.1:8000/sante doit répondre que tout va bien. Laisser cette fenêtre ouverte.

Pour voir tout de suite l'application avec huit livreurs inventés, remplacer la dernière commande par `python -m app.demonstration`. Elle affiche les comptes à utiliser.

### Étape 5. L'application du livreur (Livra)

Livra a son propre dépôt. Il contient l'application du livreur et une administration. Dans une autre fenêtre, depuis le dossier où le ranger :

```powershell
git clone https://github.com/TCC2320-projet-tutore-2026/tcc2320_front_end_flutter.git
cd tcc2320_front_end_flutter
flutter pub get
```

Puis lancer ce qu'il faut :

```powershell
# Application du livreur, dans Chrome
flutter run -d chrome --web-port 5174 --dart-define=API_URL=http://localhost:8000
# Application du livreur, dans l'émulateur Android
flutter run --dart-define=API_URL=http://10.0.2.2:8000
# Administration
flutter run -d chrome -t lib/main_admin.dart --web-port 5173 --dart-define=API_URL=http://localhost:8000
```

Garder ces ports, l'API refuse les autres. Sans `API_URL`, Livra tourne avec ses propres données fictives. Le livreur se connecte avec un **numéro de téléphone**. L'administrateur est celui de l'étape 4. Le fond de carte vient d'OpenFreeMap, sans compte ni réglage.

Pour l'installer sur un vrai téléphone Android, suivre « Sur un téléphone Android » dans le README de Livra.

Pour lancer `flutter test`, le dossier de Livra doit avoir un chemin court, comme `C:\livra` : au-delà de 130 caractères environ, Windows empêche le paquet de la carte de préparer sa bibliothèque. Chrome n'est pas concerné.

### Étape 6. La page d'administration

Dans une autre fenêtre, depuis la racine :

```powershell
cd web
pnpm install
pnpm dev
```

Ouvrir http://localhost:5173 et se connecter avec l'administrateur créé à l'étape 4. L'administration de Livra utilise le même port : fermer l'une avant d'ouvrir l'autre.

### Vérifier l'installation

| Partie | Commandes | Résultat attendu |
|---|---|---|
| `api/` | `pytest` | Tous les tests passent. Ceux de `test_carte_reelle.py` s'ignorent si Valhalla est éteint |
| `web/` | `pnpm lint`, `pnpm test`, `pnpm build` | Aucune erreur |
| Livra | `dart analyze`, `flutter test` | Aucun problème, tous les tests passent |

## 3. Organisation du code

```
api/        API : comptes, signalements, calcul des tournées
  app/        le code ; app/routes/ contient une partie de l'API par fichier,
              app/v1/ l'API de l'application Flutter
  tests/      les tests
  migrations/ les changements successifs de la base
web/        Page d'administration : src/ contient un fichier par rubrique
valhalla/   Réglages du calcul de chemin
docs/       Documentation
```

Livra est dans son propre dépôt, `tcc2320_front_end_flutter`. Son README décrit son code et ses réglages.

Dans l'API, les fichiers à connaître :

| Fichier | Rôle |
|---|---|
| `main.py` | Assemble l'application |
| `app/modeles.py` | Les tables |
| `app/moteur.py` | Choix de l'ordre de passage |
| `app/validation.py` | Décompte des signalements |
| `app/tournees.py` | Ce que les deux API font de la même façon sur une tournée |
| `app/carte.py` | Seul contact avec Valhalla |
| `app/securite.py` | Mots de passe, sessions, droits d'accès |
| `app/courriels.py` | Envoi des emails |
| `app/conservation.py` | Effacement des anciens lieux |
| `app/chargement.py` | Lecture de la carte |

Les conventions de code et les décisions du projet sont dans [CLAUDE.md](../CLAUDE.md), à la racine.

## 4. Base de données

```mermaid
erDiagram
    LIVREUR ||--o{ TOURNEE : realise
    LIVREUR ||--o{ SIGNALEMENT : publie
    LIVREUR ||--o{ SESSION_LIVREUR : ouvre
    LIVREUR |o--o{ CODE_OTP : recoit
    ADMINISTRATEUR |o--o{ CODE_OTP : recoit
    ADMINISTRATEUR ||--o{ SESSION_ADMINISTRATEUR : ouvre
    ADMINISTRATEUR |o--o{ DECISION_COMPTE : prend
    LIVREUR ||--o{ DECISION_COMPTE : concerne
    TOURNEE ||--o{ POINT_LIVRAISON : contient
    TOURNEE ||--o| ITINERAIRE : suit
    SIGNALEMENT }o--|| ROUTE : concerne
    ROUTE ||--o{ PLAGE_EMBOUTEILLAGE : connait
    LIVREUR {
        uuid id PK
        text nom "vide si compte fermé"
        int numero "court, montré dans l'administration"
        text email "ou telephone ; vide si compte fermé"
        text telephone "+228..., vide si compte fermé"
        text mot_de_passe_hache "vide si compte fermé"
        date date_inscription
        text engin "MOTO, VOITURE"
        text statut_compte "ACTIF, SUSPENDU"
        text motif_suspension
        bool consentement_gps
        date date_consentement
        text version_consentement "texte accepté"
        date date_fermeture
    }
    TOURNEE {
        uuid id PK
        uuid livreur_id FK
        date date_creation
        date date_fin
        text statut "EN_PREPARATION, EN_COURS, ARCHIVEE"
        text engin
        float distance_parcourue_km
    }
    POINT_LIVRAISON {
        uuid id PK
        uuid tournee_id FK
        text libelle_repere "vide une fois effacé"
        text quartier "vide une fois effacé"
        text description "facultative, vide une fois effacée"
        float latitude "vide une fois effacée"
        float longitude "vide une fois effacée"
        text priorite "URGENT, NON_URGENT"
        int urgence "1 à 5 ; URGENT à partir de 4"
        float distance_km "trajet prévu jusqu'au point"
        int rang_passage
        text acces "NORMAL, ROUTE_DEGRADEE, INACCESSIBLE"
        text statut "A_LIVRER, LIVRE, CLIENT_ABSENT"
        date ajoute_le
    }
    ITINERAIRE {
        uuid id PK
        uuid tournee_id FK
        date calcule_le
        json trace_geo_json
        float distance_km
        int duree_min
        float calcul_s "durée du calcul"
    }
    SIGNALEMENT {
        uuid id PK
        uuid livreur_id FK
        uuid route_id FK
        text type "ROUTE_DEGRADEE, EMBOUTEILLAGE, VOIE_INTERDITE, ROUTE_PRATICABLE"
        text engin_concerne
        float latitude
        float longitude
        date horodatage
        text statut "EN_ATTENTE, VALIDE, LEVE, CONTREDIT"
        date valide_le
    }
    ROUTE {
        uuid id PK
        text identifiant_externe
        text nom_voie
        json trace_geo_json
        text etat "PRATICABLE, DEGRADEE"
        bool interdite_moto
        bool interdite_voiture
    }
    PLAGE_EMBOUTEILLAGE {
        uuid id PK
        uuid route_id FK
        text jour
        time heure_debut
        time heure_fin
    }
    ADMINISTRATEUR {
        uuid id PK
        text nom
        text email
        text mot_de_passe_hache "vide tant que invité"
    }
    DECISION_COMPTE {
        uuid id PK
        uuid livreur_id FK
        uuid administrateur_id FK "vide si retiré depuis"
        text nom_administrateur
        text type "SUSPENSION, REACTIVATION"
        text motif "vide si compte fermé"
        date prise_le
    }
    CODE_OTP {
        uuid id PK
        uuid livreur_id FK "ou administrateur_id"
        uuid administrateur_id FK
        text code_hache
        date cree_le
        date expire_le
        date utilise_le
        int essais
    }
    SESSION_LIVREUR {
        text jeton_hache PK
        uuid livreur_id FK
        date expire_le
        text renouvellement_hache "application Flutter seulement"
        date renouvellement_expire_le
    }
    SESSION_ADMINISTRATEUR {
        text jeton_hache PK
        uuid administrateur_id FK
        date expire_le
    }
```

Trois tables n'ont pas de lien avec les autres :

- `parametres` : une seule ligne, les réglages de la [page d'administration](#10-page-dadministration) ;
- `lieu_repere` : les lieux nommés de Lomé, pour la recherche ;
- `echec_connexion` : les mots de passe refusés, pour limiter les essais. L'email n'y est pas lisible.

**Une route** est une rue d'OpenStreetMap, coupée à un carrefour tous les 500 m environ si elle est longue.

La base refuse elle-même, sans compter sur le code :

- deux comptes avec le même email ou le même téléphone ;
- un compte ouvert sans email ni téléphone ;
- une urgence hors de 1 à 5, ou qui contredit la priorité ;
- deux tournées non terminées pour un livreur ;
- deux itinéraires pour une tournée ;
- une voie interdite sans engin ;
- la suppression d'un signalement ;
- un compte fermé qui garderait un nom, un email, un téléphone ou un mot de passe ;
- un lieu de livraison à moitié effacé.

**Les anciens lieux s'effacent seuls** (`app/conservation.py`), au démarrage de l'API puis une fois par jour : ceux des tournées terminées depuis plus de 12 mois. Fermer un compte efface aussitôt les siens. Le nom du lieu, son quartier, sa position, la description du colis et le tracé disparaissent ; dates, colis et kilomètres restent.

## 5. API

La description complète, avec les données échangées et un bouton d'essai, est sur http://127.0.0.1:8000/docs quand l'API tourne.

L'API a deux portes sur la même base et le même calcul : [celle de Livra](#application-flutter-v1), sous `/v1`, et la première, décrite ici. De celle-ci, `web/` utilise la partie `/administration`. Les parties comptes, tournées et terrain servaient à la première application du livreur, retirée le 31 décembre 2026 : elles marchent toujours, mais plus aucune application ne les appelle.

**Règles communes**

- Les données sont en JSON, avec des noms en `camelCase`. Les dates sont en UTC, qui est aussi l'heure de Lomé.
- La connexion donne un jeton, à joindre ensuite à chaque demande : `Authorization: Bearer <jeton>`.
- Une erreur a toujours la même forme : `{ "code": "...", "message": "...", "champs": [...] }`, avec un message en français.
- Ce qui appartient à un autre livreur répond 404, comme si cela n'existait pas.

| Erreur | Sens |
|---|---|
| 400 | Code reçu par email faux ou expiré |
| 401 | Pas connecté, ou session finie |
| 403 | Compte suspendu, ou position non autorisée |
| 404 | Introuvable |
| 409 | La demande contredit l'état actuel, par exemple une tournée modifiée pendant le calcul |
| 422 | Donnée absente ou invalide, ou point hors de Lomé |
| 429 | Trop d'essais |
| 503 | Service cartographique en panne |

### Comptes

| Demande | Effet |
|---|---|
| `POST /inscription` | Crée un compte et connecte |
| `POST /connexion`, `POST /deconnexion` | Ouvre ou ferme la session |
| `GET /moi`, `PUT /moi` | Lit ou change le nom et l'engin |
| `PUT /moi/consentement` | Donne ou retire l'accord à la géolocalisation |
| `POST /moi/fermeture` | Ferme le compte, efface l'identité, les lieux et les trajets |
| `POST /mot-de-passe/code` | Envoie un code par email |
| `POST /mot-de-passe` | Change le mot de passe avec ce code |

### Tournées

| Demande | Effet |
|---|---|
| `POST /tournees` | Ouvre une tournée |
| `GET /tournees` | Historique et totaux, par pages de 20 |
| `GET /tournees/en-cours` | La tournée non terminée |
| `GET /tournees/{id}` | Une tournée |
| `POST /tournees/{id}/points` | Ajoute un colis, 40 à livrer au plus |
| `PUT /tournees/{id}/points/{id}` | Change son nom ou sa priorité |
| `DELETE /tournees/{id}/points/{id}` | Le retire |
| `POST /tournees/{id}/calcul` | Calcule l'ordre et le chemin depuis la position du livreur |
| `PUT /tournees/{id}/points/{id}/statut` | Marque « livré » ou « client absent » |
| `PUT /tournees/{id}/distance` | Enregistre les kilomètres parcourus |

### Terrain

| Demande | Effet |
|---|---|
| `GET /lieux` | Cherche un lieu, même mal écrit |
| `POST /routes/proche` | Trouve la rue touchée sur la carte |
| `POST /signalements` | Envoie un signalement |

### Administration

Toutes ces adresses commencent par `/administration`.

| Demande | Effet |
|---|---|
| `POST /connexion`, `POST /deconnexion`, `GET /moi` | Session de l'administrateur |
| `POST /mot-de-passe/code`, `POST /mot-de-passe` | Première connexion ou mot de passe oublié |
| `GET`, `POST /administrateurs`, `DELETE /administrateurs/{id}` | Liste, invite ou retire un administrateur |
| `GET /comptes-reperes` | Comptes contredits ou suspendus |
| `GET /livreurs/{id}/signalements-contredits` | Le détail |
| `GET /livreurs/{id}/decisions` | Qui l'a suspendu ou réactivé, quand et pourquoi |
| `PUT`, `DELETE /livreurs/{id}/suspension` | Suspend, avec un motif, ou réactive |
| `GET`, `PUT /parametres` | Lit ou change les réglages |
| `GET /statistiques` | Chiffres d'usage |

`GET /sante` dit si l'API joint la base.

### Application Flutter (`/v1`)

Ces adresses suivent le format attendu par Livra, différent du reste :

- noms en `snake_case`, codes en minuscules (`moto`, `client_absent`), positions en `lat` et `lng` ;
- listes par pages : `{ "elements": [...], "page": 1, "total": 42 }` ;
- dans une erreur, `champs` donne un message par champ : `{ "telephone": "..." }`.

| Demande | Effet |
|---|---|
| `POST /v1/auth/inscription`, `/connexion`, `/deconnexion` | Compte et session, avec un numéro de téléphone |
| `POST /v1/auth/renouveler` | Donne un nouveau jeton d'accès |
| `POST /v1/auth/mot-de-passe/code` | Envoie un code à l'email du compte. Répond la même chose si le numéro est inconnu ou sans email |
| `POST /v1/auth/mot-de-passe` | Change le mot de passe avec ce code et déconnecte tous les téléphones |
| `GET /v1/config` | Réglages dont le téléphone a besoin |
| `GET`, `PATCH /v1/moi` | Lit ou change le nom, le téléphone, l'email et l'engin. Le téléphone et l'email demandent le mot de passe |
| `POST /v1/moi/mot-de-passe` | Change le mot de passe et déconnecte les autres téléphones |
| `POST`, `DELETE /v1/moi/consentement` | Donne ou retire l'accord à la géolocalisation |
| `POST /v1/moi/fermeture` | Ferme le compte, avec le mot de passe |
| `GET /v1/moi/resume` | Colis, kilomètres et tournées de la semaine, du mois ou depuis le début |
| `GET /v1/lieux` | Cherche un lieu, ou ceux autour d'un point |
| `GET /v1/rues/proches`, `GET /v1/rues/{id}` | Les rues autour du livreur, leur état et leurs signalements |
| `POST /v1/signalements` | Envoie un signalement et rend le décompte |
| `POST /v1/tournees` | Crée et calcule une tournée d'un seul coup. Chaque colis peut avoir une `description` de 200 caractères |
| `GET /v1/tournees`, `/en-cours`, `/{id}` | Historique, tournée en cours, détail |
| `POST /v1/tournees/{id}/recalcul` | Recalcule, avec un colis en plus ou en moins si besoin |
| `PATCH /v1/tournees/{id}/arrets/{id}` | Marque un colis, ou annule le marquage |
| `POST /v1/tournees/{id}/terminer` | Archive la tournée |

Pour l'équipe, sous `/v1/admin` :

| Demande | Effet |
|---|---|
| `POST /auth/connexion`, `/auth/deconnexion` | Session de l'administrateur |
| `GET /statistiques` | Chiffres d'usage, jour par jour et par heure |
| `GET /signalements` | Les signalements regroupés par rue et par problème |
| `GET /comptes`, `POST`, `DELETE /comptes/{id}/suspension` | Cherche un livreur, le suspend ou le réactive |
| `GET`, `PUT /reglages` | Lit ou change les réglages |
| `GET /maintenance` | Version de l'API et erreurs des dernières 24 heures |

Ce qui change par rapport à l'autre API :

- **Créer** une tournée enregistre et calcule ensemble. Si la carte est en panne, rien n'est enregistré et Livra garde les colis. Une tournée dont aucun colis n'est marqué est remplacée.
- **Terminer** est une demande à part : marquer le dernier colis n'archive rien, pour laisser le temps d'annuler.
- **Email** : facultatif. Il ne sert qu'à retrouver un mot de passe oublié.
- **Distance et heure de fin** : Livra les joint à la demande « terminer ». Sans distance, l'API garde la somme des trajets prévus.
- **Sans réseau** : les statuts attendent dans le téléphone. Terminer la tournée demande le réseau.
- **Demande renvoyée** après une coupure : elle n'ajoute, ne retire et ne marque rien deux fois.

## 6. Comptes et accès

| Règle | Valeur |
|---|---|
| Mot de passe | 8 caractères au moins, gardé haché |
| Mots de passe refusés | 5 en 15 minutes, puis il faut attendre |
| Session d'un livreur | 30 jours, prolongée à l'usage |
| Session d'un livreur dans Livra | Jeton d'accès de 15 minutes, renouvelé seul pendant 30 jours, prolongés à l'usage |
| Session d'un administrateur | 12 heures |
| Code par email | 6 chiffres, 15 minutes, 5 essais, un envoi par minute et cinq par heure |
| Invitation d'un administrateur | 24 heures |

- Le compte est vérifié à chaque demande : une suspension prend effet tout de suite.
- Sans accord à la géolocalisation, l'API refuse le calcul et le signalement.
- Un jeton de livreur n'ouvre rien dans l'administration, et l'inverse non plus.
- Un administrateur se crée par la commande `python -m app.administrateur`, ou sur invitation d'un autre.

Ce que nous gardons et pourquoi : [données personnelles](donnees_personnelles.md).

## 7. Calcul d'une tournée

1. **Lire le terrain** : routes dégradées, voies interdites à l'engin du livreur, embouteillages probables à cette heure.
2. **Demander à Valhalla les temps de trajet** entre tous les points, sans les routes écartées.
3. **Choisir l'ordre** : le colis urgent atteint le plus vite, puis le suivant depuis ce point, et ainsi de suite. Les autres colis viennent ensuite, selon la même règle. Dans Livra, l'urgence va de 1 à 5 : le calcul finit un niveau avant de passer au suivant, et 4 et 5 comptent comme « urgent ».
4. **Demander le chemin** complet et l'enregistrer.

**Embouteillage.** La route n'est pas interdite : le temps du trajet est multiplié par 1,5, comparé au détour, et le plus rapide des deux est gardé. Exemple : A est à 6 minutes, mais à 9 avec l'embouteillage et à 10 par le détour ; B est à 8 minutes. On va d'abord en B.

Livra permet d'ajouter une pénalité en minutes. Elle s'ajoute après la multiplication : avec 2 minutes, le trajet de 6 minutes en vaut 11. Au départ, elle est à 0.

**Point difficile à atteindre.** S'il faut passer par une route dégradée, il reste dans l'ordre, avec un avertissement. S'il n'y a que des voies interdites à l'engin, il est déclaré inaccessible.

**Quand recalculer.** Un colis ajouté ou retiré, une priorité changée, ou un écart au chemin constaté trois fois de suite. Marquer une livraison ne change pas l'ordre.

**Durée d'un calcul** : environ 2 secondes pour 40 colis.

## 8. Validation des signalements

On compte des livreurs différents, jamais des signalements. Personne ne valide à la main.

```mermaid
stateDiagram-v2
    [*] --> EN_ATTENTE : un livreur signale
    EN_ATTENTE --> VALIDE : 3 livreurs d'accord
    EN_ATTENTE --> CONTREDIT : 3 livreurs disent « praticable »
    EN_ATTENTE --> LEVE : son auteur revient dessus
    VALIDE --> LEVE : 2 livreurs disent « praticable »
```

| Signalement | Effet une fois validé | Concordent s'ils portent sur |
|---|---|---|
| Route dégradée | Écartée pour tous | La même route |
| Voie interdite | Écartée pour cet engin | La même route et le même engin |
| Embouteillage | Trajet pénalisé | La même route, le même jour de la semaine, la même tranche d'une heure (30 minutes ou 2 heures si on le règle dans Livra) |
| Route praticable | Lève ou contredit les autres | |

- « Praticable » lève l'état dégradé pour tous, l'interdiction seulement pour l'engin de son auteur, et l'embouteillage seulement s'il est déclaré ce même jour de la semaine, à cette même heure.
- Rien n'expire : un signalement change de statut et reste en base.
- Seuls les signalements contredits font repérer un compte. Sa suspension est toujours décidée par un administrateur.

## 9. Application du livreur

Ce qui suit décrit Livra. Son code et ses réglages sont expliqués dans le README de son dépôt.

- **Position** : lue en continu pendant la navigation seulement, écran allumé. Elle part au serveur pour un calcul, un signalement, une recherche de lieu ou les rues proches, jamais en continu.
- **Sans réseau** : la tournée reste utilisable. Les marquages s'écrivent d'abord dans le téléphone, puis partent au retour du réseau. Ni calcul, ni signalement, ni fin de tournée hors connexion.
- **Kilomètres** : additionnés par le téléphone, qui n'envoie que le total à la fin.
- **Dans le téléphone** : les jetons, le profil et la tournée en cours, chiffrés.
- **Fond de carte** : les données d'OpenStreetMap, fournies par OpenFreeMap, gratuit et sans clé. Le téléphone les dessine avec notre propre style, `lib/carte/style_carte.dart`, qui a une palette de jour et une de nuit. Les zones déjà vues restent un temps dans le téléphone ; aucune n'est téléchargée à l'avance. La démonstration et les tests montrent un plan simplifié, sans réseau.

**Avant de publier Livra**, il reste à faire dans son dépôt :

- choisir l'identifiant Android, encore `com.example...`, refusé par Google Play ;
- mettre une vraie clé de signature : la version publiée est encore signée avec la clé d'essai. Ne jamais perdre cette clé, car Android refuse une mise à jour signée avec une autre ;
- donner l'adresse de contact (`CONTACT`) et l'adresse de l'API en `https` ;
- refuser une adresse d'API sans `https` : le code ne le fait pas encore ;
- limiter la place prise par la carte : par défaut, elle peut aller jusqu'à 1 Go.

## 10. Page d'administration

| Rubrique | Contenu |
|---|---|
| Statistiques | Livreurs, tournées, colis, signalements, et l'écart entre l'heure de fin prévue et la vraie |
| Comptes repérés | Livreurs dont des signalements ont été contredits, avec suspension, réactivation, et qui l'a décidé |
| Paramètres | Les réglages ci-dessous |
| Administrateurs | Inviter ou retirer un membre du groupe |

| Paramètre | Au départ | Sens |
|---|---|---|
| Valider un signalement | 3 | Nombre de livreurs différents (2 à 20) |
| Remettre une rue | 2 | Livreurs différents pour qu'une route écartée revienne (1 à 3) |
| Pénalité d'embouteillage | 1,5 | Multiplie la durée du trajet |
| Durée d'un arrêt | 5 min | Comptée pour chaque colis (0 à 60) |
| Écart toléré au chemin | 50 m | Au-delà, le téléphone demande un nouveau calcul |

Un changement vaut pour le prochain signalement et le prochain calcul.

L'administration de Livra règle tout cela, et aussi :

| Paramètre | Au départ | Sens |
|---|---|---|
| Tranche horaire | 60 min | Durée d'un créneau d'embouteillage : 30, 60 ou 120 |
| Pénalité en minutes | 0 | S'ajoute au trajet embouteillé, après la multiplication |
| Temps de calcul maximal | 15 s | Temps que le téléphone attend un calcul |
| Seuil de la méthode approchée | 10 | Gardé, mais sans effet : notre moteur n'a qu'une méthode |

Elle n'invite pas d'administrateur : cela se fait dans `web/` ou par la commande de l'étape 4.

## 11. Entretien

| Besoin | Où |
|---|---|
| Sauvegarder et restaurer la base | [api/README.md](../api/README.md) |
| Récupérer un changement de la base : `alembic upgrade head`, après une sauvegarde | [api/README.md](../api/README.md) |
| Mettre la carte à jour | Télécharger le fichier de l'étape 2, `docker compose restart`, puis `python -m app.chargement`. Les signalements sont gardés |
| Changer `valhalla/reglages.json` | Puis `docker compose restart` |
| Ajouter un paquet Python | `pip freeze > requirements.txt` |

## 12. En cas de problème

| Ce qu'on voit | Cause et solution |
|---|---|
| `Activate.ps1` refusé par PowerShell | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| `password authentication failed` | Mot de passe faux dans `api/.env`. Les caractères spéciaux s'écrivent encodés : `@` devient `%40` |
| « Le service de carte ne répond pas » | Docker Desktop est fermé, ou Valhalla n'a pas fini de démarrer |
| La recherche ne trouve aucun lieu | `python -m app.chargement` n'a pas été lancé |
| Livra dans Chrome ne joint pas l'API | L'application du livreur doit être sur le port 5174, l'administration sur le port 5173 |
| Livra affiche des données inconnues | `API_URL` manque dans la commande : elle utilise ses données fictives |
| Livra refuse un compte existant | Ce compte a été créé avec un email, dans la première application. S'inscrire avec un téléphone |
| Le port 8000 est pris | Une autre API tourne déjà : l'arrêter avec `Ctrl + C` |
| Livra n'envoie aucun code | Le compte n'a pas d'email : il s'ajoute dans « Modifier mes informations » |
| Aucun code par email | Compte Gmail à régler dans `api/.env`, avec un mot de passe d'application |
| En ligne, Livra dit que le serveur ne répond pas | Le service gratuit dormait : ouvrir son adresse `/sante`, attendre une minute, puis réessayer |

## 13. Mise en ligne sur Render

Render héberge le service, Neon la base PostgreSQL. Leurs offres gratuites suffisent pour essayer et montrer le projet, pas pour de vrais livreurs. La base gratuite de Render n'est pas utilisée : elle est supprimée après un mois, et un compte n'en a qu'une.

| Fichier | Rôle |
|---|---|
| `render.yaml` | Dit à Render quoi créer : le service `livra-api`, à Francfort |
| `Dockerfile` | Construit le conteneur : il télécharge la carte du Togo, la prépare pour Valhalla et y ajoute l'API |
| `demarrer.sh` | Démarre Valhalla, met la base à jour (`alembic upgrade head`), puis lance l'API |
| `.dockerignore` | Garde hors du conteneur les secrets, les sauvegardes et les tests |

Valhalla n'écoute que dans le conteneur : depuis internet, on ne joint que l'API.

### Étape 1. Créer la base et le service

1. Sur [neon.com](https://neon.com), créer un projet avec PostgreSQL 18 et la région AWS Europe (Frankfurt), la plus proche du service. Cliquer sur **Connect**, désactiver **Connection pooling**, puis copier l'adresse. Elle contient le mot de passe : ne la mettre dans aucun fichier du dépôt ni dans un message.
2. Envoyer le code sur GitHub, dans la branche que Render va lire : `git push https://github.com/TCC2320-projet-tutore-2026/tcc2320-livreurs-fastapi.git develop:charly`. Chaque nouvel envoi remet le service à jour.
3. Sur [render.com](https://render.com), créer un compte avec GitHub, et lui donner accès au dépôt `tcc2320-livreurs-fastapi`. Le dépôt est à l'organisation du groupe : son propriétaire devra peut-être accepter.
4. **New > Blueprint**, choisir le dépôt et la branche `charly`, coller l'adresse de Neon dans `DATABASE_URL`, vérifier que l'offre est bien gratuite (`free`), puis **Deploy Blueprint**.
5. Attendre la fin de la construction. L'adresse du service s'affiche en haut de sa page. Ajoutée de `/sante`, elle doit répondre `{"api":"ok","base":"ok"}`.

### Étape 2. Remplir la base

À faire une fois, depuis le PC : l'offre gratuite n'ouvre pas de terminal sur le serveur. Télécharger de nouveau la carte (section 2, étape 2), pour avoir la même que le serveur. Utiliser la même adresse de Neon.

```powershell
cd api
# Venv activé, comme à l'étape 4 de l'installation
$env:DATABASE_URL = 'ADRESSE_COPIEE'
python -m app.chargement
python -m app.administrateur
Remove-Item Env:DATABASE_URL
```

La dernière ligne compte : sans elle, les commandes suivantes de ce terminal continueraient d'agir sur la base en ligne.

### Étape 3. Brancher Livra

Depuis le dossier de Livra, téléphone branché :

```powershell
flutter run -d IDENTIFIANT --release --dart-define=ENV=prod --dart-define=API_URL=https://ADRESSE_DU_SERVICE
```

Le câble peut ensuite être retiré. L'administration se lance sur le PC, avec la même adresse :

```powershell
flutter run -d chrome -t lib/main_admin.dart --web-port 5173 --dart-define=API_URL=https://ADRESSE_DU_SERVICE
```

Dans ses réglages, mettre le **temps de calcul** à 60 secondes : avec 15, Livra abandonne les grandes tournées avant la réponse.

### Ce que l'offre gratuite ne permet pas

| Limite | Conséquence |
|---|---|
| Neon ne permet de revenir que 6 heures en arrière | Faire aussi ses propres sauvegardes, voir ci-dessous |
| La base fonctionne environ 400 heures par mois, puis s'arrête jusqu'au mois suivant | Elle dort quand le service dort. Ne pas le garder éveillé avec un outil qui l'appelle sans arrêt |
| Le service s'endort après 15 minutes sans visite | Le premier appel attend environ une minute, et Livra affiche alors une erreur. Ouvrir `/sante` avant une démonstration |
| L'envoi par Gmail est bloqué | « Mot de passe oublié » et l'invitation d'un administrateur n'envoient aucun code. Un administrateur se crée avec la commande de l'étape 2 |
| Peu de puissance | Calcul plus lent, voir ci-dessous |

Mesuré le 1er janvier 2027 sur un PC, conteneur limité comme chez Render (un dixième de processeur, 512 Mo) et aucune rue signalée. À refaire en ligne.

| Mesure | Résultat |
|---|---|
| Démarrage | 40 s |
| Inscription | 0,5 s |
| Tournée de 10, 20 et 40 colis | 3 à 5 s, 10 s, 20 à 22 s |
| Mémoire | 293 Mo au plus |
| Base, rues et lieux chargés | 27 Mo sur 1 Go |

### Sauvegarder la base en ligne

```powershell
& "C:\Program Files\PostgreSQL\18\bin\pg_dump.exe" -Fc --no-owner --no-privileges -f livra.dump 'ADRESSE_COPIEE'
```

Pour la restaurer, dans une base vide : `pg_restore --no-owner --no-privileges -d 'ADRESSE_DE_LA_BASE_VIDE' livra.dump`. Ce fichier contient des données personnelles : ne jamais l'envoyer ni le commiter.
