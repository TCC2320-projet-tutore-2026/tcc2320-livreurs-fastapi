import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'ecrans/accueil.dart';
import 'theme.dart';

/// Nom provisoire. À changer aussi dans `AndroidManifest.xml` et `web/`.
const nomApplication = 'Livraisons';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  LicenseRegistry.addLicense(() async* {
    final texte = await rootBundle.loadString('fonts/OFL.txt');
    yield LicenseEntryWithLineBreaks(['Urbanist'], texte);
  });
  final api = Api();
  await api.demarrer();
  runApp(Application(api: api));
}

class Application extends StatelessWidget {
  const Application({super.key, required this.api});

  final Api api;

  @override
  Widget build(BuildContext context) => FournisseurApi(
    api: api,
    child: MaterialApp(
      title: nomApplication,
      debugShowCheckedModeBanner: false,
      theme: construireTheme(),
      locale: const Locale('fr'),
      supportedLocales: const [Locale('fr')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      builder: (_, enfant) => AnnotatedRegion(value: barreEtat, child: enfant!),
      home: const EcranAccueil(),
    ),
  );
}
