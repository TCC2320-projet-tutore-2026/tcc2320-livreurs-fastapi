import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'compte.dart';
import 'ecrans/accueil.dart';
import 'ecrans/connexion.dart';
import 'ecrans/suspendu.dart';
import 'theme.dart';
import 'tournee.dart';

/// Nom provisoire. À changer aussi dans `AndroidManifest.xml` et `web/`.
const nomApplication = 'Livraisons';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  LicenseRegistry.addLicense(() async* {
    final texte = await rootBundle.loadString('fonts/OFL.txt');
    yield LicenseEntryWithLineBreaks(['Urbanist'], texte);
  });
  final compte = Compte(Api());
  await compte.demarrer();
  runApp(Application(compte: compte));
}

class Application extends StatefulWidget {
  const Application({super.key, required this.compte});

  final Compte compte;

  @override
  State<Application> createState() => _ApplicationState();
}

enum _Etat { deconnecte, suspendu, connecte }

class _ApplicationState extends State<Application> {
  final _navigateur = GlobalKey<NavigatorState>();
  late final _tournees = Tournees(widget.compte.api);
  late _Etat _etat = _lireEtat();

  @override
  void initState() {
    super.initState();
    widget.compte.addListener(_suivre);
    // Sans réseau, le profil gardé dans le téléphone suffit pour commencer.
    widget.compte.actualiser().catchError(
      (_) {},
      test: (erreur) => erreur is ErreurApi,
    );
  }

  @override
  void dispose() {
    widget.compte.removeListener(_suivre);
    _tournees.dispose();
    super.dispose();
  }

  _Etat _lireEtat() => switch (widget.compte) {
    Compte(profil: null) => _Etat.deconnecte,
    Compte(suspension: _?) => _Etat.suspendu,
    _ => _Etat.connecte,
  };

  /// Connexion, sortie ou suspension : on repart du premier écran.
  void _suivre() {
    final etat = _lireEtat();
    if (etat == _etat) return;
    if (etat == _Etat.deconnecte) _tournees.oublier();
    setState(() => _etat = etat);
    _navigateur.currentState?.popUntil((route) => route.isFirst);
  }

  @override
  Widget build(BuildContext context) => FournisseurCompte(
    compte: widget.compte,
    child: FournisseurTournees(
      tournees: _tournees,
      child: MaterialApp(
        title: nomApplication,
        navigatorKey: _navigateur,
        debugShowCheckedModeBanner: false,
        theme: construireTheme(),
        locale: const Locale('fr'),
        supportedLocales: const [Locale('fr')],
        localizationsDelegates: GlobalMaterialLocalizations.delegates,
        builder: (_, enfant) =>
            AnnotatedRegion(value: barreEtat, child: enfant!),
        home: switch (_etat) {
          _Etat.deconnecte => const EcranConnexion(),
          _Etat.suspendu => const EcranSuspendu(),
          _Etat.connecte => const EcranAccueil(),
        },
      ),
    ),
  );
}
