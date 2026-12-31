# API

Prérequis : Python 3.12 ou plus récent, et PostgreSQL 18.

Première fois :

1. Créer deux bases PostgreSQL : `tcc2320` pour le développement et `tcc2320_test` pour les tests.
2. Copier `.env.example` en `.env` et y mettre son mot de passe PostgreSQL et le compte Gmail du projet.
3. Installer et créer les tables :

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
```

4. Télécharger la carte et lancer Valhalla (voir `valhalla/README.md`), puis charger les rues et les lieux de Lomé, en 20 secondes environ :

```powershell
python -m app.chargement
```

À relancer quand la carte est mise à jour : les signalements ne sont pas perdus.

5. Créer le premier compte administrateur. Les suivants s'ajoutent depuis la page web :

```powershell
python -m app.administrateur
```

Démarrer :

```powershell
.venv\Scripts\Activate.ps1
fastapi dev main.py
```

L'API tourne sur http://127.0.0.1:8000 et sa documentation sur http://127.0.0.1:8000/docs. http://127.0.0.1:8000/sante dit si elle joint bien la base.

L'application du livreur (Livra) utilise les adresses `/v1` de cette même API. Pour la lancer : [documentation technique](../docs/documentation_technique.md#étape-5-lapplication-du-livreur-livra).

Montrer l'application avec des données inventées (huit livreurs, leurs tournées et leurs signalements) :

```powershell
python -m app.demonstration          # --neuve pour repartir de zéro
```

La commande crée une base à part, `tcc2320_demo`, affiche les comptes à utiliser, puis lance l'API à la place de `fastapi dev`. La base `tcc2320` n'est pas touchée. L'embouteillage en cours et la semaine de statistiques dépendent du jour de préparation : utiliser `--neuve` avant une présentation.

Après avoir récupéré de nouvelles migrations :

```powershell
alembic upgrade head
```

Après avoir changé un modèle, créer la migration, la relire, puis l'appliquer :

```powershell
alembic revision --autogenerate -m "ajouter la table livreur"
alembic upgrade head
```

Sauvegarder la base (le mot de passe PostgreSQL est demandé) :

```powershell
& "C:\Program Files\PostgreSQL\18\bin\pg_dump.exe" -U postgres -Fc -f tcc2320.dump tcc2320
```

La restaurer dans une base neuve, sans toucher à l'actuelle, puis mettre son nom dans `.env` :

```powershell
& "C:\Program Files\PostgreSQL\18\bin\createdb.exe" -U postgres tcc2320_restauree
& "C:\Program Files\PostgreSQL\18\bin\pg_restore.exe" -U postgres --exit-on-error -d tcc2320_restauree tcc2320.dump
```

Ce fichier contient les emails, les téléphones et les positions des livreurs : ne jamais l'envoyer ni le commiter. Faire une sauvegarde avant chaque `alembic upgrade head` sur une base qui sert.

Lancer les tests (ils n'utilisent que la base `tcc2320_test`) :

```powershell
pytest
```
