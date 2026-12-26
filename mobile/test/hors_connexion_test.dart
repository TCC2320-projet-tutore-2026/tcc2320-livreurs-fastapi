import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:geolocator_platform_interface/geolocator_platform_interface.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile/api.dart';
import 'package:mobile/tournee.dart';

import 'outils.dart';

void main() {
  late FauxServeur serveur;
  late FauxGps gps;

  setUpAll(chargerPolices);
  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    serveur = FauxServeur()
      ..endroits.addAll({
        'A': (6.137, 1.222),
        'B': (6.147, 1.222),
        'C': (6.147, 1.232),
      });
    GeolocatorPlatform.instance = gps = FauxGps(LocationPermission.whileInUse);
  });

  int demandes(String fin) =>
      serveur.demandes.where((d) => d.endsWith(fin)).length;
  Iterable<(String, String)> marquages() =>
      serveur.marquages.map((m) => (m.$1, m.$2));

  Future<void> demarrerRoute(
    WidgetTester tester, [
    List<String> noms = const ['A', 'B', 'C'],
  ]) async {
    regler(tester);
    await demarrerConnecte(tester, serveur);
    serveur.preparerTournee(noms);
    await demarrer(tester, serveur);
    await toucher(tester, 'Continuer');
    await toucher(tester, 'Calculer ma tournée');
    await toucher(tester, 'Démarrer');
  }

  Future<void> aller(WidgetTester tester, double latitude, double longitude) {
    gps.aller(latitude, longitude, apres: const Duration(minutes: 1));
    return tester.pumpAndSettle();
  }

  FilledButton signaler(WidgetTester tester) => tester.widget(
    find.ancestor(
      of: find.text('Signaler'),
      matching: find.byWidgetPredicate((w) => w is FilledButton),
    ),
  );

  testWidgets('en mode avion, tout arrive au serveur plus tard', (
    tester,
  ) async {
    await demarrerRoute(tester);
    expect(signaler(tester).onPressed, isNotNull);
    serveur.enPanne = true;
    await aller(tester, 6.137, 1.222);
    await toucher(tester, 'Livré');
    expect(find.text('A : livré.'), findsOneWidget);
    expect(find.text('Hors connexion, 1 livraison à envoyer'), findsOneWidget);
    expect(find.text('B'), findsOneWidget);
    expect(signaler(tester).onPressed, isNull);

    // Fermée, puis rouverte sans réseau : le tracé est toujours là.
    await demarrer(tester, serveur);
    expect(find.text('Hors connexion, 1 livraison à envoyer'), findsOneWidget);
    expect(find.text('Tournée en cours'), findsOneWidget);
    await toucher(tester, 'Continuer');
    expect(find.text('Route écartée'), findsOneWidget);
    expect(find.text('Reste 2 colis, 2,6 km', findRichText: true), findsOne);
    final traits = tester.widget<PolylineLayer>(find.byType(PolylineLayer));
    expect(traits.polylines, hasLength(3));

    await aller(tester, 6.147, 1.222);
    await toucher(tester, 'Absent');
    await aller(tester, 6.147, 1.232);
    await toucher(tester, 'Livré');
    await toucher(tester, 'Terminer');
    expect(find.text('Tournée terminée'), findsOneWidget);
    expect(find.textContaining('Gardée dans votre téléphone'), findsOneWidget);

    await demarrer(tester, serveur);
    expect(find.text('Tournée terminée'), findsOneWidget);
    expect(find.text('Hors connexion, 3 livraisons à envoyer'), findsOneWidget);
    await toucher(tester, 'Envoyer maintenant');
    expect(find.text('Tournée terminée'), findsOneWidget);
    expect(serveur.marquages, isEmpty);
    expect(serveur.distanceRecue, isNull);

    serveur.enPanne = false;
    await attendreEssai(tester);
    expect(marquages(), [
      ('A', 'LIVRE'),
      ('B', 'CLIENT_ABSENT'),
      ('C', 'LIVRE'),
    ]);
    // L'heure du geste, pas celle de l'envoi.
    final heures = [for (final m in serveur.marquages) m.$3];
    expect(heures, [...heures]..sort());
    expect(serveur.tournee!['statut'], 'ARCHIVEE');
    expect(serveur.distanceRecue, closeTo(3.32, 0.03));
    expect(find.text('Nouvelle tournée'), findsOneWidget);
    expect(find.textContaining('Hors connexion'), findsNothing);

    // Rien ne repart une deuxième fois.
    final envois = demandes('/statut');
    await demarrer(tester, serveur);
    await attendreEssai(tester);
    expect(demandes('/statut'), envois);
    expect(demandes('/distance'), 1);
  });

  testWidgets('une réponse perdue ne crée pas de doublon', (tester) async {
    await demarrerRoute(tester);
    serveur.reponsePerdue = true;
    await toucher(tester, 'Livré');
    expect(find.text('B'), findsOneWidget);
    await attendreEssai(tester);
    expect(find.textContaining('Hors connexion'), findsNothing);
    expect(marquages(), [('A', 'LIVRE')]);
    expect(demandes('/statut'), 2);
  });

  testWidgets('un marquage annulé sans réseau part dans l’ordre', (
    tester,
  ) async {
    await demarrerRoute(tester);
    serveur.enPanne = true;
    await toucher(tester, 'Livré');
    await toucher(tester, 'Annuler');
    expect(find.text('A'), findsOneWidget);
    serveur.enPanne = false;
    final tuiles = SansTuiles.demandees;
    await attendreEssai(tester);
    // La carte comble ses trous.
    expect(SansTuiles.demandees, greaterThan(tuiles));
    expect(marquages(), [('A', 'LIVRE'), ('A', 'A_LIVRER')]);
    expect(find.text('A'), findsOneWidget);
  });

  testWidgets('un écart sans réseau se recalcule une fois, au retour', (
    tester,
  ) async {
    await demarrerRoute(tester);
    serveur.enPanne = true;
    await toucher(tester, 'Livré');
    for (var i = 1; i <= 5; i++) {
      await aller(tester, 6.137 - i * 0.002, 1.215);
    }
    expect(demandes('/calcul'), 1);
    expect(find.textContaining('Vous avez quitté le chemin'), findsOneWidget);

    serveur.enPanne = false;
    await attendreEssai(tester);
    expect(demandes('/calcul'), 2);
    // Le serveur apprend la livraison avant de calculer.
    expect(
      serveur.demandes.lastIndexWhere((d) => d.endsWith('/statut')),
      lessThan(serveur.demandes.lastIndexWhere((d) => d.endsWith('/calcul'))),
    );
    expect(find.text('B'), findsOneWidget);
  });

  testWidgets('sans réseau, le calcul attend', (tester) async {
    await demarrerRoute(tester);
    await tester.tap(find.byTooltip('Tous les colis'));
    await tester.pumpAndSettle();
    await toucher(tester, 'Retour à la carte');
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    serveur.enPanne = true;
    await toucher(tester, 'Calculer à nouveau');
    expect(find.text('Hors connexion'), findsOneWidget);
    expect(demandes('/calcul'), 2);
    await toucher(tester, 'Calculer à nouveau');
    expect(demandes('/calcul'), 2);
    serveur.enPanne = false;
    await attendreEssai(tester);
    expect(find.text('Hors connexion'), findsNothing);
    await toucher(tester, 'Calculer à nouveau');
    expect(demandes('/calcul'), 3);
  });

  testWidgets('un marquage refusé remonte, et la tournée est relue', (
    tester,
  ) async {
    await demarrerRoute(tester);
    // Retiré depuis un autre téléphone.
    serveur.points.removeWhere((p) => p['libelleRepere'] == 'A');
    final tournees = tester
        .widget<FournisseurTournees>(find.byType(FournisseurTournees))
        .notifier!;
    await expectLater(
      tournees.marquer(tournees.enCours!.prochain!, StatutLivraison.livre),
      throwsA(isA<ErreurApi>().having((e) => e.statut, 'statut', 404)),
    );
    // La tournée a changé : l'ordre se refait sans ce colis.
    await tester.pumpAndSettle();
    expect(find.text('L’ordre de passage est à jour.'), findsOneWidget);
    expect(find.text('B'), findsOneWidget);
    expect(find.textContaining('à envoyer'), findsNothing);
  });

  testWidgets('un Wi-Fi à péage ne fait rien perdre', (tester) async {
    await demarrerRoute(tester, ['A']);
    await aller(tester, 6.137, 1.222);
    serveur.portail = true;
    await toucher(tester, 'Livré');
    await toucher(tester, 'Terminer');
    expect(find.text('Tournée terminée'), findsOneWidget);
    await demarrer(tester, serveur);
    expect(serveur.marquages, isEmpty);
    serveur.portail = false;
    await tester.pump(const Duration(seconds: 61));
    await tester.pumpAndSettle();
    expect(marquages(), [('A', 'LIVRE')]);
    expect(serveur.distanceRecue, closeTo(1.1, 0.02));
  });

  testWidgets('la déconnexion efface la tournée, pas les marquages', (
    tester,
  ) async {
    await demarrerRoute(tester);
    serveur.enPanne = true;
    await toucher(tester, 'Livré');
    final compte = await demarrer(tester, serveur);
    await compte.deconnecter();
    await tester.pumpAndSettle();
    const coffre = FlutterSecureStorage();
    expect(await coffre.read(key: 'tournee'), isNull);
    expect(await coffre.read(key: 'marques'), isNot(contains('1.222')));

    serveur.enPanne = false;
    await tester.pump(const Duration(minutes: 2));
    expect(serveur.marquages, isEmpty);
    await compte.connecter('kossi@exemple.tg', 'mot-de-passe');
    await tester.pumpAndSettle();
    expect(marquages(), [('A', 'LIVRE')]);
    expect(find.text('Tournée en cours'), findsOneWidget);
  });

  testWidgets('sans session, la tournée gardée s’efface à l’ouverture', (
    tester,
  ) async {
    await demarrerRoute(tester);
    const coffre = FlutterSecureStorage();
    expect(await coffre.read(key: 'tournee'), isNotNull);
    await coffre.delete(key: 'jeton');
    await demarrer(tester, serveur);
    expect(find.text('Se connecter'), findsOneWidget);
    expect(await coffre.read(key: 'tournee'), isNull);
  });

  testWidgets('aucun essai quand l’application n’est plus à l’écran', (
    tester,
  ) async {
    await demarrerRoute(tester);
    serveur.enPanne = true;
    await toucher(tester, 'Livré');
    for (final etat in [
      AppLifecycleState.inactive,
      AppLifecycleState.hidden,
      AppLifecycleState.paused,
    ]) {
      tester.binding.handleAppLifecycleStateChanged(etat);
    }
    final avant = serveur.demandes.length;
    await tester.pump(const Duration(minutes: 5));
    expect(serveur.demandes, hasLength(avant));
    serveur.enPanne = false;
    for (final etat in [
      AppLifecycleState.hidden,
      AppLifecycleState.inactive,
      AppLifecycleState.resumed,
    ]) {
      tester.binding.handleAppLifecycleStateChanged(etat);
    }
    await tester.pumpAndSettle();
    expect(marquages(), [('A', 'LIVRE')]);
  });

  testWidgets('la tournée gardée se relit à l’identique', (tester) async {
    await demarrerRoute(tester);
    final recue = Tournee.lire(serveur.tournee);
    final relue = Tournee.lire(recue.versJson());
    expect(relue.versJson(), recue.versJson());
    expect(relue.prochain!.libelle, 'A');
    expect(relue.etapeVers(relue.prochain!)!.ligne, hasLength(2));
    expect(relue.routesEcartees, hasLength(1));
    expect(relue.ecartMaxM, 50);
  });

  test('seul un vrai refus de notre serveur est définitif', () {
    expect(const ErreurApi('x', '', statut: 409).definitive, isTrue);
    expect(const ErreurApi('x', '', statut: 401).definitive, isFalse);
    expect(const ErreurApi('x', '', statut: 503).definitive, isFalse);
    expect(const ErreurApi('hors_connexion', '').definitive, isFalse);
    expect(
      const ErreurApi('reponse_illisible', '', statut: 404).definitive,
      isFalse,
    );
  });
}
