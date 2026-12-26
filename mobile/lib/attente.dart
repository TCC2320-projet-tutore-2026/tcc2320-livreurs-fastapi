import 'dart:convert';

import 'package:flutter/foundation.dart';

import 'coffre.dart';
import 'tournee.dart';

/// Un colis marqué par le livreur, que le serveur n'a pas encore reçu (RG9).
@immutable
class Marque {
  const Marque({
    required this.tourneeId,
    required this.pointId,
    required this.statut,
    required this.heure,
  });

  factory Marque.lire(Object? json) {
    final valeurs = json! as Map<String, Object?>;
    return Marque(
      tourneeId: valeurs['tourneeId']! as String,
      pointId: valeurs['pointId']! as String,
      statut: StatutLivraison.lire(valeurs['statut']),
      heure: DateTime.parse(valeurs['heure']! as String),
    );
  }

  final String tourneeId;
  final String pointId;
  final StatutLivraison statut;

  /// L'heure du geste, pas celle de l'envoi.
  final DateTime heure;

  Map<String, Object?> versJson() => {
    'tourneeId': tourneeId,
    'pointId': pointId,
    'statut': statut.code,
    'heure': heure.toUtc().toIso8601String(),
  };
}

/// Les marquages à envoyer, dans l'ordre des gestes.
///
/// Ils survivent à la fermeture de l'application et à la déconnexion. Ils ne
/// contiennent ni nom, ni position.
class FileMarques {
  static const _cle = 'marques';

  final _marques = <Marque>[];
  bool _lue = false;

  int get nombre => _marques.length;
  Marque? get premiere => _marques.firstOrNull;

  Future<void> lire() async {
    if (_lue) return;
    final texte = await Coffre.lire(_cle);
    if (_lue) return;
    _lue = true;
    if (texte == null) return;
    try {
      _marques.insertAll(0, [
        ...(jsonDecode(texte) as List<Object?>).map(Marque.lire),
      ]);
    } on Object {
      // Écrit par une autre version de l'application.
      await Coffre.effacer(_cle);
    }
  }

  Future<void> ajouter(Marque marque) {
    _marques.add(marque);
    return _garder();
  }

  Future<void> retirer(Marque marque) {
    _marques.remove(marque);
    return _garder();
  }

  /// La tournée telle que le livreur l'a laissée, envoyée ou non.
  Tournee appliquer(Tournee tournee) => _marques
      .where((m) => m.tourneeId == tournee.id)
      .fold(tournee, (t, m) => t.marquee(m.pointId, m.statut));

  Future<void> _garder() => _marques.isEmpty
      ? Coffre.effacer(_cle)
      : Coffre.ecrire(
          _cle,
          jsonEncode([for (final m in _marques) m.versJson()]),
        );
}
