# Application d'optimisation des livraisons (Lomé)

Application Android gratuite pour les livreurs de Lomé. Le livreur saisit ses points de livraison ; le serveur calcule l'ordre de passage et le chemin, colis urgents d'abord ; les signalements des livreurs (routes dégradées, embouteillages, voies interdites) corrigent les calculs suivants.

Projet de groupe, mais une seule personne écrit le code : préférer les solutions simples, sans couche ni dépendance dont la V1 n'a pas besoin. Répondre en français.

## Documents de référence

Dans `docs/`. Le code cite leurs références (EF7.2, RG4...) quand une règle n'est pas évidente.

- `analyse_systemique_*.pdf` : objectifs O1-O6, contraintes C1-C13, limites, sous-systèmes SS1-SS9.
- `cahier_des_charges.pdf` : périmètre V1, exigences EF1.1-EF9.4, règles de gestion RG1-RG11.
- `verification.md` : rapport de tests, avec la preuve de chaque exigence et de chaque règle. À compléter quand on en ajoute.
- `documentation_technique.md` (installation, API, base), `guide_livreur.md` (captures dans `docs/captures/`) et `donnees_personnelles.md` : à tenir à jour quand ce qu'ils décrivent change.
- `dossier_de_conception.pdf` : diagramme de classes (p. 6), statuts et paramètres (p. 11), base (p. 12-13), scénarios (p. 14-15). C'est la référence pour coder.

Pour lire le texte, dans Git Bash : `pdftotext -layout -enc UTF-8 docs/<fichier>.pdf -`. Les diagrammes sont des images, absentes du texte extrait ; le modèle est recopié plus bas.

En cas de contradiction, la section « Décisions prises » ci-dessous l'emporte, puis le dossier de conception, puis le cahier des charges. Signaler l'écart plutôt que trancher en silence.

## Avancement

Le plan complet, en 22 étapes, est dans `CHECKPOINT.md` à la racine. Ce fichier est local et ne se commite pas (`.git/info/exclude`).

- Le lire avant de commencer un travail, suivre l'ordre des étapes et n'en mener qu'une à la fois.
- **Ne commencer une étape que lorsque l'utilisateur en donne l'ordre par écrit. Valider une étape n'est pas l'ordre de commencer la suivante.**
- Cocher les cases au fur et à mesure. Une étape passe à `TERMINÉE` quand ses critères ont été testés pour de vrai et que l'utilisateur a donné son accord.

## Architecture

| Dossier | Rôle | Technologie | Hébergement prévu |
|---|---|---|---|
| `api/` | Comptes, validation des signalements, calcul des tournées | Python 3.14, FastAPI, PostgreSQL | Render |
| `mobile/` | Application du livreur, Android seulement | Flutter 3.50, Dart 3.14 | Google Play |
| `web/` | Page d'administration, réservée au groupe | React 19, TypeScript 6, Vite 8 | Vercel |

L'application Flutter « Livra » (livreur et administration) est dans un autre dépôt, `tcc2320_front_end_flutter`, et utilise l'API sous `/v1`. L'utilisateur l'a choisie comme frontend de ce serveur le 30 décembre 2026 ; `mobile/` et `web/` restent et fonctionnent toujours.

- Mobile et web ne parlent qu'à l'API, jamais à la base. Seule exception : le mobile charge le fond de carte directement auprès du service cartographique.
- Tout calcul de tournée se fait sur le serveur (EF7.6). Le téléphone détecte l'écart au chemin et demande le recalcul.
- `mobile/web/` ne sert qu'à tester dans un navigateur ; ce n'est pas une cible de livraison.

## Commandes

PowerShell, chaque bloc depuis la racine du dépôt.

```powershell
# API : http://127.0.0.1:8000, documentation sur /docs
cd api
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head      # applique les migrations
python -m app.chargement  # rues et lieux de Lomé, relançable sans perdre les signalements
python -m app.administrateur  # crée un administrateur ou change son mot de passe
fastapi dev main.py
python -m app.demonstration    # base à part `tcc2320_demo` et API dessus ; --neuve pour repartir de zéro
pytest                    # vide et n'utilise que la base tcc2320_test
alembic revision --autogenerate -m "ajouter la table livreur"

# Valhalla : http://localhost:8002 (Docker Desktop lancé, carte téléchargée, voir valhalla/README.md)
docker compose up -d

# Web : http://localhost:5173 (pnpm uniquement, ni npm ni yarn)
cd web
pnpm install
pnpm dev
pnpm lint
pnpm test
pnpm build        # vérifie aussi les types

# Mobile
cd mobile
flutter pub get
flutter run                                 # émulateur ou téléphone Android
flutter run -d chrome --web-port 5174       # écrans ; l'API refuse tout autre port
flutter analyze
flutter test
```

