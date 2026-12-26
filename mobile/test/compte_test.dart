import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:geolocator_platform_interface/geolocator_platform_interface.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile/compte.dart';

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

  Future<void> ecrire(WidgetTester tester, String nom, String texte) async {
    final cible = champ(nom);
    await tester.ensureVisible(cible);
    await tester.enterText(cible, texte);
  }

  Future<void> remplirInscription(WidgetTester tester) async {
    await toucher(tester, 'Créer un compte');
    await ecrire(tester, 'Nom', ' Kossi Mensah ');
    await ecrire(tester, 'Adresse email', ' kossi@exemple.tg ');
    await ecrire(tester, 'Mot de passe', 'mot-de-passe');
    await toucher(tester, 'Moto');
  }

  Future<void> ouvrirProfil(WidgetTester tester) async {
    await tester.tap(find.byTooltip('Mon profil'));
    await tester.pumpAndSettle();
  }

  bool accord(WidgetTester tester) =>
      tester.widget<Switch>(find.byType(Switch)).value;

  group('inscription', () {
    testWidgets('avec la position, puis réouverture déjà connecté', (
      tester,
    ) async {
      regler(tester);
      await demarrer(tester, serveur);
      await remplirInscription(tester);
      expect(accord(tester), isFalse, reason: 'jamais accordé d’avance');
      await toucher(tester, 'Utiliser ma position');
      expect(gps.demandes, 1);
      expect(accord(tester), isTrue);
      await toucher(tester, 'Créer mon compte');

      expect(find.text('Bonjour, Kossi'), findsOneWidget);
      expect(serveur.livreur, {
        'id': '1',
        'nom': 'Kossi Mensah',
        'email': 'kossi@exemple.tg',
        'engin': 'MOTO',
        'consentementGps': true,
      });

      await demarrer(tester, serveur);
      expect(find.text('Bonjour, Kossi'), findsOneWidget);
    });

    testWidgets('sans la position, le compte marche quand même', (
      tester,
    ) async {
      regler(tester);
      await demarrer(tester, serveur);
      await remplirInscription(tester);
      await toucher(tester, 'Créer mon compte');
      expect(gps.demandes, 0);
      expect(serveur.livreur!['consentementGps'], isFalse);
      expect(find.text('Position non autorisée'), findsOneWidget);
    });

    testWidgets('le refus du téléphone n’est pas pris pour un accord', (
      tester,
    ) async {
      regler(tester);
      gps.reponse = LocationPermission.denied;
      await demarrer(tester, serveur);
      await remplirInscription(tester);
      await toucher(tester, 'Utiliser ma position');
      expect(accord(tester), isFalse);
      expect(find.textContaining('n’a pas donné la position'), findsOneWidget);
      expect(find.text('Ouvrir les réglages'), findsNothing);

      gps.reponse = LocationPermission.deniedForever;
      await toucher(tester, 'Utiliser ma position');
      expect(accord(tester), isFalse);
      expect(find.text('Ouvrir les réglages'), findsOneWidget);

      await toucher(tester, 'Créer mon compte');
      expect(serveur.livreur!['consentementGps'], isFalse);
    });

    testWidgets('les oublis se voient sans déranger le serveur', (
      tester,
    ) async {
      regler(tester);
      await demarrer(tester, serveur);
      await toucher(tester, 'Créer un compte');
      await toucher(tester, 'Créer mon compte');
      expect(find.text('Ce champ est obligatoire.'), findsNWidgets(2));
      expect(find.text('Choisissez au moins 8 caractères.'), findsOneWidget);
      expect(find.text('Choisissez votre engin.'), findsOneWidget);
      expect(serveur.demandes, isEmpty);

      await ecrire(tester, 'Nom', 'Kossi');
      await toucher(tester, 'Moto');
      expect(
        find.text('Ce champ est obligatoire.'),
        findsOneWidget,
        reason: 'l’erreur du nom part dès qu’il est corrigé',
      );
      expect(find.text('Choisissez votre engin.'), findsNothing);
    });

    testWidgets('sur un petit écran, l’erreur du serveur se voit en entier', (
      tester,
    ) async {
      regler(tester, taille: const Size(360, 700));
      await demarrer(tester, serveur);
      await remplirInscription(tester);
      serveur.enPanne = true;
      await toucher(tester, 'Créer mon compte');
      final message = find.textContaining('Vérifiez votre réseau');
      expect(tester.getRect(message).bottom, lessThan(700));
      expect(
        tester.getRect(find.text('Créer mon compte')).bottom,
        lessThan(700),
      );
    });

    testWidgets('les refus du serveur sont montrés au bon endroit', (
      tester,
    ) async {
      regler(tester);
      serveur.inscrire();
      await demarrer(tester, serveur);
      await remplirInscription(tester);
      await toucher(tester, 'Créer mon compte');
      expect(
        find.text('Un compte existe déjà avec cette adresse email.'),
        findsOneWidget,
      );
      await ecrire(tester, 'Adresse email', 'kossi');
      await toucher(tester, 'Créer mon compte');
      expect(
        find.text('Cette adresse email n’est pas valide.'),
        findsOneWidget,
      );
    });
  });

  group('connexion', () {
    testWidgets('mauvais mot de passe, puis le bon', (tester) async {
      regler(tester);
      serveur.inscrire();
      await demarrer(tester, serveur);
      await ecrire(tester, 'Adresse email', 'kossi@exemple.tg');
      await ecrire(tester, 'Mot de passe', 'faux');
      await toucher(tester, 'Se connecter');
      expect(find.text('Email ou mot de passe incorrect.'), findsOneWidget);

      await ecrire(tester, 'Mot de passe', 'mot-de-passe');
      await toucher(tester, 'Se connecter');
      expect(find.text('Bonjour, Kossi'), findsOneWidget);
    });

    testWidgets('deux appuis rapides n’envoient qu’une demande', (
      tester,
    ) async {
      regler(tester);
      serveur.inscrire();
      await demarrer(tester, serveur);
      await ecrire(tester, 'Adresse email', 'kossi@exemple.tg');
      await ecrire(tester, 'Mot de passe', 'mot-de-passe');
      final bouton = find.text('Se connecter');
      await tester.tap(bouton);
      await tester.tap(bouton);
      await tester.pumpAndSettle();
      expect(serveur.demandes.where((d) => d == 'POST /connexion').length, 1);
    });

    testWidgets('sans réseau, l’application s’ouvre avec le profil gardé', (
      tester,
    ) async {
      regler(tester);
      await demarrerConnecte(tester, serveur);
      serveur.enPanne = true;
      await demarrer(tester, serveur);
      expect(find.text('Bonjour, Kossi'), findsOneWidget);
    });

    testWidgets('une session finie ramène à la connexion et le dit', (
      tester,
    ) async {
      regler(tester);
      await demarrerConnecte(tester, serveur);
      await ouvrirProfil(tester);
      serveur.jetons.clear();
      await toucher(tester, 'Voiture');
      expect(
        find.text('Votre session est terminée. Reconnectez-vous.'),
        findsOneWidget,
      );
      expect(find.text('Profil'), findsNothing);
      expect(await const FlutterSecureStorage().readAll(), isEmpty);
    });
  });

  group('mot de passe oublié', () {
    testWidgets('code faux, puis bon, et connexion directe', (tester) async {
      regler(tester);
      serveur.inscrire();
      await demarrer(tester, serveur);
      await ecrire(tester, 'Adresse email', 'kossi@exemple.tg');
      await toucher(tester, 'Mot de passe oublié');
      await toucher(tester, 'Recevoir un code');
      expect(find.textContaining('Renvoyer un code dans'), findsOneWidget);

      await ecrire(tester, 'Code reçu', '12 34');
      await ecrire(tester, 'Nouveau mot de passe', 'tout-nouveau');
      await toucher(tester, 'Changer mon mot de passe');
      expect(find.text('Le code a 6 chiffres.'), findsOneWidget);

      await ecrire(tester, 'Code reçu', '000000');
      await toucher(tester, 'Changer mon mot de passe');
      expect(find.text('Ce code n’est plus valable.'), findsOneWidget);

      await ecrire(tester, 'Code reçu', FauxServeur.code);
      await toucher(tester, 'Changer mon mot de passe');
      expect(serveur.motDePasse, 'tout-nouveau');
      expect(find.text('Bonjour, Kossi'), findsOneWidget);
    });

    testWidgets('un nouveau code attend une minute', (tester) async {
      regler(tester);
      serveur.inscrire();
      await demarrer(tester, serveur);
      await toucher(tester, 'Mot de passe oublié');
      await ecrire(tester, 'Adresse email', 'kossi@exemple.tg');
      await toucher(tester, 'Recevoir un code');
      int envois() =>
          serveur.demandes.where((d) => d == 'POST /mot-de-passe/code').length;
      await tester.tap(find.textContaining('Renvoyer un code dans'));
      await tester.pump();
      expect(envois(), 1);
      for (var i = 0; i < 61; i++) {
        await tester.pump(const Duration(seconds: 1));
      }
      await toucher(tester, 'Renvoyer un code');
      expect(envois(), 2);
    });
  });

  group('profil', () {
    testWidgets('changer de nom et d’engin', (tester) async {
      regler(tester);
      final compte = await demarrerConnecte(tester, serveur);
      await ouvrirProfil(tester);
      await toucher(tester, 'Voiture');
      expect(serveur.livreur!['engin'], 'VOITURE');
      await toucher(tester, 'Modifier');
      await ecrire(tester, 'Nom', 'Afi');
      await toucher(tester, 'Enregistrer');
      expect(find.text('Modifier mon nom'), findsNothing);
      expect(compte.profil!.nom, 'Afi');
      expect(compte.profil!.engin, Engin.voiture);
      expect(serveur.livreur!['nom'], 'Afi');
    });

    testWidgets('retirer puis redonner son accord', (tester) async {
      regler(tester);
      await demarrerConnecte(tester, serveur);
      await ouvrirProfil(tester);
      expect(accord(tester), isTrue);
      await toucher(tester, 'Utiliser ma position');
      expect(serveur.livreur!['consentementGps'], isFalse);
      expect(accord(tester), isFalse);
      await toucher(tester, 'Utiliser ma position');
      expect(serveur.livreur!['consentementGps'], isTrue);
    });

    testWidgets('sans réseau, le réglage revient et le dit', (tester) async {
      regler(tester);
      await demarrerConnecte(tester, serveur);
      await ouvrirProfil(tester);
      serveur.enPanne = true;
      await toucher(tester, 'Utiliser ma position');
      expect(accord(tester), isTrue);
      expect(find.textContaining('Vérifiez votre réseau'), findsOneWidget);
    });

    testWidgets('se déconnecter efface tout, même sans réseau', (tester) async {
      for (final panne in [false, true]) {
        regler(tester);
        serveur.enPanne = false;
        await demarrerConnecte(tester, serveur);
        await ouvrirProfil(tester);
        serveur.enPanne = panne;
        await toucher(tester, 'Se déconnecter');
        expect(find.text('Créer un compte'), findsOneWidget);
        expect(find.textContaining('session est terminée'), findsNothing);
        expect(await const FlutterSecureStorage().readAll(), isEmpty);
      }
    });

    testWidgets('fermer son compte demande le mot de passe', (tester) async {
      regler(tester);
      await demarrerConnecte(tester, serveur);
      await ouvrirProfil(tester);
      await toucher(tester, 'Fermer mon compte');
      await ecrire(tester, 'Mot de passe', 'faux');
      await toucher(tester, 'Fermer mon compte');
      expect(find.text('Mot de passe incorrect.'), findsOneWidget);
      expect(serveur.livreur, isNotNull);

      await ecrire(tester, 'Mot de passe', 'mot-de-passe');
      await toucher(tester, 'Fermer mon compte');
      expect(serveur.livreur, isNull);
      expect(find.text('Créer un compte'), findsOneWidget);
      expect(await const FlutterSecureStorage().readAll(), isEmpty);
    });
  });

  group('compte suspendu', () {
    testWidgets('le motif s’affiche dès la connexion', (tester) async {
      regler(tester);
      serveur
        ..inscrire()
        ..motif = 'signalements faux';
      await demarrer(tester, serveur);
      await ecrire(tester, 'Adresse email', 'kossi@exemple.tg');
      await ecrire(tester, 'Mot de passe', 'mot-de-passe');
      await toucher(tester, 'Se connecter');
      expect(find.textContaining('Motif : signalements faux'), findsOneWidget);
    });

    testWidgets('en cours d’usage, tout est bloqué jusqu’à la levée', (
      tester,
    ) async {
      regler(tester);
      await demarrerConnecte(tester, serveur);
      await ouvrirProfil(tester);
      serveur.motif = 'signalements faux';
      await toucher(tester, 'Voiture');
      expect(find.text('Compte suspendu'), findsOneWidget);
      expect(find.text('Profil'), findsNothing);
      await toucher(tester, 'Vérifier à nouveau');
      expect(find.textContaining('Motif : signalements faux'), findsOneWidget);

      serveur.motif = null;
      await toucher(tester, 'Vérifier à nouveau');
      expect(find.text('Bonjour, Kossi'), findsOneWidget);
    });

    testWidgets('on peut quand même se déconnecter', (tester) async {
      regler(tester);
      serveur.inscrire();
      await demarrerConnecte(tester, serveur);
      serveur.motif = 'signalements faux';
      await demarrer(tester, serveur);
      await toucher(tester, 'Se déconnecter');
      expect(find.text('Se connecter'), findsOneWidget);
      expect(serveur.jetons, hasLength(0));
    });
  });
}
