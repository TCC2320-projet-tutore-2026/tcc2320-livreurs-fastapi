import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'compte.dart';

enum StatutLivraison {
  aLivrer('A_LIVRER'),
  livre('LIVRE'),
  clientAbsent('CLIENT_ABSENT');

  const StatutLivraison(this.code);

  final String code;

  static StatutLivraison lire(Object? code) =>
      values.firstWhere((s) => s.code == code);
}

/// Ce que le dernier calcul a constaté devant un point.
enum Acces {
  normal('NORMAL'),
  routeDegradee('ROUTE_DEGRADEE'),
  inaccessible('INACCESSIBLE');

  const Acces(this.code);

  final String code;

  static Acces? lire(Object? code) =>
      code == null ? null : values.firstWhere((a) => a.code == code);
}

@immutable
class PointLivraison {
  const PointLivraison({
    required this.id,
    required this.libelle,
    required this.latitude,
    required this.longitude,
    required this.urgent,
    required this.rang,
    required this.acces,
    required this.statut,
  });

  factory PointLivraison.lire(Object? json) {
    final valeurs = json! as Map<String, Object?>;
    return PointLivraison(
      id: valeurs['id']! as String,
      libelle: valeurs['libelleRepere']! as String,
      latitude: (valeurs['latitude']! as num).toDouble(),
      longitude: (valeurs['longitude']! as num).toDouble(),
      urgent: valeurs['priorite'] == 'URGENT',
      rang: valeurs['rangPassage'] as int?,
      acces: Acces.lire(valeurs['acces']),
      statut: StatutLivraison.lire(valeurs['statut']),
    );
  }

  final String id;
  final String libelle;
  final double latitude;
  final double longitude;
  final bool urgent;

  /// `null` tant que le point n'a pas de place dans l'ordre de passage.
  final int? rang;

  /// `null` si le point n'était pas dans le dernier calcul.
  final Acces? acces;
  final StatutLivraison statut;

  bool get aLivrer => statut == StatutLivraison.aLivrer;
}

@immutable
class Itineraire {
  const Itineraire({
    required this.distanceKm,
    required this.dureeMin,
    required this.points,
  });

  factory Itineraire.lire(Object? json) {
    final valeurs = json! as Map<String, Object?>;
    final trace = valeurs['traceGeoJson']! as Map<String, Object?>;
    return Itineraire(
      distanceKm: (valeurs['distanceKm']! as num).toDouble(),
      dureeMin: valeurs['dureeMin']! as int,
      points: {
        for (final etape in trace['features']! as List<Object?>)
          if (etape case {'properties': {'pointId': final String id}}) id,
      },
    );
  }

  final double distanceKm;
  final int dureeMin;

  /// Identifiants des points visités.
  final Set<String> points;
}

@immutable
class Tournee {
  const Tournee({
    required this.id,
    required this.engin,
    required this.points,
    this.itineraire,
  });

  factory Tournee.lire(Object? json) {
    final valeurs = json! as Map<String, Object?>;
    final itineraire = valeurs['itineraire'];
    return Tournee(
      id: valeurs['id']! as String,
      engin: Engin.lire(valeurs['engin']),
      points: _ranger([
        for (final point in valeurs['points']! as List<Object?>)
          PointLivraison.lire(point),
      ]),
      itineraire: itineraire == null ? null : Itineraire.lire(itineraire),
    );
  }

  final String id;
  final Engin engin;

  /// Dans l'ordre de passage, puis ceux qui n'ont pas encore de place. Un colis
  /// modifié reste où il est jusqu'au prochain calcul.
  final List<PointLivraison> points;
  final Itineraire? itineraire;

  static List<PointLivraison> _ranger(List<PointLivraison> points) => [
    ...points.where((p) => p.rang != null).toList()
      ..sort((a, b) => a.rang!.compareTo(b.rang!)),
    ...points.where((p) => p.rang == null),
  ];

  Iterable<PointLivraison> get restants => points.where((p) => p.aLivrer);

