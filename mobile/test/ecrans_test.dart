import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:latlong2/latlong.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile/api.dart';
import 'package:mobile/carte.dart';
import 'package:mobile/main.dart';
import 'package:mobile/theme.dart';

/// Une tuile vide : les tests ne vont jamais sur Internet.
class _SansTuiles extends TileProvider {
  @override
  ImageProvider getImage(TileCoordinates coordinates, TileLayer options) =>
      MemoryImage(
        base64Decode(
          'R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7',
        ),
      );
}

void _ecran(WidgetTester tester, Size taille, double textes) {
  tester.view
    ..devicePixelRatio = 1
    ..physicalSize = taille;
  tester.platformDispatcher.textScaleFactorTestValue = textes;
  addTearDown(tester.view.reset);
  addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
}

void main() {
  setUpAll(() async {
    final police = FontLoader('Urbanist')
      ..addFont(rootBundle.load('fonts/Urbanist.ttf'));
    await police.load();
  });

  testWidgets('l’accueil joint le serveur, ou propose de réessayer', (
    tester,
  ) async {
    var enPanne = true;
    final api = Api(
      adresse: 'http://serveur.test',
      client: MockClient(
        (_) async => enPanne
            ? throw http.ClientException('refusée')
            : http.Response('{"api":"ok","base":"ok"}', 200),
      ),
    );
    await tester.pumpWidget(Application(api: api));
    await tester.pumpAndSettle();
    expect(find.text('Serveur injoignable'), findsOneWidget);

    enPanne = false;
    await tester.ensureVisible(find.text('Réessayer'));
    await tester.tap(find.text('Réessayer'));
    await tester.pumpAndSettle();
    expect(find.text('Serveur joint'), findsOneWidget);
    expect(find.text('Réessayer'), findsNothing);
  });

  // Un petit téléphone, puis le même avec les textes agrandis par le livreur.
  for (final textes in [1.0, 1.6]) {
    testWidgets('l’accueil tient sur 320 × 568, textes × $textes', (
      tester,
    ) async {
      _ecran(tester, const Size(320, 568), textes);
      final api = Api(
        adresse: 'http://serveur.test',
        client: MockClient((_) async => throw http.ClientException('refusée')),
      );
      await tester.pumpWidget(Application(api: api));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      await expectLater(tester, meetsGuideline(textContrastGuideline));
      await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
    });
  }

  testWidgets('la carte s’ouvre sur Lomé et nomme ses auteurs', (tester) async {
    final controleur = MapController();
    await tester.pumpWidget(
      MaterialApp(
        theme: construireTheme(),
        home: Scaffold(
          body: CarteLome(
            controleur: controleur,
            fournisseurTuiles: _SansTuiles(),
          ),
        ),
      ),
    );
    await tester.pump(const Duration(seconds: 1));
    expect(controleur.camera.center, centreLome);

    // Vers Paris, la carte s'arrête au bord de la zone.
    controleur.move(const LatLng(48.85, 2.35), 14);
    expect(limitesCarte.contains(controleur.camera.center), isTrue);

    await tester.tap(find.text('© OpenStreetMap'));
    await tester.pumpAndSettle();
    expect(find.textContaining('openstreetmap.org/copyright'), findsOneWidget);
  });
}