- `requirements.txt` est un `pip freeze` : après l'ajout d'un paquet, lancer `pip freeze > requirements.txt` avec le venv activé.
- PostgreSQL 18 est installé sur le PC, sans Docker : `tcc2320` pour le développement, `tcc2320_test` pour les tests. Les adresses sont dans `api/.env`.
- Depuis l'émulateur Android, l'API locale s'atteint par `http://10.0.2.2:8000`, pas par `localhost`.
- Avant de dire qu'une tâche est finie, lancer les vérifications de chaque partie modifiée.

## Décisions prises

Points que les documents laissent ouverts ou contradictoires.

- **Carte : Valhalla + OpenStreetMap.** Valhalla tourne dans Docker et fournit temps et chemins, avec les profils moto et voiture. Tous les appels passent par `app/carte.py`, qui lève `CarteIndisponible` (503) en cas de panne et rend `None` quand aucun chemin n'existe. Essai concluant sur Lomé : voir « Ce qu'on sait de Valhalla » ci-dessous.
- **Une route = une rue d'OpenStreetMap**, coupée en morceaux d'environ 500 m quand elle est plus longue, toujours à un carrefour. Un tronçon plus long sans carrefour reste entier (488 routes sur 29 991). `app/chargement.py` les charge depuis le fichier `.osm.pbf`. `identifiantExterne` vaut `way_id/nœud de départ` ; `traceGeoJson` est un `MultiLineString` dont chaque ligne est un tronçon de Valhalla, ce qui donne les points à exclure. Une route disparue de la carte mais signalée est gardée.
- **Lieux repères dans notre base**, chargés depuis le même fichier (9 382 lieux nommés, doublons à moins de 150 m fusionnés). La recherche (`app/lieux.py`, extension PostgreSQL `pg_trgm`) ignore les accents et tolère les fautes (« Deckon » doit trouver « Dékon »). Remplir `nomRecherche` avec `normaliser()`.
- **Zone de Lomé** : `ZONE_LOME` dans `app/geographie.py`, un contour tracé par nous car le Grand Lomé manque dans OpenStreetMap (frontière du Ghana, côte, jusqu'à Adétikopé et Kpogan). Tout point reçu passe par `refuser_hors_de_lome`.
- **Base : SQLAlchemy + Alembic.** Tout changement de schéma passe par une migration, qui ne perd jamais de signalement ni d'historique.
- **« Route praticable » dépend de l'engin.** La déclaration lève l'état dégradé pour tous, mais l'interdiction seulement pour l'engin de son auteur. Enregistrer cet engin dans `enginConcerne` au moment du signalement, car le livreur peut en changer.
- **Embouteillage** : les signalements concordent s'ils portent sur la même route, le même jour de la semaine et la même tranche d'une heure. « Praticable » le lève ou le contredit, mais seulement déclaré ce même jour de la semaine et à cette même heure.
- **Kilomètres parcourus** : le téléphone additionne la distance au fil de la tournée et n'envoie que le total à la fin (`distanceParcourueKm`), jamais la suite des positions. Application fermée ou écran éteint, le trajet manquant est estimé : le long du chemin si le livreur est encore dessus, sinon à vol d'oiseau. Sans réseau, ce total attend comme les statuts de livraison. Il s'envoie à part, quand la réponse à un marquage dit que la tournée est `ARCHIVEE`.
- **Marquage d'une livraison** : renvoyer le même statut ne change rien, même après l'archivage. Le téléphone peut joindre l'heure réelle (`marqueLe`), bornée par le serveur, pour que `dateFin` soit juste après une coupure de réseau. Marquer reste possible sans calcul préalable (carte en panne, pas de consentement).
- **Points d'une tournée** : 40 colis à livrer au plus. Le nom et la priorité se modifient (`PUT /tournees/{id}/points/{id}`) ; changer la priorité efface le rang jusqu'au prochain calcul. Un colis marqué ne se retire pas. Retirer le dernier colis à livrer archive la tournée si d'autres sont marqués.
- **Mot de passe oublié** : réinitialisation par un code OTP envoyé par email. Le code (6 chiffres) est haché en base, à usage unique, valable 15 minutes et 5 essais ; seul le dernier envoyé compte. Un code par minute et cinq par heure au plus : au-delà, la demande est ignorée sans le dire. La réponse de l'API est la même que l'email existe ou non. Changer le mot de passe déconnecte tous les téléphones.
- **Durée de vie des lieux** (`app/conservation.py`) : douze mois après la fin d'une tournée, ou à la fermeture du compte, le libellé et la position de ses points deviennent vides et les étapes de son tracé perdent leur contenu. Les lignes restent, car l'historique et les statistiques les comptent. L'API s'en charge au démarrage puis chaque jour ; `GET /tournees/{id}` rend alors `points` vide. Une tournée non terminée n'est pas touchée.
- **Responsable des données** : le groupe TCC2320. L'adresse de contact manque encore dans `lib/ecrans/donnees.dart` et, pour Livra, dans le réglage `CONTACT` : l'utilisateur la donnera avant la publication. Ne pas écrire l'adresse Gmail actuelle dans le dépôt.
- **Envoi des emails : Gmail**, avec un compte dédié au projet, par `smtp.gmail.com` et un mot de passe d'application rangé dans `api/.env`. Tous les envois passent par `app/courriels.py`, en tâche de fond (`BackgroundTasks`) ; les tests remplacent Gmail et lisent les emails dans la fixture `boite_mail` (l'offre gratuite de Render bloque le SMTP, à revoir au déploiement).
- **API de Livra (`app/v1/`)** : son format vient de son client (`depot_http.dart`, `depot_admin_http.dart` dans son dépôt), qui fait foi. Ne pas le changer d'un seul côté. Elle n'a ni moteur ni règle à elle : tout passe par `moteur.py`, `validation.py` et `app/tournees.py`.
- **Compte par téléphone** : un livreur a un email (ancienne application) ou un téléphone au format `+228...` (Livra), jamais aucun des deux. Dans Livra, l'email est facultatif et ne sert qu'au « mot de passe oublié » ; la réponse est la même que le numéro existe, ait un email ou non.
- **Urgence de 1 à 5** : étend RG2 sans la contredire. Le moteur finit un niveau avant le suivant ; `URGENT` vaut 4 et 5, `NON_URGENT` 1 à 3, et la base refuse un désaccord entre `priorite` et `urgence`.
- **Pénalité en minutes** : s'ajoute après `facteurPenalite` ; 0 au départ, donc l'exemple du dossier reste vrai.
- **Tranche horaire** : 30, 60 ou 120 minutes. La changer ne réécrit pas les plages déjà validées.
- **Tournée dans Livra** : créée et calculée en une fois, rien n'est gardé si la carte est en panne ; archivée par une demande à part ; la distance et l'heure de fin sont mesurées par le téléphone et jointes à cette demande ; sans distance, c'est la somme des trajets prévus.
- **Rapports du groupe** : seuls les PDF sont dans `docs/`. Les fichiers Word, pour les modifier, sont gardés hors du dépôt par l'utilisateur.

