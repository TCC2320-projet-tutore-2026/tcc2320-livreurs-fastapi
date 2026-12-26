import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:geolocator_platform_interface/geolocator_platform_interface.dart';
import 'package:latlong2/latlong.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile/theme.dart';

import 'outils.dart';

void main() {
  late FauxServeur serveur;
  late FauxGps gps;

  setUpAll(chargerPolices);
  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    serveur = FauxServeur()
      ..endroits.addAll({'A': (6.137, 1.222), 'B': (6.147, 1.222)});
    GeolocatorPlatform.instance = gps = FauxGps(LocationPermission.whileInUse);
  });

  int demandes(String fin) =>
      serveur.demandes.where((d) => d.endsWith(fin)).length;

  Future<void> demarrerRoute(WidgetTester tester) async {
    regler(tester);
    await demarrerConnecte(tester, serveur);
    serveur.preparerTournee(['A', 'B']);
    await demarrer(tester, serveur);
    await toucher(tester, 'Continuer');
    await toucher(tester, 'Calculer ma tournée');
    await toucher(tester, 'Démarrer');
  }

  Future<void> toucherCarte(WidgetTester tester, Offset endroit) async {
    await tester.tapAt(endroit);
    // La carte attend un éventuel deuxième doigt avant de répondre.
    await tester.pump(const Duration(milliseconds: 400));
    await tester.pumpAndSettle();
  }

  MapCamera camera(WidgetTester tester) =>
      MapCamera.of(tester.element(find.byType(MarkerLayer)));

  /// Les rues allumées ou écartées, selon leur trait.
  Iterable<Polyline> traits(
    WidgetTester tester,
    Color couleur,
    double taille,
  ) => tester
      .widgetList<PolylineLayer>(find.byType(PolylineLayer))
      .expand((couche) => couche.polylines)
      .where((l) => l.color == couleur && l.strokeWidth == taille);

  testWidgets('une rue se signale en trois gestes', (tester) async {
    await demarrerRoute(tester);
    await toucher(tester, 'Signaler');
    expect(find.text('Touchez la rue à signaler'), findsOneWidget);
    expect(find.text('Livré'), findsNothing);
    expect(find.text('© OpenStreetMap'), findsOneWidget);

    await toucherCarte(tester, const Offset(180, 200));
    final touche = camera(tester).screenOffsetToLatLng(const Offset(180, 200));
    expect(serveur.dernierCorps!['latitude'], closeTo(touche.latitude, 1e-4));
    expect(find.text('Rue Kokéti'), findsOneWidget);
    expect(find.text('Que se passe-t-il ici ?'), findsOneWidget);
    expect(traits(tester, Couleurs.vert, 13), hasLength(1));

    await toucher(tester, 'Route dégradée');
    // La position jointe est celle du livreur, pas celle du doigt.
    expect(serveur.signalements, [
      {
        'routeId': 'r1',
        'type': 'ROUTE_DEGRADEE',
        'latitude': 6.137,
        'longitude': 1.212,
      },
    ]);
    expect(
      find.textContaining('Rue Kokéti : signalement envoyé.'),
      findsOneWidget,
    );
    // La navigation reprend où elle en était.
    expect(find.text('Livré'), findsOneWidget);
    expect(traits(tester, Couleurs.vert, 13), isEmpty);
    expect(camera(tester).center, const LatLng(6.137, 1.212));
    expect(demandes('/calcul'), 1);
  });

  testWidgets('une voie interdite demande à quel engin', (tester) async {
    await demarrerRoute(tester);
    await toucher(tester, 'Signaler');
    await toucherCarte(tester, const Offset(180, 200));
    await toucher(tester, 'Voie interdite');
    expect(find.text('Interdite à quel engin ?'), findsOneWidget);
    expect(serveur.signalements, isEmpty);
    // L'engin du livreur d'abord.
    expect(
      tester.getCenter(find.text('Moto')).dx,
      lessThan(tester.getCenter(find.text('Voiture')).dx),
    );
    await tester.tap(find.byTooltip('Retour aux choix'));
    await tester.pumpAndSettle();
    expect(find.text('Embouteillage'), findsOneWidget);

    await toucher(tester, 'Voie interdite');
    await toucher(tester, 'Voiture');
    expect(serveur.signalements.single['type'], 'VOIE_INTERDITE');
    expect(serveur.signalements.single['enginConcerne'], 'VOITURE');
  });

  testWidgets('sans réseau, rien ne part et rien n’attend', (tester) async {
    const refus = 'Un signalement a besoin du réseau.';
    await demarrerRoute(tester);
    await toucher(tester, 'Signaler');
    serveur.enPanne = true;
    await toucherCarte(tester, const Offset(180, 200));
    expect(find.textContaining(refus), findsOneWidget);
    expect(find.text('Embouteillage'), findsNothing);

    serveur.enPanne = false;
    await toucherCarte(tester, const Offset(180, 200));
    expect(find.textContaining(refus), findsNothing);
    serveur.enPanne = true;
    await toucher(tester, 'Embouteillage');
    expect(find.textContaining(refus), findsOneWidget);
    // Le choix reste ouvert : un geste suffit pour réessayer.
    serveur.enPanne = false;
    await tester.pump(const Duration(minutes: 1));
    expect(serveur.signalements, isEmpty);
    await toucher(tester, 'Embouteillage');
    expect(serveur.signalements.single['type'], 'EMBOUTEILLAGE');
    expect(find.textContaining('signalement envoyé'), findsOneWidget);
  });

  testWidgets('sans accord ou sans position, le refus est expliqué', (
    tester,
  ) async {
    await demarrerRoute(tester);
    gps.trouve = false;
    await demarrer(tester, serveur);
    await toucher(tester, 'Continuer');
    await tester.tap(find.text('Démarrer'));
    await tester.pump();
    await tester.pump(const Duration(seconds: 1));
    await tester.tap(find.text('Signaler'));
    await tester.pump(const Duration(seconds: 1));
    expect(find.textContaining('ne donne pas encore'), findsOneWidget);
    await tester.tap(find.text('Compris'));
    await tester.pump(const Duration(seconds: 1));
    expect(find.text('Touchez la rue à signaler'), findsNothing);

    serveur.livreur!['consentementGps'] = false;
    await demarrer(tester, serveur);
    await toucher(tester, 'Continuer');
    await toucher(tester, 'Démarrer');
    await toucher(tester, 'Signaler');
    expect(find.textContaining('Autorisez-la dans votre profil'), findsOne);
    await toucher(tester, 'Compris');
    expect(demandes('/routes/proche'), 0);
  });

  testWidgets('confirmée, la route apparaît écartée', (tester) async {
    await demarrerRoute(tester);
    expect(traits(tester, Couleurs.alerte, 6), hasLength(1));
    serveur.confirme = true;
    await toucher(tester, 'Signaler');
    await toucherCarte(tester, const Offset(180, 200));
    await toucher(tester, 'Route dégradée');
    expect(
      find.textContaining('confirmé par plusieurs livreurs'),
      findsOneWidget,
    );
    expect(traits(tester, Couleurs.alerte, 6), hasLength(2));
    // Le chemin ne change que si le livreur le demande.
    expect(demandes('/calcul'), 1);
    await toucher(tester, 'Recalculer');
    expect(demandes('/calcul'), 2);

    await toucher(tester, 'Signaler');
    await toucherCarte(tester, const Offset(180, 200));
    expect(find.text('Déjà connue : dégradée'), findsOneWidget);
    await toucher(tester, 'Route praticable');
    expect(serveur.signalements.last['type'], 'ROUTE_PRATICABLE');
  });

  testWidgets('on change de rue ou on renonce sans quitter la carte', (
    tester,
  ) async {
    await demarrerRoute(tester);
    await toucher(tester, 'Signaler');
    // En bas de l'écran, la rue remonte au-dessus des quatre choix.
    await toucherCarte(tester, const Offset(180, 560));
    final corps = serveur.dernierCorps!;
    final rue = LatLng(
      corps['latitude']! as double,
      corps['longitude']! as double,
    );
    expect(
      camera(tester).latLngToScreenOffset(rue).dy,
      lessThan(tester.getTopLeft(find.text('Rue Kokéti')).dy - 50),
    );

    serveur.refusRue = (404, 'aucune_rue', 'Aucune rue à cet endroit.');
    await toucherCarte(tester, const Offset(100, 200));
    expect(find.text('Aucune rue à cet endroit.'), findsOneWidget);
    expect(find.text('Embouteillage'), findsNothing);
    expect(traits(tester, Couleurs.vert, 13), isEmpty);
    serveur.refusRue = null;
    await toucherCarte(tester, const Offset(180, 200));
    expect(find.text('Embouteillage'), findsOneWidget);

    // La carte reste immobile, et un écart attend la fin du signalement.
    final centre = camera(tester).center;
    for (var i = 1; i <= 4; i++) {
      gps.aller(6.137 + i * 0.002, 1.212);
      await tester.pumpAndSettle();
    }
    expect(camera(tester).center, centre);
    expect(demandes('/calcul'), 1);

    // Le bouton « retour » du téléphone.
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(find.text('Touchez la rue à signaler'), findsNothing);
    expect(find.text('Livré'), findsOneWidget);
    expect(demandes('/calcul'), 2);

    await toucher(tester, 'Signaler');
    await toucher(tester, 'Annuler');
    expect(find.text('Livré'), findsOneWidget);
    expect(serveur.signalements, isEmpty);
  });
}
