# Mobile

Prérequis : Flutter 3.50.

Pour Android, si Flutter n'arrive pas à installer le NDK tout seul (750 Mo) :

```powershell
& "$env:LOCALAPPDATA\Android\Sdk\cmdline-tools\latest\bin\android.exe" sdk install ndk/28.2.13676358 platforms/android-36
```

Première fois :

```powershell
flutter pub get
```

Démarrer sur Android (téléphone branché ou émulateur lancé) :

```powershell
flutter run
```

Démarrer dans le navigateur :

```powershell
flutter run -d chrome --web-port 5174
```

Garder ce port : l'API refuse les autres. Pour voir l'application comme sur un téléphone, `F12` puis `Ctrl + Maj + M` dans Chrome.

L'API doit tourner à côté (voir `api/README.md`).

Si plusieurs appareils sont connectés, `flutter devices` donne leur identifiant, puis `flutter run -d <identifiant>`.

## Construire la version publiée

Il faut la clé de signature : `livraisons.jks` et `key.properties`, gardés hors du dépôt. Copier `key.properties` dans `mobile/android/` et y corriger `storeFile` si la clé a changé de dossier. Git ignore ces deux fichiers.

```powershell
flutter build apk --release --dart-define=API_URL=https://adresse-de-l-api
```

L'APK est dans `build/app/outputs/flutter-apk/app-release.apk`. L'adresse de l'API est obligatoire et commence par `https`. Il pèse 53 Mo, car il convient à tous les téléphones ; `--split-per-abi` en donne un par type de téléphone, d'environ 20 Mo.

- **Ne jamais perdre la clé ni son mot de passe** : Android refuse une mise à jour signée avec une autre clé.
- Sans la clé, l'APK sort non signé et ne s'installe pas.
- À chaque nouvelle version, augmenter les deux nombres de `version` dans `pubspec.yaml` (`1.0.0+1`, puis `1.0.1+2`), et le numéro dans `lib/carte.dart`. Changer aussi `api/main.py` et `web/package.json`.
