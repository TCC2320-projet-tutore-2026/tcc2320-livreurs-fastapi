import 'dart:async';

import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:geolocator_platform_interface/geolocator_platform_interface.dart';
import 'package:material_ui/material_ui.dart';

import 'outils.dart';

void main() {
  late FauxServeur serveur;
  late FauxGps gps;

  setUpAll(chargerPolices);
  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    // Le livreur part de (6.137, 1.212). A est à 1,1 km à l'est, B à 1,1 km au
    // nord de A, C à 1,1 km à l'est de B.
    serveur = FauxServeur()
      ..endroits.addAll({
        'A': (6.137, 1.222),
        'B': (6.147, 1.222),
        'C': (6.147, 1.232),
      });
    GeolocatorPlatform.instance = gps = FauxGps(LocationPermission.whileInUse);
  });

  int calculs() => serveur.demandes.where((d) => d.endsWith('/calcul')).length;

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

  Future<void> aller(
    WidgetTester tester,
    double latitude,
    double longitude, {
    Duration apres = const Duration(seconds: 60),
    double precision = 8,
  }) async {
    gps.aller(latitude, longitude, apres: apres, precision: precision);
    await tester.pumpAndSettle();
  }

  Finder pastille(String numero) => find.descendant(
    of: find.byType(MarkerLayer),
    matching: find.text(numero),
  );

  testWidgets('un trajet complet, du premier au dernier colis', (tester) async {
    await demarrerRoute(tester);
    expect(find.text('Route écartée'), findsOneWidget);
    expect(find.text('A'), findsOneWidget);
    expect(find.text('1,1 km, environ 10 min'), findsOneWidget);
    expect(find.text('Reste 3 colis, 4,1 km', findRichText: true), findsOne);
    expect(find.textContaining('Fin prévue', findRichText: true), findsOne);

    // Au-delà de A : la distance le dit, au lieu d'annoncer l'arrivée.
    await aller(tester, 6.137, 1.227, precision: 60);
    expect(find.text('Vous y êtes'), findsNothing);
    expect(find.text('550 m, environ 5 min'), findsOneWidget);

    // À mi-chemin, la distance et le temps ont fondu.
    await aller(tester, 6.137, 1.217);
    expect(find.text('550 m, environ 5 min'), findsOneWidget);
    await aller(tester, 6.137, 1.222);
    expect(find.text('Vous y êtes'), findsOneWidget);
    expect(pastille('1'), findsOneWidget);

    await toucher(tester, 'Livré');
    expect(find.text('A : livré.'), findsOneWidget);
    expect(serveur.dernierCorps!['marqueLe'], endsWith('Z'));
    expect(pastille('1'), findsNothing);
    expect(find.text('B'), findsOneWidget);

    await aller(tester, 6.147, 1.222);
    await toucher(tester, 'Absent');
    expect(find.text('B : client absent.'), findsOneWidget);

    await aller(tester, 6.147, 1.232);
    await toucher(tester, 'Livré');
    // Le dernier colis ferme la tournée : on demande avant.
    expect(find.text('Terminer la tournée ?'), findsOneWidget);
    await toucher(tester, 'Pas encore');
    expect(serveur.tournee!['statut'], 'EN_COURS');
    await toucher(tester, 'Livré');
    await toucher(tester, 'Terminer');

    expect(find.text('Tournée terminée'), findsOneWidget);
    expect(find.text('2 colis livrés', findRichText: true), findsOneWidget);
    expect(find.text('1 client absent', findRichText: true), findsOneWidget);
    expect(find.text('3,3 km parcourus', findRichText: true), findsOneWidget);
    expect(serveur.distanceRecue, closeTo(3.32, 0.03));
    expect(find.text('Route écartée'), findsNothing);
    expect(gps.suivi, isFalse);
    // Marquer ne change pas l'ordre : un seul calcul en tout.
    expect(calculs(), 1);

    await toucher(tester, 'Retour à l’accueil');
    expect(find.text('Nouvelle tournée'), findsOneWidget);
  });

  testWidgets('un écart provoque un seul recalcul', (tester) async {
    await demarrerRoute(tester);
    // Il part vers le nord au lieu de l'est.
    await aller(tester, 6.1385, 1.214);
    await aller(tester, 6.1395, 1.214);
    expect(calculs(), 1);
    await aller(tester, 6.1405, 1.214);
    expect(calculs(), 2);
    expect(serveur.dernierCorps, {'latitude': 6.1405, 'longitude': 1.214});
    expect(find.textContaining('Vous avez quitté le chemin'), findsOneWidget);

    // Il suit le nouveau chemin : plus rien à recalculer.
    await aller(tester, 6.1388, 1.218);
    await aller(tester, 6.1370, 1.222);
    await tester.pump(const Duration(minutes: 2));
    await tester.pumpAndSettle();
    expect(calculs(), 2);
  });

  testWidgets('encore dehors pendant le calcul : pas de second calcul', (
    tester,
  ) async {
    await demarrerRoute(tester);
    final attente = serveur.calculRetenu = Completer<void>();
    for (final latitude in [6.1385, 6.1395, 6.1405, 6.1415, 6.1425, 6.1435]) {
      gps.aller(latitude, 1.214);
      await tester.pump(const Duration(milliseconds: 100));
    }
    expect(calculs(), 2);
    expect(find.text('Mise à jour du chemin…'), findsOneWidget);
    attente.complete();
    await tester.pumpAndSettle();
    expect(calculs(), 2);
  });

  testWidgets('carte en panne : le chemin reste, et on n’insiste pas', (
    tester,
  ) async {
    await demarrerRoute(tester);
    serveur.refusCalcul = (
      503,
      'carte_indisponible',
      'Le service de carte ne répond pas.',
    );
    for (final latitude in [6.1385, 6.1395, 6.1405, 6.1415, 6.1425]) {
      await aller(tester, latitude, 1.214);
    }
    expect(calculs(), 2);
    expect(find.textContaining('Le chemin n’est pas à jour'), findsOneWidget);

    // Une minute plus tard, il réessaie seul, même à l'arrêt.
    serveur.refusCalcul = null;
    await tester.pump(const Duration(seconds: 61));
    await tester.pumpAndSettle();
    expect(calculs(), 3);
    expect(find.textContaining('En voici un nouveau'), findsOneWidget);
  });

  testWidgets('ajouter ou retirer en route recalcule au retour', (
    tester,
  ) async {
    await demarrerRoute(tester);
    await tester.tap(find.byTooltip('Tous les colis'));
    await tester.pumpAndSettle();
    await toucher(tester, 'B');
    await toucher(tester, 'Retirer ce colis');
    expect(find.textContaining('tout seul au retour'), findsOneWidget);
    expect(calculs(), 1);
    await toucher(tester, 'Ajouter un lieu');
    await tester.enterText(find.byType(TextField).first, 'Lieu 9');
    await tester.pump(const Duration(milliseconds: 400));
    await tester.pumpAndSettle();
    await toucher(tester, 'Commerce');
    await toucher(tester, 'Ajouter ce colis');
    await toucher(tester, 'Voir ma tournée, 3 colis');
    expect(calculs(), 1);
    await toucher(tester, 'Retour à la carte');
    expect(calculs(), 2);
    expect(find.text('L’ordre de passage est à jour.'), findsOneWidget);
  });

  testWidgets('un marquage s’annule tant que la tournée est ouverte', (
    tester,
  ) async {
    await demarrerRoute(tester);
    await toucher(tester, 'Livré');
    await toucher(tester, 'Annuler');
    expect(serveur.points.first['statut'], 'A_LIVRER');
    expect(find.text('A est de nouveau à livrer.'), findsOneWidget);
    expect(find.text('A'), findsOneWidget);
    expect(calculs(), 1);
  });

  testWidgets('un client absent rappelle : son colis revient dans l’ordre', (
    tester,
  ) async {
    await demarrerRoute(tester);
    await toucher(tester, 'Absent');
    // Loin du chemin vers B : le nouvel itinéraire ne passe plus par A.
    for (final latitude in [6.1330, 6.1325, 6.1320]) {
      await aller(tester, latitude, 1.214);
    }
    expect(calculs(), 2);
    await tester.tap(find.byTooltip('Tous les colis'));
    await tester.pumpAndSettle();
    await toucher(tester, 'A');
    await toucher(tester, 'Remettre à livrer');
    expect(serveur.points.first['statut'], 'A_LIVRER');
    expect(calculs(), 2);
    await toucher(tester, 'Retour à la carte');
    expect(calculs(), 3);
    expect(find.text('A'), findsOneWidget);
    expect(
      find.textContaining('Reste 3 colis', findRichText: true),
      findsOneWidget,
    );
  });

  testWidgets('un colis marqué pendant un calcul reste marqué', (tester) async {
    await demarrerRoute(tester);
    final attente = serveur.calculRetenu = Completer<void>();
    for (final latitude in [6.1385, 6.1395, 6.1405]) {
      gps.aller(latitude, 1.214);
      await tester.pump(const Duration(milliseconds: 100));
    }
    await tester.tap(find.text('Livré'));
    await tester.pump(const Duration(milliseconds: 100));
    serveur.calculRetenu = null;
    attente.complete();
    await tester.pumpAndSettle();
    expect(serveur.points.first['statut'], 'LIVRE');
    expect(pastille('1'), findsNothing);
    expect(find.text('B'), findsOneWidget);
  });

  testWidgets('sans réseau, marquer échoue avec un message', (tester) async {
    await demarrerRoute(tester);
    serveur.enPanne = true;
    await toucher(tester, 'Livré');
    expect(find.textContaining('Impossible de joindre'), findsOneWidget);
    expect(find.text('A'), findsOneWidget);
    serveur.enPanne = false;
    await toucher(tester, 'Livré');
    expect(find.text('B'), findsOneWidget);
  });

  testWidgets('fermée puis rouverte, elle reprend la route et le compte', (
    tester,
  ) async {
    await demarrerRoute(tester);
    await aller(tester, 6.137, 1.222);
    await toucher(tester, 'Livré');
    await demarrer(tester, serveur);
    expect(find.text('Continuer'), findsOneWidget);
    // Entre-temps, il a roulé jusqu'à B.
    gps.aller(6.147, 1.222, apres: const Duration(minutes: 5));
    await toucher(tester, 'Continuer');
    expect(find.text('Vous y êtes'), findsOneWidget);
    await toucher(tester, 'Livré');
    await toucher(tester, 'Livré');
    await toucher(tester, 'Terminer');
    expect(serveur.distanceRecue, closeTo(2.2, 0.03));
  });

  testWidgets('la réponse au dernier colis se perd : le bilan est juste', (
    tester,
  ) async {
    await demarrerRoute(tester, ['A']);
    await aller(tester, 6.137, 1.222);
    serveur.reponsePerdue = true;
    await toucher(tester, 'Livré');
    await toucher(tester, 'Terminer');
    expect(find.text('1 colis livré', findRichText: true), findsOneWidget);
    expect(serveur.distanceRecue, closeTo(1.1, 0.02));
  });

  testWidgets('sans réseau à la fin, les kilomètres partent plus tard', (
    tester,
  ) async {
    await demarrerRoute(tester, ['A']);
    await aller(tester, 6.137, 1.222);
    serveur.enPanne = true;
    await toucher(tester, 'Livré');
    await toucher(tester, 'Terminer');
    expect(find.textContaining('Impossible de joindre'), findsOneWidget);
    expect(serveur.distanceRecue, isNull);

    // L'application est fermée ; la tournée s'est terminée côté serveur.
    serveur
      ..enPanne = false
      ..tournee!['statut'] = 'ARCHIVEE';
    await demarrer(tester, serveur);
    expect(serveur.distanceRecue, closeTo(1.1, 0.02));
    final envois = serveur.demandes.where((d) => d.endsWith('/distance'));
    expect(envois, hasLength(1));
    await demarrer(tester, serveur);
    expect(envois, hasLength(1));
  });

  testWidgets('le GPS s’arrête quand l’application n’est plus visible', (
    tester,
  ) async {
    await demarrerRoute(tester);
    expect(gps.suivi, isTrue);
    final cycle = tester.binding;
    for (final etat in [
      AppLifecycleState.inactive,
      AppLifecycleState.hidden,
      AppLifecycleState.paused,
    ]) {
      cycle.handleAppLifecycleStateChanged(etat);
    }
    await tester.pumpAndSettle();
    expect(gps.suivi, isFalse);
    for (final etat in [
      AppLifecycleState.hidden,
      AppLifecycleState.inactive,
      AppLifecycleState.resumed,
    ]) {
      cycle.handleAppLifecycleStateChanged(etat);
    }
    await tester.pumpAndSettle();
    expect(gps.suivi, isTrue);

    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(find.text('Démarrer'), findsOneWidget);
    expect(gps.suivi, isFalse);
  });

  testWidgets('GPS éteint en route, puis rallumé', (tester) async {
    await demarrerRoute(tester);
    gps.couper();
    await tester.pumpAndSettle();
    expect(find.textContaining('est éteinte'), findsOneWidget);
    expect(find.text('Ouvrir les réglages'), findsOneWidget);
    // On peut toujours marquer ses colis.
    await toucher(tester, 'Livré');
    expect(serveur.points.first['statut'], 'LIVRE');
    gps.allume = true;
    await tester.pump(const Duration(seconds: 6));
    await tester.pumpAndSettle();
    expect(find.textContaining('est éteinte'), findsNothing);
    expect(gps.suivi, isTrue);
  });

  testWidgets('la fenêtre de Google, une fois refusée, ne revient pas', (
    tester,
  ) async {
    gps.sansGoogle = true;
    await demarrerRoute(tester);
    expect(gps.suivi, isTrue);
    expect(find.text('1,1 km, environ 10 min'), findsOneWidget);
    expect(gps.fenetresGoogle, 1);
    await demarrer(tester, serveur);
    await toucher(tester, 'Continuer');
    await toucher(tester, 'Démarrer');
    expect(gps.suivi, isTrue);
    expect(gps.fenetresGoogle, 1);
  });

  testWidgets('la fenêtre de Google laissée ouverte ne bloque pas la route', (
    tester,
  ) async {
    await demarrerRoute(tester, ['A']);
    gps.ignoreGoogle = true;
    await demarrer(tester, serveur);
    await toucher(tester, 'Continuer');
    await tester.tap(find.text('Démarrer'));
    await tester.pump();
    await tester.pump(const Duration(seconds: 1));
    await tester.pump(const Duration(seconds: 1));
    expect(find.text('Recherche de votre position…'), findsOneWidget);
    await tester.pump(const Duration(seconds: 15));
    await tester.pumpAndSettle();
    expect(find.text('Recherche de votre position…'), findsNothing);
    expect(find.text('1,1 km, environ 10 min'), findsOneWidget);
    // La fois suivante, le GPS du téléphone répond tout de suite.
    await demarrer(tester, serveur);
    await toucher(tester, 'Continuer');
    await toucher(tester, 'Démarrer');
    expect(find.text('Recherche de votre position…'), findsNothing);
  });

  testWidgets('sans accord, la position n’est pas lue', (tester) async {
    await demarrerRoute(tester);
    serveur.livreur!['consentementGps'] = false;
    await demarrer(tester, serveur);
    final demandes = gps.demandes;
    await toucher(tester, 'Continuer');
    await toucher(tester, 'Démarrer');
    expect(find.textContaining('ne peut pas vous guider'), findsOneWidget);
    expect(gps.suivi, isFalse);
    expect(gps.demandes, demandes);
    await toucher(tester, 'Livré');
    expect(serveur.points.first['statut'], 'LIVRE');
  });

  testWidgets('un colis inaccessible reste à marquer, sans chemin', (
    tester,
  ) async {
    serveur.acces['A'] = 'INACCESSIBLE';
    await demarrerRoute(tester, ['A']);
    expect(find.text('Inaccessible en moto : voie interdite'), findsOneWidget);
    expect(find.text('Reste 1 colis', findRichText: true), findsOneWidget);
    await aller(tester, 6.15, 1.23);
    expect(calculs(), 1);
  });

  testWidgets('la carte suit le livreur jusqu’à ce qu’il la déplace', (
    tester,
  ) async {
    await demarrerRoute(tester);
    LatLngBounds vue() =>
        MapCamera.of(tester.element(find.byType(MarkerLayer))).visibleBounds;
    expect(MapCamera.of(tester.element(find.byType(MarkerLayer))).zoom, 17);
    await aller(tester, 6.137, 1.217);
    expect(vue().center.longitude, closeTo(1.217, 0.0005));
    await tester.drag(find.byType(FlutterMap), const Offset(0, -120));
    await tester.pumpAndSettle();
    final deplacee = vue().center;
    await aller(tester, 6.137, 1.219);
    expect(vue().center, deplacee);
    await tester.tap(find.byTooltip('Me recentrer'));
    await tester.pumpAndSettle();
    expect(vue().center.longitude, closeTo(1.219, 0.0005));
  });
}