**Pas de déploiement pour l'instant** : tout tourne en local. Ne pas proposer ni préparer d'hébergement tant que ce n'est pas demandé ; les questions de production (Valhalla, emails) se régleront à ce moment-là.

### Le moteur (`app/moteur.py`)

- `calculer()` ne connaît ni HTTP ni la base : elle reçoit le départ, les arrêts et le `Terrain` lu par `lire_terrain()`. Les tests (`test_moteur.py`) la font tourner sur de petites villes imaginaires, dont 40 au hasard comparées à un calcul naïf.
- **Embouteillage** : la pénalité s'applique à tout le trajet entre deux arrêts, comme dans l'exemple du dossier (6 min deviennent 9). On compare ce temps à celui d'un trajet qui évite toutes les rues engorgées à l'heure estimée du départ de l'étape.
- **Desserte** : une rue dessert un point si elle est la plus proche, ou à moins de 20 m de plus que la plus proche. S'il n'y a que des rues dégradées, ou s'il faut en traverser une, le point reste dans l'ordre avec l'accès `ROUTE_DEGRADEE`. S'il n'y a que des voies interdites, il est `INACCESSIBLE`, sans rang.
- **Itinéraire** : `traceGeoJson` est une `FeatureCollection`, une ligne par étape, avec `pointId`, `distanceKm`, `dureeMin` et `embouteillage`. `dureeMin` de l'itinéraire compte les trajets, les pénalités et tous les arrêts.
- Le calcul se fait hors transaction ; si la tournée a changé entre-temps, l'API répond 409 `tournee_modifiee` et le téléphone redemande.
- Un calcul reprend l'engin du profil. Les colis déjà marqués gardent leur ordre et passent devant.
- Temps mesurés pour 40 colis : 1,6 s avec quelques rues signalées, 4,6 s avec 110, 10 s si dix livreurs calculent en même temps.

### La validation des signalements (`app/validation.py`)

- Chaque signalement a un ou plusieurs `Sujet` : route dégradée, voie interdite à un engin, embouteillage d'un créneau. « Praticable » répond à tous ceux que son auteur peut constater. On compte par sujet des livreurs différents.
- Seul le dernier mot d'un livreur compte. S'il déclare praticable une route qu'il avait signalée, son signalement en attente passe à `LEVE`, jamais à `CONTREDIT`.
- « Praticable » ne compte que s'il est postérieur à la validation (pour réintégrer) ou au signalement (pour contredire). Reconfirmer un problème déjà validé ne remet pas ce décompte à zéro.
- Un livreur suspendu ne compte plus ; un compte fermé compte toujours.
- Le même signalement renvoyé dans les 5 minutes n'est pas enregistré deux fois.
- La ligne de la route est verrouillée pendant le décompte.