  int get livres =>
      points.where((p) => p.statut == StatutLivraison.livre).length;

  /// Le dernier calcul tient-il compte de tous les changements ?
  bool aJour(Engin enginActuel) =>
      engin == enginActuel &&
      restants.every((p) => p.acces != null) &&
      (itineraire?.points ?? const {}).every(
        (id) => points.any((p) => p.id == id),
      );

  Tournee avec({List<PointLivraison>? points}) => Tournee(
    id: id,
    engin: engin,
    points: points ?? this.points,
    itineraire: itineraire,
  );
}

@immutable
class Totaux {
  const Totaux({required this.colisLivres, required this.distanceKm});

  final int colisLivres;
  final double distanceKm;
}

/// Un lieu repère proposé par la recherche.
@immutable
class Lieu {
  const Lieu({
    required this.nom,
    required this.categorie,
    required this.latitude,
    required this.longitude,
  });

  factory Lieu.lire(Object? json) {
    final valeurs = json! as Map<String, Object?>;
    return Lieu(
      nom: valeurs['nom']! as String,
      categorie: valeurs['categorie']! as String,
      latitude: (valeurs['latitude']! as num).toDouble(),
      longitude: (valeurs['longitude']! as num).toDouble(),
    );
  }

  final String nom;
  final String categorie;
  final double latitude;
  final double longitude;
}

/// La tournée du moment et les totaux du livreur (SS2).
class Tournees extends ChangeNotifier {
  Tournees(this.api);

  final Api api;
  Tournee? _enCours;
  Totaux? _totaux;
  bool _chargee = false;

  /// Avance à chaque changement : une lecture partie avant ne l'écrase pas.
  int _version = 0;

  /// Avance à chaque déconnexion.
  int _session = 0;

  static Tournees de(BuildContext context) => context
      .dependOnInheritedWidgetOfExactType<FournisseurTournees>()!
      .notifier!;

  Tournee? get enCours => _enCours;
  Totaux? get totaux => _totaux;

  /// Faux tant que le serveur n'a pas dit s'il y a une tournée.
  bool get chargee => _chargee;

  Future<void> charger() async {
    final version = _version;
    final recue = await _lireEnCours();
    if (version != _version) return;
    _enCours = recue;
    _chargee = true;
    notifyListeners();
  }

  Future<Tournee?> _lireEnCours() async {
    try {
      return Tournee.lire(await api.envoyer('GET', '/tournees/en-cours'));
    } on ErreurApi catch (e) {
      if (e.code == 'aucune_tournee_en_cours') return null;
      rethrow;
    }
  }

  Future<void> chargerTotaux() async {
    final session = _session;
    if (await api.envoyer('GET', '/tournees')
        case {
          'totalLivres': final int colis,
          'distanceTotaleKm': final num distance,
        }
        when session == _session) {
      _totaux = Totaux(colisLivres: colis, distanceKm: distance.toDouble());
      notifyListeners();
    }
  }

  /// La tournée s'ouvre avec son premier colis : aucune ne reste vide.
  Future<void> ajouter({
    required String libelle,
    required double latitude,
    required double longitude,
    required bool urgent,
  }) => _changer(() async {
    final tournee = _enCours ?? await _ouvrir();
    final point = PointLivraison.lire(
      await api.envoyer(
        'POST',
        '/tournees/${tournee.id}/points',
        corps: {
          'libelleRepere': libelle,
          'latitude': latitude,
          'longitude': longitude,
          'priorite': _priorite(urgent),
        },
      ),
    );
    _remplacer(tournee.id, (t) => t.avec(points: [...t.points, point]));
  });

  Future<Tournee> _ouvrir() async {
    final session = _session;
    Tournee? ouverte;
    try {
      ouverte = Tournee.lire(await api.envoyer('POST', '/tournees'));
    } on ErreurApi catch (e) {
      // Ouverte depuis un autre téléphone, ou réponse perdue en route.
      if (e.code != 'tournee_deja_ouverte') rethrow;
      ouverte = await _lireEnCours();
      if (ouverte == null) rethrow;
    }
    if (session == _session) {
      _version++;
      _enCours = ouverte;
      _chargee = true;
    }
    return ouverte;
  }

