import 'dart:convert';
import 'dart:math' as math;

import 'package:latlong2/latlong.dart';

import 'coffre.dart';
import 'tournee.dart';

/// Une position lue par le téléphone.
class Releve {
  const Releve(this.position, {required this.precisionM, required this.heure});

  final LatLng position;
  final double precisionM;
  final DateTime heure;
}

const _metresParDegre = 111195.0;

/// Position de [point] en mètres, vue de [origine]. Exact à l'échelle de Lomé.
(double, double) _vers(LatLng origine, LatLng point) => (
  (point.longitude - origine.longitude) *
      math.cos(origine.latitude * math.pi / 180) *
      _metresParDegre,
  (point.latitude - origine.latitude) * _metresParDegre,
);

double metresEntre(LatLng a, LatLng b) {
  final (x, y) = _vers(a, b);
  return math.sqrt(x * x + y * y);
}

/// Où en est le livreur sur une étape du chemin.
class Avancee {
  const Avancee({
    required this.ecartM,
    required this.resteM,
    required this.part,
    required this.devant,
  });

  /// Projette [position] sur [ligne].
  factory Avancee.sur(List<LatLng> ligne, LatLng position) {
    var ecart = double.infinity;
    var segment = 0;
    var proche = ligne.first;
    for (var i = 0; i < ligne.length - 1; i++) {
      final (ax, ay) = _vers(position, ligne[i]);
      final (bx, by) = _vers(position, ligne[i + 1]);
      final (dx, dy) = (bx - ax, by - ay);
      final carre = dx * dx + dy * dy;
      final t = carre == 0
          ? 0.0
          : (-(ax * dx + ay * dy) / carre).clamp(0.0, 1.0);
      final (x, y) = (ax + t * dx, ay + t * dy);
      final distance = math.sqrt(x * x + y * y);
      if (distance < ecart) {
        ecart = distance;
        segment = i;
        final (a, b) = (ligne[i], ligne[i + 1]);
        proche = LatLng(
          a.latitude + t * (b.latitude - a.latitude),
          a.longitude + t * (b.longitude - a.longitude),
        );
      }
    }
    if (ligne.length == 1) ecart = metresEntre(position, proche);
    final devant = [proche, ...ligne.skip(segment + 1)];
    final reste = longueur(devant);
    final total = longueur(ligne);
    return Avancee(
      ecartM: ecart,
      resteM: reste,
      part: total == 0 ? 0 : (ecart + reste) / total,
      devant: devant,
    );
  }

  /// Distance entre le livreur et le chemin.
  final double ecartM;

  /// Distance jusqu'à la fin de l'étape, le long du chemin.
  final double resteM;

  /// Ce qu'il reste à faire, retour au chemin compris.
  double get aFaireM => ecartM + resteM;

  /// La même chose, rapportée à la longueur de l'étape.
  final double part;

  /// Le chemin encore à suivre.
  final List<LatLng> devant;

  static double longueur(List<LatLng> ligne) {
    var total = 0.0;
    for (var i = 0; i < ligne.length - 1; i++) {
      total += metresEntre(ligne[i], ligne[i + 1]);
    }
    return total;
  }
}

/// Constate que le livreur a quitté le chemin (EF3.3, RG8).
class Ecart {
  static const _constats = 3;
  int _suite = 0;

  bool get quitte => _suite >= _constats;

  void oublier() => _suite = 0;

  /// [depart] est l'arrêt d'avant, ou l'endroit où le calcul a été demandé.
  void constater({
    required Releve releve,
    required Etape etape,
    required LatLng arrivee,
    required LatLng? depart,
    required int ecartMaxM,
  }) {
    // Une position trop floue ne prouve rien, ni dans un sens ni dans l'autre.
    if (releve.precisionM > ecartMaxM) return;
    final ici = releve.position;
    // Le chemin s'arrête à la rue : le livreur finit à pied, jusqu'à la porte.
    bool devantLaPorte(LatLng? arret, LatLng rue) =>
        arret != null &&
        metresEntre(ici, arret) <= metresEntre(arret, rue) + ecartMaxM;
    final dehors =
        Avancee.sur(etape.ligne, ici).ecartM > ecartMaxM &&
        !devantLaPorte(arrivee, etape.ligne.last) &&
        !devantLaPorte(depart, etape.ligne.first);
    _suite = dehors ? _suite + 1 : 0;
  }
}

/// Additionne la distance parcourue pendant la tournée.
///
/// Seul le total part au serveur, à la fin (EF8.2) : la suite des positions
/// n'est ni envoyée ni gardée. La dernière position reste dans le stockage
/// chiffré, pour rattraper ce qui a été roulé application fermée.
class Compteur {
  static const _cle = 'distance';

