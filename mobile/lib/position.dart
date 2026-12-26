import 'package:geolocator/geolocator.dart';

enum AccesPosition {
  accorde,
  refuse,

  /// Le téléphone ne demandera plus : il faut passer par ses réglages.
  bloque,
}

/// Demande au téléphone le droit de lire la position, quand l'application est
/// ouverte seulement.
Future<AccesPosition> demanderPosition() async {
  try {
    var droit = await Geolocator.checkPermission();
    if (droit == LocationPermission.denied ||
        droit == LocationPermission.unableToDetermine) {
      droit = await Geolocator.requestPermission();
    }
    return switch (droit) {
      LocationPermission.always ||
      LocationPermission.whileInUse => AccesPosition.accorde,
      LocationPermission.deniedForever => AccesPosition.bloque,
      _ => AccesPosition.refuse,
    };
  } on Exception {
    return AccesPosition.refuse;
  }
}

Future<void> ouvrirReglages() => Geolocator.openAppSettings();
