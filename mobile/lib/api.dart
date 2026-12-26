import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';

/// Erreur prête à montrer : le message est toujours en français.
class ErreurApi implements Exception {
  const ErreurApi(
    this.code,
    this.message, {
    this.statut,
    this.champs = const {},
  });

  final String code;
  final String message;

  /// Vide quand le serveur n'a pas répondu.
  final int? statut;

  /// Message par champ de formulaire, sous le nom utilisé par l'API.
  final Map<String, String> champs;

  bool get horsConnexion => code == 'hors_connexion';

  // Sans le message : cette ligne peut finir dans le journal du téléphone.
  @override
  String toString() => 'ErreurApi($code, statut: $statut)';
}

/// Seul contact de l'application avec le serveur.
class Api {
  Api({http.Client? client, String? adresse})
    : _client = client ?? http.Client(),
      _adresse = Uri.parse(adresse ?? adresseParDefaut());

  static const _cleJeton = 'jeton';
  static const _coffre = FlutterSecureStorage();

  final http.Client _client;
  final Uri _adresse;
  String? _jeton;

  /// Change quand le livreur se connecte, se déconnecte ou perd sa session.
  final connecte = ValueNotifier(false);

  static Api de(BuildContext context) =>
      context.getInheritedWidgetOfExactType<FournisseurApi>()!.api;

  static String adresseParDefaut() {
    const choisie = String.fromEnvironment('API_URL');
    if (choisie.isNotEmpty) {
      // Le jeton et la position ne circulent jamais en clair hors des essais.
      if (kReleaseMode && !choisie.startsWith('https://')) {
        throw StateError('API_URL doit commencer par https://');
      }
      return choisie;
    }
    if (kReleaseMode) throw StateError('API_URL manque à la compilation');
    // Dans l'émulateur, localhost est le téléphone et 10.0.2.2 l'ordinateur.
    return !kIsWeb && defaultTargetPlatform == TargetPlatform.android
        ? 'http://10.0.2.2:8000'
        : 'http://localhost:8000';
  }

  /// Relit le jeton gardé dans le téléphone. À appeler une fois, au démarrage.
  Future<void> demarrer() async {
    try {
      _jeton = await _coffre.read(key: _cleJeton);
    } on PlatformException {
      // Coffre illisible, par exemple après une restauration du téléphone.
      await _effacerDuCoffre();
    }
    connecte.value = _jeton != null;
  }

  Future<void> garderJeton(String jeton) async {
    _jeton = jeton;
    try {
      await _coffre.write(key: _cleJeton, value: jeton);
    } on PlatformException {
      // Le livreur reste connecté jusqu'à la fermeture de l'application.
    }
    connecte.value = true;
  }

  Future<void> oublierJeton() async {
    _jeton = null;
    connecte.value = false;
    await _effacerDuCoffre();
  }

  Future<void> _effacerDuCoffre() async {
    try {
      await _coffre.delete(key: _cleJeton);
    } on PlatformException {
      // Rien de plus à faire : le jeton n'est déjà plus utilisé.
    }
  }

  /// Envoie une demande et rend le JSON reçu, ou `null` si la réponse est vide.
  ///
  /// Une position passe toujours dans [corps], jamais dans [recherche].
  Future<Object?> envoyer(
    String methode,
    String chemin, {
    Object? corps,
    Map<String, String>? recherche,
    Duration delai = const Duration(seconds: 15),
  }) async {
    final jeton = _jeton;
    final demande = http.Request(
      methode,
      _adresse.replace(
        path: '${_adresse.path.replaceFirst(RegExp(r'/$'), '')}$chemin',
        queryParameters: recherche,
      ),
    );
    if (jeton != null) demande.headers['Authorization'] = 'Bearer $jeton';
    if (corps != null) {
      demande.headers['Content-Type'] = 'application/json';
      demande.body = jsonEncode(corps);
    }

    final http.Response reponse;
    try {
      reponse = await _client
          .send(demande)
          .then(http.Response.fromStream)
          .timeout(delai);
    } on TimeoutException {
      throw const ErreurApi(
        'hors_connexion',
        'Le serveur met trop de temps à répondre. Vérifiez votre réseau, '
            'puis réessayez.',
      );
    } on Exception {
      // Pas de réseau, serveur éteint, ou Wi-Fi qui intercepte la connexion.
      throw const ErreurApi(
        'hors_connexion',
        'Impossible de joindre le serveur. Vérifiez votre réseau, '
            'puis réessayez.',
      );
    }

    if (reponse.statusCode >= 200 && reponse.statusCode < 300) {
      return reponse.bodyBytes.isEmpty ? null : _lire(reponse);
    }
    // Session expirée ou fermée, sauf si un nouveau jeton est arrivé entre-temps.
    if (reponse.statusCode == 401 && jeton != null && jeton == _jeton) {
      await oublierJeton();
    }
    throw _erreur(reponse);
  }

  /// Vérifie que l'API répond et qu'elle joint sa base.
  Future<void> verifierSante() => envoyer('GET', '/sante');

  Object? _lire(http.Response reponse) {
    try {
      return jsonDecode(utf8.decode(reponse.bodyBytes));
    } on FormatException {
      throw ErreurApi(
        'reponse_illisible',
        'Le serveur a envoyé une réponse inattendue. Réessayez plus tard.',
        statut: reponse.statusCode,
      );
    }
  }

  ErreurApi _erreur(http.Response reponse) {
    if (_lire(reponse) case {
      'code': final String code,
      'message': final String message,
      'champs': final Map<String, Object?> champs,
    }) {
      return ErreurApi(
        code,
        message,
        statut: reponse.statusCode,
        champs: {
          for (final MapEntry(:key, :value) in champs.entries) key: '$value',
        },
      );
    }
    return ErreurApi(
      'erreur',
      'La demande n’a pas pu être traitée. Réessayez plus tard.',
      statut: reponse.statusCode,
    );
  }
}

/// Donne la même [Api] à tous les écrans : `Api.de(context)`.
class FournisseurApi extends InheritedWidget {
  const FournisseurApi({super.key, required this.api, required super.child});

  final Api api;

  @override
  bool updateShouldNotify(FournisseurApi ancien) => api != ancien.api;
}
