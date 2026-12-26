import 'package:material_ui/material_ui.dart';

import 'compte.dart';

/// Une tournée terminée, telle que la liste la montre (EF8.2).
@immutable
class TourneePassee {
  const TourneePassee({
    required this.id,
    required this.fin,
    required this.engin,
    required this.colis,
    required this.livres,
    required this.distanceKm,
  });

  factory TourneePassee.lire(Object? json) {
    final valeurs = json! as Map<String, Object?>;
    return TourneePassee(
      id: valeurs['id']! as String,
      fin: DateTime.parse(
        (valeurs['dateFin'] ?? valeurs['dateCreation'])! as String,
      ).toLocal(),
      engin: Engin.lire(valeurs['engin']),
      colis: valeurs['nombreColis']! as int,
      livres: valeurs['nombreLivres']! as int,
      distanceKm: (valeurs['distanceParcourueKm'] as num?)?.toDouble(),
    );
  }

  final String id;

  /// À l'heure du téléphone. Celle du début n'existe pas dans la base : une
  /// tournée se prépare parfois la veille.
  final DateTime fin;
  final Engin engin;
  final int colis;
  final int livres;

  /// `null` si le téléphone n'a jamais envoyé le total.
  final double? distanceKm;

  int get absents => colis - livres;
}
