import 'dart:async';
import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:geolocator/geolocator.dart' show AndroidSettings;
import 'package:geolocator_platform_interface/geolocator_platform_interface.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile/api.dart';
import 'package:mobile/carte.dart';
import 'package:mobile/compte.dart';
import 'package:mobile/main.dart';
import 'package:mobile/position.dart';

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

  /// Un Wi-Fi à péage répond à la place du serveur.
  bool portail = false;

  /// La tournée du livreur, telle que le serveur la garde.
  Map<String, Object?>? tournee;
  int _numero = 0;

  /// Erreur rendue par le prochain calcul, comme (503, 'carte_indisponible', …).
  (int, String, String)? refusCalcul;

  /// Accès constaté par le calcul, selon le nom du colis.
  final acces = <String, String>{};

  /// Où se trouve chaque colis, selon son nom (latitude, longitude).
  final endroits = <String, (double, double)>{};

  /// Retient la réponse du calcul tant qu'il n'est pas terminé.
  Completer<void>? calculRetenu;
  double? distanceRecue;

  /// Les marquages enregistrés, dans l'ordre : colis, statut et heure.
  final marquages = <(String, String, DateTime)>[];

  /// Le prochain marquage est enregistré, mais sa réponse se perd.
  bool reponsePerdue = false;

  /// Les signalements reçus, et si le prochain est confirmé par assez d'autres.
  final signalements = <Map<String, Object?>>[];
  bool confirme = false;

  /// La rue trouvée sous le doigt.
  final rue = <String, Object?>{
    'id': 'r1',
    'nomVoie': 'Rue Kokéti',
    'etat': 'PRATICABLE',
    'interditeMoto': false,
    'interditeVoiture': false,
    'traceGeoJson': {
      'type': 'MultiLineString',
      'coordinates': [
        [
          [1.211, 6.138],
          [1.213, 6.138],
        ],
      ],
    },
  };

  /// Erreur rendue quand le livreur touche la carte.
  (int, String, String)? refusRue;

  /// Les tournées terminées, de la plus récente à la plus ancienne.
  final passees = <Map<String, Object?>>[];

  /// Retarde la réponse à cette recherche.
  final retards = <String, Duration>{};

  List<Map<String, Object?>> get points =>
      (tournee?['points'] as List?)?.cast() ?? [];

  void preparerTournee(List<String> noms) {
    tournee = _nouvelleTournee();
    for (final nom in noms) {
      points.add(_nouveauPoint(nom));
    }
  }

  Map<String, Object?> _nouvelleTournee() => {
    'id': 't${++_numero}',
    'statut': 'EN_PREPARATION',
    'engin': livreur!['engin'],
    'points': <Map<String, Object?>>[],
    'itineraire': null,
  };

  Map<String, Object?> _nouveauPoint(String nom, [bool urgent = false]) => {
    'id': 'p${++_numero}',
    'libelleRepere': nom,
    'latitude': endroits[nom]?.$1 ?? 6.13,
    'longitude': endroits[nom]?.$2 ?? 1.22,
    'priorite': urgent ? 'URGENT' : 'NON_URGENT',
    'rangPassage': null,
    'acces': null,
    'statut': 'A_LIVRER',
  };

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
    if (portail) return http.Response('<html>Payez ici</html>', 404);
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
    if (demande.url.path.startsWith('/moi')) return _json(200, livreur!);
    return _repondreTournee(demande, chemin, corps);
  }

  Future<http.Response> _repondreTournee(
    http.Request demande,
    String chemin,
    Map<String, Object?> corps,
  ) async {
    switch (chemin) {
      case 'GET /lieux':
        final cherche = demande.url.queryParameters['recherche']!;
        if (retards[cherche] case final retard?) await Future.delayed(retard);
        return _json(200, [
          for (final nom in const ['Assigamé', 'Pharmacie Dékon', 'Dékon'])
            if (nom.toLowerCase().contains(cherche.toLowerCase()))
              {
                'nom': nom,
                'categorie': 'Marché',
                'latitude': 6.13,
                'longitude': 1.22,
              },
          if (cherche.startsWith('Lieu'))
            {
              'nom': cherche,
              'categorie': 'Commerce',
              'latitude': 6.13,
              'longitude': 1.22,
            },
        ]);
      case 'POST /routes/proche':
        if (refusRue case (final statut, final code, final message)) {
          return _erreur(statut, code, message);
        }
        return _json(200, rue);
      case 'POST /signalements':
        signalements.add(corps);
        if (confirme && corps['type'] == 'ROUTE_DEGRADEE') {
          rue['etat'] = 'DEGRADEE';
          (tournee!['routesEcartees']! as List).add(rue);
        }
        return _json(201, {
          'statut': confirme ? 'VALIDE' : 'EN_ATTENTE',
          'route': rue,
        });
      case 'GET /tournees':
        final page = int.parse(demande.url.queryParameters['page'] ?? '1');
        return _json(200, {
          'nombreTournees': passees.length,
          'totalLivres': 1204,
          'distanceTotaleKm': 2318.4,
          'tournees': [...passees.skip((page - 1) * 20).take(20)],
        });
      case 'POST /tournees':
        return _json(201, tournee = _nouvelleTournee());
    }
    final passee = passees
        .where((t) => chemin == 'GET /tournees/${t['id']}')
        .firstOrNull;
    if (passee != null) return _json(200, passee);
    if (chemin.endsWith('/distance')) {
      distanceRecue = (corps['distanceParcourueKm']! as num).toDouble();
      return _json(200, {'statut': 'ARCHIVEE'});
    }
    if (chemin.endsWith('/statut') && tournee != null) {
      return _marquer(demande.url.pathSegments.reversed.elementAt(1), corps);
    }
    if (tournee == null || tournee!['statut'] == 'ARCHIVEE') {
      return _erreur(
        404,
        'aucune_tournee_en_cours',
        'Vous n’avez pas de tournée en cours.',
      );
    }
    if (chemin == 'GET /tournees/en-cours') return _json(200, tournee!);
    if (chemin.endsWith('/calcul')) {
      final reponse = _calculer(corps);
      await calculRetenu?.future;
      return reponse;
    }
    if (chemin.endsWith('/points')) {
      points.add(
        _nouveauPoint(
          corps['libelleRepere']! as String,
          corps['priorite'] == 'URGENT',
        ),
      );
      return _json(201, points.last);
    }
    final id = demande.url.pathSegments.last;
    final point = points.firstWhere((p) => p['id'] == id);
    if (demande.method == 'DELETE') {
      points.remove(point);
      _archiver();
      return _json(200, tournee!);
    }
    if (point['priorite'] != corps['priorite']) {
      point.addAll({'rangPassage': null, 'acces': null});
    }
    point.addAll(corps);
    return _json(200, point);
  }

  /// Renvoyer le même statut ne change rien, même après l'archivage.
  http.Response _marquer(String id, Map<String, Object?> corps) {
    final point = points.where((p) => p['id'] == id).firstOrNull;
    if (point == null) {
      return _erreur(404, 'point_introuvable', 'Ce colis n’existe plus.');
    }
    if (point['statut'] != corps['statut']) {
      if (tournee!['statut'] == 'ARCHIVEE') {
        return _erreur(409, 'tournee_archivee', 'Cette tournée est terminée.');
      }
      point['statut'] = corps['statut'];
      marquages.add((
        point['libelleRepere']! as String,
        corps['statut']! as String,
        DateTime.parse(corps['marqueLe']! as String),
      ));
      _archiver();
    }
    if (reponsePerdue) {
      reponsePerdue = false;
      throw http.ClientException('réponse perdue');
    }
    return _json(200, tournee!);
  }

  void _archiver() {
    if (points.isNotEmpty && points.every((p) => p['statut'] != 'A_LIVRER')) {
      tournee!['statut'] = 'ARCHIVEE';
    }
  }

  http.Response _calculer(Map<String, Object?> depart) {
    if (refusCalcul case (final statut, final code, final message)) {
      return _erreur(statut, code, message);
    }
    final ordre =
        [
          ...points.where((p) => p['priorite'] == 'URGENT'),
          ...points.where((p) => p['priorite'] != 'URGENT'),
        ].where((p) => p['statut'] == 'A_LIVRER').where((p) {
          p['acces'] = acces[p['libelleRepere']] ?? 'NORMAL';
          p['rangPassage'] = null;
          return p['acces'] != 'INACCESSIBLE';
        }).toList();
    final faits = points.where((p) => p['statut'] != 'A_LIVRER').length;
    for (final (i, point) in ordre.indexed) {
      point['rangPassage'] = faits + i + 1;
    }
    List<Object?> lieu(Map<String, Object?> p) => [
      p['longitude'],
      p['latitude'],
    ];
    tournee!
      ..['engin'] = livreur!['engin']
      ..['statut'] = 'EN_COURS'
      ..['ecartMaxMetres'] = 50
      ..['routesEcartees'] = <Map<String, Object?>>[
        {
          'traceGeoJson': {
            'type': 'MultiLineString',
            'coordinates': [
              [
                [1.2, 6.14],
                [1.21, 6.14],
              ],
            ],
          },
        },
      ]
      ..['itineraire'] = {
        'distanceKm': 12.37,
        'dureeMin': 95,
        'traceGeoJson': {
          'type': 'FeatureCollection',
          'features': [
            for (final (i, point) in ordre.indexed)
              {
                'geometry': {
                  'type': 'LineString',
                  'coordinates': [
                    lieu(i == 0 ? depart : ordre[i - 1]),
                    lieu(point),
                  ],
                },
                'properties': {
                  'pointId': point['id'],
                  'distanceKm': 1.5,
                  'dureeMin': 10,
                },
              },
          ],
        },
      };
    return _json(200, tournee!);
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
  bool allume = true;
  bool exact = true;
  bool trouve = true;

  /// Refuse la fenêtre « précision de la position » de Google.
  bool sansGoogle = false;

  /// Laisse cette fenêtre ouverte, sans y répondre.
  bool ignoreGoogle = false;

  /// Combien de fois cette fenêtre s'est ouverte.
  int fenetresGoogle = 0;
  int reglagesOuverts = 0;

  double latitude = 6.137;
  double longitude = 1.212;
  DateTime _heure = DateTime(2026, 12, 26, 9);
  StreamController<Position>? _flux;

  /// Le téléphone suit-il la position en ce moment ?
  bool get suivi => _flux?.hasListener ?? false;

  Position _position(double precision) => Position(
    latitude: latitude,
    longitude: longitude,
    timestamp: _heure,
    accuracy: precision,
    altitude: 0,
    altitudeAccuracy: 0,
    heading: 0,
    headingAccuracy: 0,
    speed: 0,
    speedAccuracy: 0,
  );

  /// Le livreur est arrivé ici, [apres] sa position d'avant.
  void aller(
    double latitude,
    double longitude, {
    Duration apres = const Duration(seconds: 30),
    double precision = 8,
  }) {
    this.latitude = latitude;
    this.longitude = longitude;
    _heure = _heure.add(apres);
    if (suivi) _flux!.add(_position(precision));
  }

  void couper() {
    allume = false;
    _flux!.addError(const LocationServiceDisabledException());
  }

  @override
  Stream<Position> getPositionStream({LocationSettings? locationSettings}) {
    final flux = _flux = StreamController<Position>();
    if (sansGoogle &&
        !(locationSettings! as AndroidSettings).forceLocationManager) {
      fenetresGoogle++;
      flux.addError(const LocationServiceDisabledException());
    } else if (trouve &&
        (!ignoreGoogle ||
            (locationSettings! as AndroidSettings).forceLocationManager)) {
      flux.add(_position(8));
    }
    return flux.stream;
  }

  @override
  Future<LocationPermission> checkPermission() async =>
      reponse == LocationPermission.whileInUse && demandes == 0
      ? LocationPermission.denied
      : reponse;

  @override
  Future<bool> isLocationServiceEnabled() async => allume;

  @override
  Future<LocationAccuracyStatus> getLocationAccuracy() async =>
      exact ? LocationAccuracyStatus.precise : LocationAccuracyStatus.reduced;

  @override
  Future<Position> getCurrentPosition({
    LocationSettings? locationSettings,
  }) async {
    if (!trouve) throw TimeoutException('pas de signal');
    if (sansGoogle &&
        !(locationSettings is AndroidSettings &&
            locationSettings.forceLocationManager)) {
      fenetresGoogle++;
      throw const LocationServiceDisabledException();
    }
    return _position(8);
  }

  @override
  Future<bool> openLocationSettings() async => ++reglagesOuverts > 0;

  @override
  Future<bool> openAppSettings() async => ++reglagesOuverts > 0;

  @override
  Future<LocationPermission> requestPermission() async {
    demandes++;
    return reponse;
  }
}

/// Une tuile vide, sans Internet.
class SansTuiles extends TileProvider {
  /// Combien de tuiles la carte a demandées.
  static int demandees = 0;

  @override
  ImageProvider getImage(TileCoordinates coordinates, TileLayer options) {
    demandees++;
    return MemoryImage(
      base64Decode('R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7'),
    );
  }
}

/// Démarre l'application comme `main()`.
Future<Compte> demarrer(WidgetTester tester, FauxServeur serveur) async {
  relirePosition();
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

/// Laisse passer un essai automatique de reconnexion.
Future<void> attendreEssai(WidgetTester tester) async {
  await tester.pump(const Duration(seconds: 16));
  await tester.pumpAndSettle();
}

Future<void> chargerPolices() async {
  final police = FontLoader('Urbanist')
    ..addFont(rootBundle.load('fonts/Urbanist.ttf'));
  await police.load();
  CarteLome.fabriquerTuiles = SansTuiles.new;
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
