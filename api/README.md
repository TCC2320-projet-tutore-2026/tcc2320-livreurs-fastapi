# API

Prérequis : Python 3.14 et PostgreSQL 18.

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

Démarrer :

```powershell
.venv\Scripts\Activate.ps1
fastapi dev main.py
```

L'API tourne sur http://127.0.0.1:8000 et sa documentation sur http://127.0.0.1:8000/docs. http://127.0.0.1:8000/sante dit si elle joint bien la base.

Après avoir récupéré de nouvelles migrations :

```powershell
alembic upgrade head
```

Après avoir changé un modèle, créer la migration, la relire, puis l'appliquer :

```powershell
alembic revision --autogenerate -m "ajouter la table livreur"
alembic upgrade head
```

Lancer les tests (ils n'utilisent que la base `tcc2320_test`) :

```powershell
pytest
```