### L'administration (`app/routes/administration.py`)

- Les sessions des administrateurs ont leur propre table et durent 12 heures, sans prolongation. Un jeton de livreur n'ouvre aucune route `/administration`, et l'inverse non plus.
- Les comptes repérés sont tous ceux qui ont au moins un signalement `CONTREDIT`, plus les comptes suspendus. La position du livreur n'est pas montrée, seulement la rue.
- Chaque suspension ou réactivation laisse une `DecisionCompte`, jamais supprimée. Le nom de l'administrateur y est recopié, car son compte peut être retiré ; le motif s'efface quand le livreur ferme son compte.
- Paramètres : l'API est plus stricte que la base (`seuilValidation` de 2 à 20, car RG3 veut plusieurs livreurs). Un nouveau seuil s'applique au prochain signalement reçu, sans relire les anciens. `ecartMaxMetres` parvient au téléphone avec la tournée en cours.
- **Comptes administrateurs** (`app/routes/administrateurs.py`) : le premier se crée par la commande, les suivants depuis la page web par un administrateur connecté. La personne invitée reçoit un code valable 24 heures et choisit elle-même son mot de passe ; `motDePasseHache` est vide en attendant. Tous ont les mêmes droits, et nul ne peut se retirer soi-même. `app/codes.py` sert aux codes des livreurs et des administrateurs.
- Un navigateur n'a accès à l'API que depuis `WEB_URL` (`http://localhost:5173` par défaut) et `MOBILE_WEB_URL` (`http://localhost:5174`, l'application du livreur essayée dans Chrome).
- Statistiques (`app/statistiques.py`) : quatre périodes, en jours ou en mois entiers. Un livreur est actif s'il a commencé une tournée ou envoyé un signalement. L'écart entre fin prévue et fin réelle est une médiane, calculée sur le dernier itinéraire ; `medianParArretMin` est ce qu'il faudrait ajouter à `dureeArretMin`.

### Ce qu'on sait de Valhalla

Mesuré à l'étape 2, version 3.9.3, carte du Togo.

- `exclude_locations` évite une rue aussi bien dans la matrice (`/sources_to_targets`) que dans l'itinéraire (`/route`). Un point n'exclut qu'un tronçon entre deux carrefours : pour écarter une rue entière, donner un point au milieu de chacun de ses tronçons.
- `valhalla/reglages.json` est nécessaire : il porte la limite d'exclusions de 50 à 1000 et celle des arrêts en voiture de 20 à 50, comme à moto (sinon, aucun calcul en voiture à partir de 20 colis). Après l'avoir changé : `docker compose restart`. Sans `allow_second_pass` la matrice renvoie des temps vides vers les points situés sur une voie privée.
- Destination sur une rue écartée : dans 85 % des cas, Valhalla y arrive quand même par le bout, sans le dire ; sinon il répond qu'aucun chemin n'existe. Le moteur regarde donc lui-même quelles rues desservent le point.
- Écarter une rue donne parfois un trajet un peu plus rapide, car Valhalla optimise un coût et pas seulement le temps. Ne pas supposer que le détour est toujours plus long.
- Embouteillages : comparer deux matrices, avec et sans les rues engorgées écartées.
- Rechargé et mesuré à l'étape 7 : 524 rues écartées sur 524 ont été évitées, et toutes les rues empruntées dans la zone sont dans notre table. Dans 4 % des cas, la matrice et l'itinéraire donnent des durées qui diffèrent de plus de 10 %.
- Les profils `auto` et `motorcycle` ont donné les mêmes trajets dans nos essais ; ce sont nos interdictions par engin qui font la différence.
- Temps de réponse : environ 2 s pour la matrice de 30 points, moins d'1 s pour le chemin, même avec 1000 exclusions. Limite : 50 points par calcul.
- Les identifiants de tronçon de Valhalla changent quand la carte est reconstruite : ne jamais les stocker. Le `way_id` d'OpenStreetMap, renvoyé par `/locate`, est l'identifiant à utiliser.

## Modèle

Chaque classe donne une table, sauf `MoteurOptimisation`, qui ne conserve rien. Identifiants en UUID, sauf `Parametres` (entier, une seule ligne).

- `Livreur` : numero, nom, email, telephone, motDePasseHache, engin, statutCompte, motifSuspension, consentementGPS, dateConsentement, versionConsentement, dateInscription, dateFermeture
- `Administrateur` : nom, email, motDePasseHache
- `Tournee` (livreur) : dateCreation, dateFin, statut, engin, distanceParcourueKm
- `PointLivraison` (tournée) : libelleRepere, quartier, latitude, longitude, priorite, urgence, distanceKm, rangPassage, acces, statut, ajouteLe
- `DecisionCompte` (livreur, administrateur) : nomAdministrateur, type, motif, priseLe
- `Itineraire` (tournée, 0 ou 1) : calculeLe, traceGeoJson, distanceKm, dureeMin, calculS
- `Route` : identifiantExterne, nomVoie, traceGeoJson, etat, interditeMoto, interditeVoiture
- `PlageEmbouteillage` (route) : jour, heureDebut, heureFin
- `Signalement` (livreur, route) : type, enginConcerne, latitude, longitude, horodatage, statut, valideLe
- `Parametres` : voir le tableau plus bas
- `CodeOtp` (livreur ou administrateur) : codeHache, creeLe, expireLe, utiliseLe, essais
- `SessionLivreur` (livreur) : jetonHache, expireLe, renouvellementHache, renouvellementExpireLe (les deux derniers pour Livra seulement)
- `SessionAdministrateur` (administrateur) : jetonHache, expireLe
- `EchecConnexion` : emailHache, horodatage
- `LieuRepere` : identifiantExterne, nom, nomRecherche (minuscules, sans accents), categorie, latitude, longitude

`CodeOtp`, `SessionLivreur`, `SessionAdministrateur`, `EchecConnexion`, `LieuRepere`, `DecisionCompte`, `Livreur.dateFermeture`, `PointLivraison.ajouteLe` (ordre de saisie, avant tout calcul), `PointLivraison.acces` (constaté par le dernier calcul) et `Signalement.valideLe` (reste rempli après `LEVE`) ont été ajoutés pendant la réalisation ; le cahier des charges n'en parle pas. Un compte fermé garde sa ligne, avec nom, email, téléphone et mot de passe vidés. Les champs propres à Livra viennent de la migration `9c41d7e05b2a`.

| Type | Valeurs |
|---|---|
| TypeEngin | MOTO, VOITURE |
| StatutCompte | ACTIF, SUSPENDU |
| StatutTournee | EN_PREPARATION, EN_COURS, ARCHIVEE |
| PrioriteColis | URGENT, NON_URGENT |
| StatutLivraison | A_LIVRER, LIVRE, CLIENT_ABSENT |
| AccesPoint | NORMAL, ROUTE_DEGRADEE, INACCESSIBLE |
| EtatRoute | PRATICABLE, DEGRADEE |
| TypeSignalement | ROUTE_DEGRADEE, EMBOUTEILLAGE, VOIE_INTERDITE, ROUTE_PRATICABLE |
| StatutSignalement | EN_ATTENTE, VALIDE, LEVE, CONTREDIT |
| JourSemaine | LUNDI à DIMANCHE |
| TypeDecision | SUSPENSION, REACTIVATION |

À garantir dans la base, pas seulement dans le code : email et téléphone uniques par livreur ; une seule tournée non archivée par livreur ; un seul itinéraire par tournée, remplacé à chaque recalcul ; `enginConcerne` obligatoire pour `VOIE_INTERDITE` ; aucune suppression de signalement (déclencheur). Chaque règle a son test de refus dans `api/tests/test_modeles.py` ; en ajouter un avec chaque nouvelle contrainte.

Alembic ne détecte pas un changement de valeurs dans une énumération ni de contrainte `CHECK` : écrire ces migrations à la main.

Paramètres modifiables par l'administrateur, à lire en base et jamais en dur :

| Paramètre | Départ | Sens |
|---|---|---|
| seuilValidation | 3 | livreurs différents pour valider un signalement |
| seuilReintegration | 2 | livreurs différents pour réintégrer une route (1 à 3) |
| facteurPenalite | 1,5 | multiplie la durée d'un trajet embouteillé |
| dureeArretMin | 5 | minutes par arrêt |
| ecartMaxMetres | 50 | écart au chemin, constaté trois fois de suite, avant recalcul |
| trancheHoraireMin | 60 | durée d'un créneau d'embouteillage (30, 60 ou 120) |
| penaliteMin | 0 | minutes ajoutées à un trajet embouteillé, après le facteur |
| tempsCalculMaxS | 15 | temps que Livra attend un calcul |
| seuilMethodeApprochee | 10 | montré par Livra, sans effet : le moteur n'a qu'une méthode |

`modifiePar` et `modifieLe` gardent l'auteur et la date du dernier changement.

## Règles métier à ne pas casser

**Calcul de la tournée**
- Tous les colis urgents d'abord, puis les autres. Dans chaque groupe, aller toujours au point atteint le plus vite depuis la position courante (RG2). Ne pas remplacer cette règle par une optimisation de la distance totale.
- Exclure les routes dégradées et les voies interdites à l'engin du livreur, et seulement à cet engin (RG7).
- Un embouteillage probable est une pénalité de temps, pas une exclusion : comparer la traversée au détour et garder le plus rapide (RG6).
- Exemple à garder en test : A est à 6 min, mais 9 min avec l'embouteillage et 10 par le détour ; B est à 8 min. On va d'abord en B.
- Point desservi seulement par une route dégradée : proposé avec un avertissement. Seulement par une voie interdite à l'engin : signalé inaccessible.
- Service cartographique en panne : la tournée reste enregistrée et le livreur est averti.
- Recalcul si un point est ajouté ou retiré, ou si le livreur s'écarte du chemin. Marquer une livraison ne change pas l'ordre.
- La tournée est archivée quand toutes ses livraisons sont marquées.

**Signalements**
- On compte des livreurs différents, pas des signalements. La validation est automatique ; aucun écran ne permet de valider à la main.
- Rien n'expire avec le temps (RG5) : un signalement change de statut et reste en base.
- `LEVE` : la route a été réparée après validation, ses auteurs avaient raison. `CONTREDIT` : avant toute validation, `seuilValidation` livreurs ont déclaré la route praticable. Seuls les `CONTREDIT` font repérer un compte.
- La suspension d'un compte est toujours décidée par un administrateur, avec un motif.

**Hors connexion (RG9)**
- La tournée tracée reste utilisable. Les statuts « livré » et « client absent » attendent le retour du réseau.
- Ni recalcul ni signalement sans réseau ; les signalements ne sont pas mis en attente.

**Accès et données personnelles (loi togolaise n° 2019-014)**
- Vérifier à chaque requête que le compte est `ACTIF`.
- Sans consentement à la géolocalisation : ni calcul, ni guidage, ni signalement. Le consentement peut être retiré.
- La position n'est envoyée au serveur que pour un calcul ou un signalement. Pas de suivi en continu.
- Fermeture d'un compte : effacer nom, email, lieux et trajets ; garder les signalements et les chiffres des tournées, sans lien avec l'identité.
- Un compte administrateur ne se crée par aucune route publique : il faut la commande, ou un administrateur déjà connecté.
- Ne jamais écrire dans les journaux un mot de passe, un jeton ou une position. Dans la version publiée du mobile, `debugPrint` est muet, car la carte y écrit l'adresse des tuiles manquées.

## Hors périmètre V1

Ne pas ajouter : accès pour clients, commerçants ou entreprises ; autre ville que Lomé ; iOS ; créneaux horaires de livraison ; paiement ; guidage vocal ; vérification manuelle des signalements ; signalement de bugs dans l'application.

## Écrans

- **Mobile** : connexion et inscription, accueil, ma tournée, navigation, signalement (par-dessus la carte, quatre choix), historique. Viser des téléphones d'entrée de gamme, peu de saisie et peu de données mobiles.
- **Web** : une seule page après connexion, quatre rubriques : statistiques, comptes repérés, paramètres, administrateurs (la quatrième manque au cahier des charges, décidé avec l'utilisateur).

## Style

Le même pour le web et le mobile, choisi par l'utilisateur. Pas encore de nom ni de logo : ne rien inventer.

- Fond gris clair, cartes blanches très arrondies sans ombre, pastilles pour les menus et les choix, gros chiffres, police Urbanist.
- Vert `#138250` (foncé `#0E6A41`, moyen `#4D9F78`, pâle `#E2F1EA`), page `#F2F2F2`, encre `#16191B`, texte discret `#63686B`, alerte `#C2410C`. Les couleurs du web sont des variables au début de `web/src/styles.css`.
- Animations courtes et utiles, coupées si le système demande moins de mouvement. L'orange est réservé à ce qui est contredit, suspendu ou retiré, toujours avec un mot.

## Conventions de code

- Vocabulaire métier en français, avec les noms du modèle ci-dessus (`Tournee`, `PointLivraison`), sans accents dans les identifiants. Textes affichés en français.
- `snake_case` en Python et en base ; `camelCase` en Dart, en TypeScript et dans le JSON de l'API, sauf sous `/v1`, qui est en `snake_case` avec des codes en minuscules.
- Dates stockées en UTC avec fuseau (Lomé est à UTC+0 toute l'année).
- **API, organisation** : `main.py` assemble l'application ; `app/routes/` contient un fichier par domaine, `app/base.py` la session (`SessionBase`), `app/modeles.py` les tables, `app/enumerations.py` les types et statuts, `app/configuration.py` les réglages. Dans les tests, utiliser les fixtures `client` et `session`, annulées après chaque test, et `inscrire()`, qui crée un livreur connecté. Valhalla y est remplacé par un faux (`test_carte.py`) ; `test_carte_reelle.py` parle au vrai et s'ignore s'il est éteint.
- **API, erreurs** : lever `ErreurApi(statut, code, message)`. Toute erreur sort sous la forme `{code, message, champs}`, en français (`app/erreurs.py`).
- **API, accès** : toute route demande `LivreurConnecte` (`app/securite.py`), qui refuse aussi un compte suspendu, ou `LivreurLocalise` si elle reçoit la position du livreur : elle exige en plus le consentement. Les routes d'administration demandent `AdministrateurConnecte`. Une route volontairement ouverte s'ajoute à `ROUTES_OUVERTES` dans `api/tests/test_comptes.py`, sinon un test échoue. Le jeton est une valeur aléatoire dont seule l'empreinte est en base, valable 30 jours et prolongée à l'usage.
- **API, données d'un livreur** : filtrer toujours sur `livreur_id` ; ce qui est à un autre répond 404, comme s'il n'existait pas. Toute modification d'une tournée passe par `_tournee_du_livreur(..., modifier=True)`, qui la verrouille.
- **API, positions** : couples `(latitude, longitude)` partout dans le code, `[longitude, latitude]` seulement dans le GeoJSON. Une position reçue passe dans le corps d'un POST, jamais dans l'adresse. Deux exceptions imposées par Livra, `/v1/lieux` et `/v1/rues/proches` : le filtre `SansParametres` (`main.py`) retire du journal tout ce qui suit le « ? ».
- **API, journal** : une erreur de la base n'y laisse que son type et son emplacement (`hide_parameters`, `erreur_de_la_base`), car le message de PostgreSQL cite la valeur refusée. Ne jamais y noter le message d'une erreur de la base ou de Valhalla.
- **API, limites d'essais** : appeler `verrouiller_email` avant de compter, sinon des demandes simultanées contournent la limite.
- **API, données échangées** : hériter de `Schema` (`app/schemas.py`), qui produit le camelCase et refuse les champs inconnus, ou de `SchemaV1` (`app/v1/schemas.py`) pour Livra ; `Texte` pour tout texte saisi. Décrire les erreurs d'une route avec `responses=reponses_erreur(...)`.
- **API, tests de Livra** : `tests/outils.py` fournit `Livra` (un livreur connecté à `/v1`), `CarteAVolDOiseau` et `ajouter_route` ; la fixture `ouvrir` crée d'autres livreurs.
- **API** : types partout, schémas Pydantic en entrée et en sortie. La logique du moteur et de la validation reste dans des fonctions testables sans HTTP.
- **Web** : `erasableSyntaxOnly` interdit les `enum` TypeScript, utiliser des unions de chaînes ; `verbatimModuleSyntax` impose `import type`.
- **Web, organisation** : `src/api.ts` est le seul contact avec l'API (types, jeton gardé dans l'onglet), `src/outils.ts` les hooks (`useDonnees`, `useEnvoi`), `src/composants.tsx` les pièces communes, puis un fichier par rubrique. Pas de routeur ni de bibliothèque de graphiques. Les tests remplacent l'API par `src/tests/faux-serveur.ts`.
- **Mobile** : les widgets Material viennent de `package:material_ui/material_ui.dart`, pas de `package:flutter/material.dart`.
- **Mobile, organisation** : `lib/api.dart` est le seul contact avec l'API (erreurs `ErreurApi` en français), `lib/compte.dart` le livreur connecté (`Compte.de(context)`), `lib/coffre.dart` le stockage sécurisé (jeton et profil), `lib/tournee.dart` la tournée en cours, la recherche de lieux et le calcul (`Tournees.de(context)`), `lib/position.dart` l'autorisation et la lecture du GPS, `lib/guidage.dart` les calculs de la navigation, sans écran (`Avancee`, `Ecart`, `Compteur`), `lib/signalement.dart` la rue touchée et l'envoi d'un signalement (`Signalisation`), `lib/ecrans/donnees.dart` ce que le livreur lit sur ses données (d'accord avec `docs/donnees_personnelles.md`), `lib/formulaire.dart` les formulaires (`Envoi`, `Champ`, `PageFormulaire`), `lib/theme.dart` la palette, `lib/composants.dart` les pièces communes, `lib/carte.dart` le fond de carte (`CarteLome`), puis un fichier par écran dans `lib/ecrans/`. Navigation par `Navigator` et état par `ValueNotifier`, sans autre paquet. Préférer les paquets qui marchent aussi sur iOS.
- **Mobile, compte** : `main.dart` choisit le premier écran (connexion, compte suspendu ou accueil) et y ramène seul à chaque changement : ne pas fermer d'écran soi-même après une connexion, une déconnexion ou une suspension. Sans réseau, l'application s'ouvre avec le profil gardé dans le téléphone.
- **Mobile, position** : l'accord n'est envoyé à l'API que si Android autorise aussi la position. Un refus d'Android laisse l'interrupteur éteint. `lirePosition()` lève `ErreurPosition`, avec un message par panne ; une position approximative est refusée. Si le livreur écarte la fenêtre « précision de la position » de Google ou tarde à y répondre, on lit le GPS du téléphone sans passer par Google, et on s'en souvient. `SuiviPosition` suit le livreur pendant la navigation (une position tous les 10 m) et s'arrête dès que l'écran n'est plus visible : jamais de lecture en arrière-plan.
- **Mobile, saisie d'une tournée** : la tournée s'ouvre côté API au premier colis ajouté. Un colis modifié garde sa place à l'écran jusqu'au prochain calcul. Pour changer l'endroit d'un colis, on le retire et on le rajoute. Rien de flottant ne doit cacher le bouton du bas.
- **Mobile, navigation** (`lib/ecrans/navigation.dart`) : le recalcul automatique ne part que d'ici, quand la liste n'est pas ouverte par-dessus. Après un calcul réussi, 20 s avant un autre pour écart ; après un échec, une minute. Une position plus floue que `ecartMaxMetres` ne prouve pas un écart, ni la marche entre la rue et la porte du client. L'écran reste allumé (`wakelock_plus`). L'agrandissement des textes y est plafonné à 1,3, pour garder la carte visible.
- **Mobile, marquage** : il s'annule par le message affiché, ou depuis la liste (« Remettre à livrer »), sauf le dernier colis, qui demande une confirmation.
- **Mobile, hors connexion** (`lib/attente.dart`, `Tournees`) : un marquage s'écrit d'abord dans le téléphone, puis part ; `enCours` est ce que le serveur a dit, plus les marquages en attente. Les envois passent un par un, dans l'ordre, et avant tout autre changement ou calcul. Un marquage ne quitte la file que si le serveur l'a reçu ou refusé pour de bon (`ErreurApi.definitive`). `Api.horsLigne` change à chaque demande ; tant qu'il est vrai, un essai part toutes les 15 s, jamais en arrière-plan. La tournée gardée est chiffrée et s'efface à la déconnexion ; les marquages restent, sans nom ni position.
- **Mobile, historique** : on y lit l'heure de fin, pas une durée. La base ne connaît que l'ouverture de la tournée, qui se prépare parfois la veille.
- **Mobile, signalement** : il s'ouvre par-dessus la navigation. Pendant ce temps, la carte ne suit plus le livreur et aucun recalcul automatique ne part. La position envoyée est celle du livreur, pas celle du doigt. Sans réseau, rien n'est mis en attente. Quand le signalement est validé, la carte montre aussitôt la route écartée, mais le chemin ne change que si le livreur touche « Recalculer » (RG8).
- **Mobile, tests** : `test/outils.dart` fournit `FauxServeur`, `FauxGps`, `demarrerConnecte()` et `toucher()`. `CarteLome.fabriquerTuiles` y remplace les tuiles d'Internet.
- **Mobile, adresse de l'API** : trouvée seule pendant les essais ; sinon `--dart-define=API_URL=...`, obligatoire et en `https` pour une version publiée.
- **Mobile, signature** : la clé et `key.properties` sont hors du dépôt, sur le PC de l'utilisateur (`mobile/README.md`). Ne jamais afficher ni commiter leur contenu. Sans elles, l'APK sort non signé : ne pas revenir à la clé d'essai.
- **Numéro de version** : le même dans `api/main.py`, `web/package.json`, `mobile/pubspec.yaml` et `lib/carte.dart`.
- **Mobile, fond de carte** : `tile.openstreetmap.org`, changeable par `CARTE_URL`. Ses règles interdisent de télécharger la carte à l'avance ou de proposer une carte hors connexion : seules les zones déjà regardées restent en cache, 7 jours et 100 Mo au plus. La mention « © OpenStreetMap » doit rester visible.
- **Mobile, nom** : « Livraisons » est provisoire (`nomApplication` dans `lib/main.dart`, `AndroidManifest.xml`, `web/`). L'identifiant `com.tcc2320.mobile` est à fixer avant toute publication.
- Tests obligatoires pour le moteur d'optimisation et la validation des signalements.
- Secrets dans `api/.env`, jamais commité ; tenir à jour `api/.env.example`.

## Git

Deux branches, une seule personne.

- `main` : branche principale, toujours fonctionnelle. Aucun commit direct.
- `develop` : tout le développement se fait ici.
- Quand un lot est terminé et vérifié, on fusionne `develop` dans `main` :

```powershell
git switch main
git merge --no-ff develop
git switch develop
```

Commiter sur `develop` à chaque fonctionnalité finie et testée et à chaque bug corrigé, sans attendre la fin de l'étape. Fusionner dans `main`, pousser et poser un tag seulement si c'est demandé. La V1 terminée portera le tag `v1.0.0`.

Commits en français, un sujet par commit, au format `type(portée): description` :

- types : `feat`, `fix`, `refactor`, `test`, `docs`, `chore`
- portées : `api`, `mobile`, `web` ; aucune portée si le commit touche tout le projet
- description à l'infinitif, en minuscules, sans point final, 72 caractères au plus

```
feat(api): ajouter l'inscription du livreur
fix(mobile): conserver la tournée tracée hors connexion
test(api): couvrir le choix entre embouteillage et détour
```