  Future<void> modifier(
    PointLivraison point, {
    String? libelle,
    bool? urgent,
  }) => _changer(() async {
    final id = _enCours!.id;
    final recu = PointLivraison.lire(
      await api.envoyer(
        'PUT',
        '/tournees/$id/points/${point.id}',
        corps: {
          'libelleRepere': libelle ?? point.libelle,
          'priorite': _priorite(urgent ?? point.urgent),
        },
      ),
    );
    _remplacer(
      id,
      (t) => t.avec(
        points: [for (final p in t.points) p.id == recu.id ? recu : p],
      ),
    );
  });

  /// Rend vrai si la tournée s'est terminée : il ne restait que ce colis.
  Future<bool> retirer(PointLivraison point) => _changer(() async {
    final id = _enCours!.id;
    final etat = await api.envoyer(
      'DELETE',
      '/tournees/$id/points/${point.id}',
    );
    final finie = etat is Map && etat['statut'] == 'ARCHIVEE';
    _remplacer(
      id,
      (t) => finie
          ? null
          : t.avec(points: [...t.points.where((p) => p.id != point.id)]),
    );
    return finie;
  });

  /// Demande au serveur l'ordre de passage, depuis la position donnée (EF7.1).
  Future<void> calculer({
    required double latitude,
    required double longitude,
  }) => _changer(() async {
    final id = _enCours!.id;
    final recue = Tournee.lire(
      await api.envoyer(
        'POST',
        '/tournees/$id/calcul',
        corps: {'latitude': latitude, 'longitude': longitude},
        // Jusqu'à 10 s de calcul, plus un réseau mobile lent.
        delai: const Duration(seconds: 45),
      ),
    );
    _remplacer(id, (_) => recue);
  });

  Future<List<Lieu>> chercher(String texte) async => [
    for (final lieu
        in (await api.envoyer(
              'GET',
              '/lieux',
              recherche: {'recherche': texte},
            ))!
            as List<Object?>)
      Lieu.lire(lieu),
  ];

  /// Nom de la rue touchée, ou `null` si elle n'en a pas ou si la carte manque.
  Future<String?> nommerRue(double latitude, double longitude) async {
    try {
      final rue = await api.envoyer(
        'POST',
        '/routes/proche',
        corps: {'latitude': latitude, 'longitude': longitude},
      );
      return rue is Map ? rue['nomVoie'] as String? : null;
    } on ErreurApi {
      return null;
    }
  }

  /// À la déconnexion : le livreur suivant ne voit rien du précédent.
  void oublier() {
    _version++;
    _session++;
    _enCours = null;
    _totaux = null;
    _chargee = false;
    notifyListeners();
  }

  static String _priorite(bool urgent) => urgent ? 'URGENT' : 'NON_URGENT';

  void _remplacer(String id, Tournee? Function(Tournee) nouvelle) {
    // La réponse arrive trop tard si le livreur s'est déconnecté entre-temps.
    final actuelle = _enCours;
    if (actuelle == null || actuelle.id != id) return;
    _version++;
    _enCours = nouvelle(actuelle);
    notifyListeners();
  }

  Future<R> _changer<R>(Future<R> Function() action) async {
    try {
      return await action();
    } on ErreurApi catch (e) {
      // Ce que le téléphone montre n'est plus ce que le serveur a gardé.
      if (e.statut == 404 || e.statut == 409 || e.horsConnexion) {
        await charger().catchError((_) {}, test: (e) => e is ErreurApi);
      }
      rethrow;
    }
  }
}

/// Donne les mêmes [Tournees] à tous les écrans : `Tournees.de(context)`.
class FournisseurTournees extends InheritedNotifier<Tournees> {
  const FournisseurTournees({
    super.key,
    required Tournees tournees,
    required super.child,
  }) : super(notifier: tournees);
}
