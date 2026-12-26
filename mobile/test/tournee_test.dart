import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:geolocator_platform_interface/geolocator_platform_interface.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile/composants.dart';

import 'outils.dart';

void main() {
  late FauxServeur serveur;
  late FauxGps gps;

  setUpAll(chargerPolices);
  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    serveur = FauxServeur();
    GeolocatorPlatform.instance = gps = FauxGps(LocationPermission.whileInUse);
  });

  Future<void> chercher(WidgetTester tester, String texte) async {
    await tester.enterText(find.byType(TextField).first, texte);
    await tester.pump(const Duration(milliseconds: 400));
    await tester.pumpAndSettle();
  }

  /// Ouvre « Ma tournée » avec ces colis déjà saisis.
  Future<void> ouvrirTournee(WidgetTester tester, List<String> noms) async {
    regler(tester);
    await demarrerConnecte(tester, serveur);
    serveur.preparerTournee(noms);
    await demarrer(tester, serveur);
    await toucher(tester, 'Continuer');
  }

  /// Les noms affichés, de haut en bas.
  List<String> ordre(WidgetTester tester, List<String> noms) {
    double haut(String nom) => tester.getTopLeft(find.text(nom)).dy;
    return [...noms]..sort((a, b) => haut(a).compareTo(haut(b)));
  }

  int envois(String demande) =>
      serveur.demandes.where((d) => d == demande).length;

  test('les chiffres se lisent en français', () {
    expect(nombre(1204), '1\u202f204');
    expect(nombre(999.6), '1\u202f000');
    expect(nombre(0), '0');
    expect(duree(45), '45 min');
    expect(duree(65), '1 h 05');
    expect(distance(6.84), '6,8 km');
  });

  group('accueil', () {
    testWidgets('sans tournée, on commence directement par un lieu', (
      tester,
    ) async {
      regler(tester);
      await demarrerConnecte(tester, serveur);
      expect(find.text('1\u202f204'), findsOneWidget);
      expect(find.text('2\u202f318'), findsOneWidget);
      await toucher(tester, 'Commencer');
      expect(find.byType(FlutterMap), findsOneWidget);
      // Ouvrir l'écran ne crée rien : une tournée vide ne reste jamais.
      expect(serveur.tournee, isNull);
      await tester.tap(find.byTooltip('Retour'));
      await tester.pumpAndSettle();
      expect(find.textContaining('Aucun colis pour l’instant'), findsOneWidget);
      expect(find.text('Calculer ma tournée'), findsNothing);
    });

    testWidgets('avec une tournée, elle dit où on en est', (tester) async {
      regler(tester);
      await demarrerConnecte(tester, serveur);
      serveur.preparerTournee(['A', 'B', 'C']);
      await demarrer(tester, serveur);
      expect(find.text('3 colis à livrer', findRichText: true), findsOneWidget);
      serveur.points.first['statut'] = 'LIVRE';
      await demarrer(tester, serveur);
      expect(
        find.text('1 colis livré sur 3', findRichText: true),
        findsOneWidget,
      );
    });

    testWidgets('sans réseau, elle le dit et permet de réessayer', (
      tester,
    ) async {
      regler(tester);
      await demarrerConnecte(tester, serveur);
      serveur.enPanne = true;
      await demarrer(tester, serveur);
      expect(find.textContaining('Vérifiez votre réseau'), findsOneWidget);
      serveur.enPanne = false;
      await toucher(tester, 'Réessayer');
      expect(find.text('Commencer'), findsOneWidget);
    });

    testWidgets('le livreur suivant ne voit rien du précédent', (tester) async {
      regler(tester);
      final compte = await demarrerConnecte(tester, serveur);
      serveur.preparerTournee(['A']);
      await demarrer(tester, serveur);
      await compte.deconnecter();
      await tester.pumpAndSettle();
      await demarrer(tester, serveur..tournee = null);
      expect(find.text('Continuer'), findsNothing);
    });
  });

  group('ajouter', () {
    testWidgets('dix colis à la suite, puis leur ordre', (tester) async {
      regler(tester);
      await demarrerConnecte(tester, serveur);
      await toucher(tester, 'Commencer');
      for (var i = 1; i <= 10; i++) {
        // Sans rien toucher d'autre : le clavier est resté prêt.
        expect(tester.testTextInput.isVisible, isTrue, reason: 'colis $i');
        await chercher(tester, 'Lieu $i');
        await tester.tap(find.text('Lieu $i').last);
        await tester.pumpAndSettle();
        if (i == 10) await toucher(tester, 'Urgent');
        await toucher(tester, 'Ajouter ce colis');
      }
      expect(serveur.points, hasLength(10));
      expect(envois('POST /tournees'), 1);

      await toucher(tester, 'Voir ma tournée, 10 colis');
      await toucher(tester, 'Calculer ma tournée');
      expect(serveur.dernierCorps, {'latitude': 6.137, 'longitude': 1.212});
      expect(find.text('1 h 35'), findsOneWidget);
      expect(find.text('12,4 km'), findsOneWidget);
      expect(ordre(tester, ['Lieu 1', 'Lieu 2', 'Lieu 10']).first, 'Lieu 10');
    });

    testWidgets('en touchant la carte, avec le nom de la rue', (tester) async {
      regler(tester);
      await demarrerConnecte(tester, serveur);
      await toucher(tester, 'Commencer');
      await tester.tapAt(const Offset(180, 400));
      // La carte attend un éventuel second appui, qui agrandit.
      await tester.pump(const Duration(milliseconds: 400));
      await tester.pumpAndSettle();
      expect(find.text('Rue Kokéti'), findsOneWidget);
      // Le panneau est posé en bas, et ne cache pas l'endroit touché.
      final bouton = find.widgetWithText(FilledButton, 'Ajouter ce colis');
      expect(tester.getRect(bouton).bottom, greaterThan(760 - 30));
      expect(
        tester.getRect(find.byIcon(Icons.location_on)).bottom,
        lessThan(tester.getRect(find.text('© OpenStreetMap')).top),
      );
      await tester.enterText(champ('Nom du colis'), 'Chez Afi');
      await toucher(tester, 'Ajouter ce colis');
      expect(serveur.points.single['libelleRepere'], 'Chez Afi');
    });

    testWidgets('une réponse en retard ne remplace pas la suivante', (
      tester,
    ) async {
      regler(tester);
      serveur.retards['Assi'] = const Duration(seconds: 3);
      await demarrerConnecte(tester, serveur);
      await toucher(tester, 'Commencer');
      await tester.enterText(find.byType(TextField), 'Assi');
      await tester.pump(const Duration(milliseconds: 400));
      await chercher(tester, 'Pharmacie');
      await tester.pump(const Duration(seconds: 4));
      expect(find.text('Pharmacie Dékon'), findsOneWidget);
      expect(find.text('Assigamé'), findsNothing);
    });

    testWidgets('rien trouvé ou pas de réseau : ce n’est pas pareil', (
      tester,
    ) async {
      regler(tester);
      await demarrerConnecte(tester, serveur);
      await toucher(tester, 'Commencer');
      await chercher(tester, 'zzz');
      expect(find.textContaining('Aucun lieu trouvé'), findsOneWidget);
      serveur.enPanne = true;
      await chercher(tester, 'Dékon');
      expect(find.textContaining('Aucun lieu trouvé'), findsNothing);
      expect(find.textContaining('Vérifiez votre réseau'), findsOneWidget);
    });

    testWidgets('un ajout raté garde ce qui était choisi', (tester) async {
      regler(tester);
      await demarrerConnecte(tester, serveur);
      await toucher(tester, 'Commencer');
      await chercher(tester, 'Assi');
      await toucher(tester, 'Assigamé');
      serveur.enPanne = true;
      await toucher(tester, 'Ajouter ce colis');
      expect(find.textContaining('Vérifiez votre réseau'), findsOneWidget);
      serveur.enPanne = false;
      await toucher(tester, 'Ajouter ce colis');
      expect(serveur.points.single['libelleRepere'], 'Assigamé');
    });
  });

  group('modifier', () {
    testWidgets('un geste sur « Urgent », puis un nouveau calcul', (
      tester,
    ) async {
      await ouvrirTournee(tester, ['A', 'B', 'C']);
      await toucher(tester, 'Calculer ma tournée');
      expect(ordre(tester, ['A', 'B']), ['A', 'B']);

      await tester.tap(find.bySemanticsLabel('Urgent, B'));
      await tester.pumpAndSettle();
      expect(serveur.points[1]['priorite'], 'URGENT');
      expect(ordre(tester, ['A', 'B', 'C']), [
        'A',
        'B',
        'C',
      ], reason: 'le colis ne bouge pas sous le doigt');
      expect(find.textContaining('Votre tournée a changé'), findsOneWidget);
      expect(find.text('1 h 35'), findsNothing, reason: 'durée périmée');

      await toucher(tester, 'Calculer à nouveau');
      expect(ordre(tester, ['A', 'B']), ['B', 'A']);
      expect(find.textContaining('Votre tournée a changé'), findsNothing);
    });

    testWidgets('renommer ne demande pas de nouveau calcul', (tester) async {
      await ouvrirTournee(tester, ['A', 'B']);
      await toucher(tester, 'Calculer ma tournée');
      await toucher(tester, 'A');
      await tester.enterText(champ('Nom du colis'), 'Chez Afi');
      await toucher(tester, 'Enregistrer');
      expect(find.text('Chez Afi'), findsOneWidget);
      expect(find.textContaining('Votre tournée a changé'), findsNothing);
    });

    testWidgets('retirer un colis calculé demande un nouveau calcul', (
      tester,
    ) async {
      await ouvrirTournee(tester, ['A', 'B']);
      await toucher(tester, 'Calculer ma tournée');
      await toucher(tester, 'A');
      await toucher(tester, 'Retirer ce colis');
      expect(find.text('A est retiré.'), findsOneWidget);
      expect(
        tester.getRect(find.byType(SnackBar)).bottom,
        lessThanOrEqualTo(tester.getRect(find.text('Calculer à nouveau')).top),
      );
      expect(serveur.points.single['libelleRepere'], 'B');
      expect(find.textContaining('Votre tournée a changé'), findsOneWidget);
    });

    testWidgets('retirer le dernier colis à livrer termine la tournée', (
      tester,
    ) async {
      regler(tester);
      await demarrerConnecte(tester, serveur);
      serveur.preparerTournee(['A', 'B']);
      serveur.points.first['statut'] = 'LIVRE';
      await demarrer(tester, serveur);
      await toucher(tester, 'Continuer');
      await toucher(tester, 'B');
      await toucher(tester, 'Retirer ce colis');
      expect(find.textContaining('Tournée terminée'), findsOneWidget);
      expect(find.textContaining('Aucun colis'), findsOneWidget);
    });

    testWidgets('changer d’engin demande un nouveau calcul', (tester) async {
      await ouvrirTournee(tester, ['A']);
      await toucher(tester, 'Calculer ma tournée');
      await tester.tap(find.byTooltip('Retour'));
      await tester.pumpAndSettle();
      await tester.tap(find.byTooltip('Mon profil'));
      await tester.pumpAndSettle();
      await toucher(tester, 'Voiture');
      await tester.tap(find.byTooltip('Retour'));
      await tester.pumpAndSettle();
      await toucher(tester, 'Continuer');
      expect(find.textContaining('Votre tournée a changé'), findsOneWidget);
    });
  });

  group('calculer', () {
    testWidgets('les points difficiles sont expliqués', (tester) async {
      serveur.acces.addAll({'B': 'ROUTE_DEGRADEE', 'C': 'INACCESSIBLE'});
      await ouvrirTournee(tester, ['A', 'B', 'C']);
      await toucher(tester, 'Calculer ma tournée');
      expect(find.text('Accès par une route dégradée'), findsOneWidget);
      expect(
        find.text('Inaccessible en moto : voie interdite'),
        findsOneWidget,
      );
      expect(find.text('–'), findsOneWidget);
      // Le calcul est à jour : il n'y a rien à refaire.
      expect(find.textContaining('Votre tournée a changé'), findsNothing);
    });

    testWidgets('chaque panne du GPS a son explication', (tester) async {
      await ouvrirTournee(tester, ['A']);
      Future<void> refus(String message, {required bool reglages}) async {
        await toucher(tester, 'Calculer ma tournée');
        expect(find.textContaining(message), findsOneWidget);
        final bouton = find.text('Ouvrir les réglages');
        expect(bouton, reglages ? findsOneWidget : findsNothing);
        if (!reglages) return;
        final avant = gps.reglagesOuverts;
        await tester.tap(bouton);
        expect(gps.reglagesOuverts, avant + 1);
      }

      gps.allume = false;
      await refus('est éteinte', reglages: true);
      gps.allume = true;
      gps.exact = false;
      await refus('approximative', reglages: true);
      gps.exact = true;
      gps.trouve = false;
      await refus('introuvable', reglages: false);
      gps.reponse = LocationPermission.deniedForever;
      await refus('ne donne pas la position', reglages: true);
      expect(envois('POST /tournees/t1/calcul'), 0);

      gps
        ..reponse = LocationPermission.whileInUse
        ..trouve = true;
      await toucher(tester, 'Calculer ma tournée');
      expect(find.text('1 h 35'), findsOneWidget);
    });

    testWidgets('la précision de Google refusée, le GPS suffit', (
      tester,
    ) async {
      gps.sansGoogle = true;
      await ouvrirTournee(tester, ['A']);
      await toucher(tester, 'Calculer ma tournée');
      expect(find.textContaining('est éteinte'), findsNothing);
      expect(find.text('1 h 35'), findsOneWidget);
    });

    testWidgets('carte en panne : la tournée et l’ancien ordre restent', (
      tester,
    ) async {
      await ouvrirTournee(tester, ['A', 'B']);
      await toucher(tester, 'Calculer ma tournée');
      serveur.refusCalcul = (
        503,
        'carte_indisponible',
        'Le service de carte ne répond pas.',
      );
      await toucher(tester, 'Calculer à nouveau');
      expect(find.text('Le service de carte ne répond pas.'), findsOneWidget);
      expect(ordre(tester, ['A', 'B']), ['A', 'B']);
      expect(find.text('1 h 35'), findsOneWidget);
    });

    testWidgets('sans accord, rien n’est lu ni envoyé', (tester) async {
      regler(tester);
      await demarrerConnecte(tester, serveur, consentement: false);
      serveur.preparerTournee(['A']);
      await demarrer(tester, serveur);
      await toucher(tester, 'Continuer');
      await toucher(tester, 'Calculer ma tournée');
      expect(gps.demandes, 0);
      expect(envois('POST /tournees/t1/calcul'), 0);
      await toucher(tester, 'L’autoriser dans mon profil');
      expect(find.byType(Switch), findsOneWidget);
    });
  });
}
