import 'dart:async';

import 'package:flutter/foundation.dart';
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

/// La position n'a pas pu être lue. [reglages] ouvre l'écran d'Android où le
/// livreur peut y remédier, s'il y en a un.
class ErreurPosition implements Exception {
  const ErreurPosition(this.message, {this.reglages});

  final String message;
  final Future<void> Function()? reglages;
}

const _attente = Duration(seconds: 15);

/// Passe d'abord par Google, plus rapide. Google peut ouvrir sa fenêtre
/// « précision de la position » : si le livreur refuse ou tarde à répondre, on
/// prend le GPS du téléphone, qui n'en a pas besoin.
Future<Position> _lire() async {
  const reglages = LocationSettings(timeLimit: _attente);
  if (kIsWeb || defaultTargetPlatform != TargetPlatform.android) {
    return Geolocator.getCurrentPosition(locationSettings: reglages);
  }
  try {
    return await Geolocator.getCurrentPosition(locationSettings: reglages);
  } on Exception {
    return Geolocator.getCurrentPosition(
      locationSettings: AndroidSettings(
        forceLocationManager: true,
        timeLimit: _attente,
      ),
    );
  }
}

/// Lit la position une fois, pour servir de départ au calcul (EF3.1).
Future<({double latitude, double longitude})> lirePosition() async {
  if (await demanderPosition() != AccesPosition.accorde) {
    throw const ErreurPosition(
      'Votre téléphone ne donne pas la position à cette application. '
      'Autorisez-la dans ses réglages, puis réessayez.',
      reglages: kIsWeb ? null : ouvrirReglages,
    );
  }
  try {
    if (!await Geolocator.isLocationServiceEnabled()) {
      throw const LocationServiceDisabledException();
    }
    // Android peut ne donner qu'une position à 2 km près : le premier colis
    // proposé serait faux.
    if (!kIsWeb &&
        await Geolocator.getLocationAccuracy() ==
            LocationAccuracyStatus.reduced) {
      throw const ErreurPosition(
        'Votre téléphone ne donne qu’une position approximative. Choisissez '
        '« position exacte » dans ses réglages, puis réessayez.',
        reglages: ouvrirReglages,
      );
    }
    final lue = await _lire();
    return (latitude: lue.latitude, longitude: lue.longitude);
  } on LocationServiceDisabledException {
    throw const ErreurPosition(
      'La position de votre téléphone est éteinte. Allumez-la, puis réessayez.',
      reglages: kIsWeb ? null : Geolocator.openLocationSettings,
    );
  } on ErreurPosition {
    rethrow;
  } on Exception {
    throw const ErreurPosition(
      'Votre position reste introuvable. Mettez-vous à découvert, '
      'puis réessayez.',
    );
  }
}
