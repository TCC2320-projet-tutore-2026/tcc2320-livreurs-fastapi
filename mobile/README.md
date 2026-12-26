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