  /// Un piéton ou un moteur fait moins de 160 km/h dans Lomé.
  static const _vitesseMaxMs = 45.0;
  static const _precisionMaxM = 50.0;

  String? _tournee;
  double _metres = 0;
  Releve? _ancre;
  int _sauts = 0;
  double _garde = 0;
  bool _lu = false;

  /// Totaux de tournées terminées que le serveur n'a pas encore reçus, en km.
  final enAttente = <String, double>{};

  String? get tournee => _tournee;
  double get km => _metres / 1000;

  Future<void> lire() async {
    if (_lu) return;
    final texte = await Coffre.lire(_cle);
    if (_lu) return;
    _lu = true;
    if (texte == null) return;
    try {
      final valeurs = jsonDecode(texte) as Map<String, Object?>;
      _tournee = valeurs['tournee'] as String?;
      _garde = _metres = (valeurs['metres']! as num).toDouble();
      for (final MapEntry(:key, :value)
          in (valeurs['enAttente']! as Map<String, Object?>).entries) {
        enAttente[key] = (value! as num).toDouble();
      }
      if (valeurs['ancre'] case [
        final num latitude,
        final num longitude,
        final num precision,
        final int heure,
      ]) {
        _ancre = Releve(
          LatLng(latitude.toDouble(), longitude.toDouble()),
          precisionM: precision.toDouble(),
          heure: DateTime.fromMillisecondsSinceEpoch(heure),
        );
      }
    } on Object {
      // Illisible : le compte repart de zéro, la tournée n'en souffre pas.
      await Coffre.effacer(_cle);
    }
  }

  /// Compte pour cette tournée ; celle d'avant, si elle est autre, est finie.
  void ouvrir(String tournee) {
    if (_tournee == tournee) return;
    finir();
    _tournee = tournee;
    // Crue terminée, puis rouverte : le total reprend où il en était.
    _garde = _metres = (enAttente.remove(tournee) ?? 0) * 1000;
  }

  void finir() {
    if (_tournee case final id? when _metres > 0) {
      enAttente[id] = double.parse(km.toStringAsFixed(2));
    }
    _tournee = null;
    _garde = _metres = 0;
    _ancre = null;
    _sauts = 0;
  }

  /// À la déconnexion : le total reste, la position s'efface.
  Future<void> oublierPosition() async {
    await lire();
    _ancre = null;
    await garder();
  }

  /// Ajoute le chemin fait depuis la position d'avant. Après une coupure, on
  /// suppose que le livreur a suivi l'[etape] s'il est encore dessus.
  void ajouter(Releve releve, {Etape? etape, int ecartMaxM = 0}) {
    if (_tournee == null || releve.precisionM > _precisionMaxM) return;
    final ancre = _ancre;
    if (ancre == null) {
      _ancre = releve;
      return;
    }
    var metres = metresEntre(ancre.position, releve.position);
    // À l'arrêt, le GPS bouge tout seul de quelques mètres.
    if (metres < math.max(10, math.max(ancre.precisionM, releve.precisionM))) {
      return;
    }
    final secondes = math.max(
      1,
      releve.heure.difference(ancre.heure).inMilliseconds / 1000,
    );
    if (metres / secondes > _vitesseMaxMs) {
      // Un saut du GPS. S'il dure, c'est la position d'avant qui était fausse.
      if (++_sauts >= 3) {
        _sauts = 0;
        _ancre = releve;
      }
      return;
    }
    if (secondes > 60 && etape != null) {
      final avant = Avancee.sur(etape.ligne, ancre.position);
      final apres = Avancee.sur(etape.ligne, releve.position);
      if (avant.ecartM <= ecartMaxM && apres.ecartM <= ecartMaxM) {
        metres = math.max(metres, (avant.resteM - apres.resteM).abs());
      }
    }
    _sauts = 0;
    _metres += metres;
    _ancre = releve;
  }

  /// Écrit de temps en temps : le téléphone peut fermer l'application.
  Future<void> garderSiBesoin() async {
    if (_metres - _garde >= 100) await garder();
  }

  Future<void> garder() async {
    _garde = _metres;
    if (_tournee == null && enAttente.isEmpty) return Coffre.effacer(_cle);
    final ancre = _ancre;
    await Coffre.ecrire(
      _cle,
      jsonEncode({
        'tournee': _tournee,
        'metres': _metres,
        'enAttente': enAttente,
        if (ancre != null)
          'ancre': [
            ancre.position.latitude,
            ancre.position.longitude,
            ancre.precisionM,
            ancre.heure.millisecondsSinceEpoch,
          ],
      }),
    );
  }
}
