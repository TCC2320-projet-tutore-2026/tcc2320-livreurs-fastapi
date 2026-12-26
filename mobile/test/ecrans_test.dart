import 'dart:convert';

import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:latlong2/latlong.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile/carte.dart';
import 'package:mobile/ecrans/connexion.dart';
import 'package:mobile/theme.dart';

import 'outils.dart';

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

void main() {
  setUpAll(chargerPolices);
  setUp(() => FlutterSecureStorage.setMockInitialValues({}));

  test('les textes se lisent sur leur fond, même en plein soleil', () {
    double contraste(Color a, Color b) {
      final (x, y) = (a.computeLuminance() + 0.05, b.computeLuminance() + 0.05);
      return x > y ? x / y : y / x;
    }

    for (final (texte, fond) in [
      (Couleurs.encre, Couleurs.page),
      (Couleurs.discret, Couleurs.page),
      (Couleurs.discret, Colors.white),
      (Couleurs.vertFonce, Couleurs.page),
      (Couleurs.vertFonce, Colors.white),
      (Colors.white, Couleurs.vert),
      (Couleurs.alerte, Couleurs.page),
      (Couleurs.alerte, Colors.white),
      (Colors.white, Couleurs.alerte),
      (Couleurs.alerteFonce, Couleurs.alertePale),
    ]) {
      expect(contraste(texte, fond), greaterThan(4.5), reason: '$texte $fond');
    }
    expect(
      construireTheme().textButtonTheme.style!.foregroundColor!.resolve({}),
      Couleurs.vertFonce,
    );
  });

  // Un petit téléphone, puis le même avec les textes agrandis par le livreur.
  for (final textes in [1.0, 1.6]) {
    group('sur 320 × 568, textes × $textes,', () {
      Future<void> controler(WidgetTester tester) async {
        expect(tester.takeException(), isNull);
        await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
        await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
      }

      testWidgets('les écrans sans compte tiennent', (tester) async {
        regler(tester, taille: const Size(320, 568), textes: textes);
        await demarrer(tester, FauxServeur());
        await controler(tester);
        await toucher(tester, 'Mot de passe oublié');
        await controler(tester);
        await tester.enterText(find.byType(TextField), 'kossi@exemple.tg');
        await toucher(tester, 'Recevoir un code');
        await controler(tester);
        await tester.tap(find.byTooltip('Retour'));
        await tester.pumpAndSettle();
        expect(find.byType(EcranConnexion), findsOneWidget);
        await toucher(tester, 'Créer un compte');
        await controler(tester);
        await toucher(tester, 'Créer mon compte');
        await controler(tester);
        await toucher(tester, 'En savoir plus');
        await controler(tester);
      });

      testWidgets('les écrans du compte tiennent', (tester) async {
        regler(tester, taille: const Size(320, 568), textes: textes);
        final serveur = FauxServeur();
        final compte = await demarrerConnecte(
          tester,
          serveur,
          consentement: false,
        );
        await controler(tester);
        await tester.tap(find.byTooltip('Mon profil'));
        await tester.pumpAndSettle();
        await controler(tester);
        await toucher(tester, 'Fermer mon compte');
        await controler(tester);
        serveur.motif = 'signalements faux répétés';
        await compte.actualiser().catchError((_) {});
        await tester.pumpAndSettle();
        expect(find.text('Compte suspendu'), findsOneWidget);
        await controler(tester);
      });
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
