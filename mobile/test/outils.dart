import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:geolocator_platform_interface/geolocator_platform_interface.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile/api.dart';
import 'package:mobile/compte.dart';
import 'package:mobile/main.dart';

/// Se comporte comme l'API pour un seul livreur.
class FauxServeur {
  static const code = '123456';

  Map<String, Object?>? livreur;
  String motDePasse = 'mot-de-passe';
  final jetons = <String>{};
  final demandes = <String>[];
  Map<String, Object?>? dernierCorps;
  String? motif;
  bool enPanne = false;

  /// Un livreur déjà inscrit, avec un téléphone connecté.
  void inscrire({bool consentement = true}) => livreur = {
    'id': '1',
    'nom': 'Kossi Mensah',
    'email': 'kossi@exemple.tg',
    'engin': 'MOTO',
    'consentementGps': consentement,
    'dateConsentement': null,
  };

  Api creerApi() =>
      Api(client: MockClient(_repondre), adresse: 'http://serveur.test');

  static http.Response _json(int statut, Object corps) =>
      http.Response.bytes(utf8.encode(jsonEncode(corps)), statut);

  static http.Response _erreur(
    int statut,
    String code,
    String message, [
    Map<String, String> champs = const {},
  ]) => _json(statut, {'code': code, 'message': message, 'champs': champs});

  Future<http.Response> _repondre(http.Request demande) async {
    final chemin = '${demande.method} ${demande.url.path}';
    demandes.add(chemin);
    if (enPanne) throw http.ClientException('pas de réseau');
    final corps = demande.body.isEmpty
        ? const <String, Object?>{}
        : jsonDecode(demande.body) as Map<String, Object?>;
    dernierCorps = corps;
    http.Response ouvrir(int statut) {
      final jeton = 'jeton-${jetons.length + 1}';
      jetons.add(jeton);
      return _json(statut, {'jeton': jeton, 'livreur': livreur!});
    }

    switch (chemin) {
      case 'POST /inscription':
        if (corps['email'] == livreur?['email']) {
          return _erreur(
            409,
            'email_deja_pris',
            'Un compte existe déjà avec cette adresse email.',
          );
        }
        if (!'${corps['email']}'.contains('@')) {
          return _erreur(
            422,
            'donnees_invalides',
            'Certaines informations sont invalides.',
            {'email': 'Cette adresse email n’est pas valide.'},
          );
        }
        motDePasse = corps['motDePasse']! as String;
        livreur = {...corps, 'id': '1'}..remove('motDePasse');
        return ouvrir(201);
      case 'POST /connexion':
        if (corps['email'] != livreur?['email'] ||
            corps['motDePasse'] != motDePasse) {
          return _erreur(
            401,
            'identifiants_invalides',
            'Email ou mot de passe incorrect.',
          );
        }
        return motif == null ? ouvrir(200) : _suspendu();
      case 'POST /mot-de-passe/code':
        return http.Response('', 204);
      case 'POST /mot-de-passe':
        if (corps['code'] != code) {
          return _erreur(400, 'code_invalide', 'Ce code n’est plus valable.');
        }
        motDePasse = corps['motDePasse']! as String;
        jetons.clear();
        return http.Response('', 204);
    }

    final jeton = demande.headers['Authorization']?.replaceFirst('Bearer ', '');
    if (!jetons.contains(jeton)) {
      return _erreur(401, 'non_connecte', 'Vous devez être connecté.');
    }
    if (chemin == 'POST /deconnexion') {
      jetons.remove(jeton);
      return http.Response('', 204);
    }
    if (motif != null) return _suspendu();
    switch (chemin) {
      case 'PUT /moi':
        livreur!.addAll(corps);
      case 'PUT /moi/consentement':
        livreur!['consentementGps'] = corps['accord'];
      case 'POST /moi/fermeture':
        if (corps['motDePasse'] != motDePasse) {
          return _erreur(
            403,
            'mot_de_passe_incorrect',
            'Mot de passe incorrect.',
          );
        }
        livreur = null;
        jetons.clear();
        return http.Response('', 204);
    }
    return _json(200, livreur!);
  }

  http.Response _suspendu() => _erreur(
    403,
    'compte_suspendu',
    'Votre compte est suspendu. Motif : $motif',
  );
}

/// Le GPS du téléphone, dont on choisit la réponse.
class FauxGps extends GeolocatorPlatform {
  FauxGps(this.reponse);

  LocationPermission reponse;
  int demandes = 0;

  @override
  Future<LocationPermission> checkPermission() async =>
      reponse == LocationPermission.whileInUse && demandes == 0
      ? LocationPermission.denied
      : reponse;

  @override
  Future<LocationPermission> requestPermission() async {
    demandes++;
    return reponse;
  }
}

/// Démarre l'application comme `main()`.
Future<Compte> demarrer(WidgetTester tester, FauxServeur serveur) async {
  final compte = Compte(serveur.creerApi());
  await compte.demarrer();
  await tester.pumpWidget(Application(key: UniqueKey(), compte: compte));
  await tester.pumpAndSettle();
  return compte;
}

/// Démarre avec un livreur déjà connecté.
Future<Compte> demarrerConnecte(
  WidgetTester tester,
  FauxServeur serveur, {
  bool consentement = true,
}) async {
  serveur.inscrire(consentement: consentement);
  await Compte(serveur.creerApi())
      .connecter('kossi@exemple.tg', 'mot-de-passe');
  return demarrer(tester, serveur);
}

Future<void> chargerPolices() async {
  final police = FontLoader('Urbanist')
    ..addFont(rootBundle.load('fonts/Urbanist.ttf'));
  await police.load();
}

/// Un téléphone étroit, avec la taille de texte choisie par le livreur.
void regler(WidgetTester tester, {Size? taille, double textes = 1}) {
  tester.view
    ..devicePixelRatio = 1
    ..physicalSize = taille ?? const Size(360, 760);
  tester.platformDispatcher.textScaleFactorTestValue = textes;
  addTearDown(tester.view.reset);
  addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
}

Finder champ(String nom) => find.bySemanticsLabel(nom);

Future<void> toucher(WidgetTester tester, String texte) async {
  if (find.text(texte).evaluate().isEmpty) {
    await tester.scrollUntilVisible(
      find.text(texte),
      150,
      scrollable: find.byType(Scrollable).first,
    );
  }
  final cible = find.text(texte).last;
  await tester.ensureVisible(cible);
  await tester.pumpAndSettle();
  await tester.tap(cible);
  await tester.pumpAndSettle();
}
