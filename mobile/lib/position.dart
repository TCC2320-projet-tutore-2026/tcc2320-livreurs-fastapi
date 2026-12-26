import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:geolocator/geolocator.dart';
import 'package:latlong2/latlong.dart';

import 'coffre.dart';
import 'guidage.dart';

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

bool get _surAndroid =>
    !kIsWeb && defaultTargetPlatform == TargetPlatform.android;

const _cleSansGoogle = 'sans_google';

/// Le GPS du téléphone a répondu à la place de Google, dont le livreur a écarté
/// ou ignoré la fenêtre : on ne la lui montre plus, même après avoir fermé
/// l'application. Vide tant que rien n'est lu.
bool? _sansGoogle;

Future<void> _seSuffireDuGps() async {
  if (_sansGoogle == true) return;
  _sansGoogle = true;
  await Coffre.ecrire(_cleSansGoogle, 'oui');
}

/// Oublie ce qui est en mémoire, comme si l'application redémarrait.
@visibleForTesting
void relirePosition() => _sansGoogle = null;

/// Passe d'abord par Google, plus rapide. Google peut ouvrir sa fenêtre
/// « précision de la position » : si le livreur refuse ou tarde à répondre, on
/// prend le GPS du téléphone, qui n'en a pas besoin.
Future<Position> _lire() async {
  const reglages = LocationSettings(timeLimit: _attente);
  if (!_surAndroid) {
    return Geolocator.getCurrentPosition(locationSettings: reglages);
  }
  try {
    if (_sansGoogle != true) {
      return await Geolocator.getCurrentPosition(locationSettings: reglages);
    }
  } on Exception {
    // Refusé, ou trop long.
  }
  final lue = await Geolocator.getCurrentPosition(
    locationSettings: AndroidSettings(
      forceLocationManager: true,
      timeLimit: _attente,
    ),
  );
  await _seSuffireDuGps();
  return lue;
}

const _eteinte = ErreurPosition(
  'La position de votre téléphone est éteinte. Allumez-la, puis réessayez.',
  reglages: kIsWeb ? null : Geolocator.openLocationSettings,
);

/// Lève [ErreurPosition] si le téléphone ne donnera pas de position exacte.
Future<void> _verifierAcces() async {
  if (await demanderPosition() != AccesPosition.accorde) {
    throw const ErreurPosition(
      'Votre téléphone ne donne pas la position à cette application. '
      'Autorisez-la dans ses réglages, puis réessayez.',
      reglages: kIsWeb ? null : ouvrirReglages,
    );
  }
  if (!await Geolocator.isLocationServiceEnabled()) throw _eteinte;
  _sansGoogle ??= await Coffre.lire(_cleSansGoogle) != null;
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
}

/// Lit la position une fois, pour servir de départ au calcul (EF3.1).
Future<({double latitude, double longitude})> lirePosition() async {
  try {
    await _verifierAcces();
    final lue = await _lire();
    return (latitude: lue.latitude, longitude: lue.longitude);
  } on LocationServiceDisabledException {
    throw _eteinte;
  } on ErreurPosition {
    rethrow;
  } on Exception {
    throw const ErreurPosition(
      'Votre position reste introuvable. Mettez-vous à découvert, '
      'puis réessayez.',
    );
  }
}

/// Suit la position pendant la navigation, et seulement pendant ce temps :
/// l'écran l'arrête dès qu'il n'est plus visible (batterie, vie privée).
class SuiviPosition {
  SuiviPosition({required this.recue, required this.erreur});

  final void Function(Releve) recue;
  final void Function(ErreurPosition) erreur;

  StreamSubscription<Position>? _flux;
  Timer? _rappel;

  /// Avance à chaque départ ou arrêt : une réponse tardive est ignorée.
  int _essai = 0;

  Future<void> demarrer() async {
    arreter();
    final essai = _essai;
    try {
      await _verifierAcces();
      if (essai == _essai) _ecouter(sansGoogle: _sansGoogle == true);
    } on ErreurPosition catch (e) {
      if (essai == _essai) _signaler(e, insister: e == _eteinte);
    }
  }

  void arreter() {
    _essai++;
    _rappel?.cancel();
    _flux?.cancel();
    _flux = null;
  }

  void _signaler(ErreurPosition e, {bool insister = true}) {
    // Le livreur rallume souvent le GPS sans quitter l'écran.
    if (insister) _rappel = Timer(const Duration(seconds: 5), demarrer);
    erreur(e);
  }

  void _ecouter({required bool sansGoogle}) {
    arreter();
    final essai = _essai;
    // Une position tous les 10 m : rien à l'arrêt, assez pour voir un écart.
    const pas = 10;
    _flux =
        Geolocator.getPositionStream(
          locationSettings: _surAndroid
              ? AndroidSettings(
                  distanceFilter: pas,
                  intervalDuration: const Duration(seconds: 2),
                  forceLocationManager: sansGoogle,
                )
              : const LocationSettings(distanceFilter: pas),
        ).listen(
          (lue) {
            _rappel?.cancel();
            if (sansGoogle) _seSuffireDuGps();
            recue(
              Releve(
                LatLng(lue.latitude, lue.longitude),
                precisionM: lue.accuracy,
                heure: lue.timestamp,
              ),
            );
          },
          onError: (Object _) async {
            final allume = await Geolocator.isLocationServiceEnabled();
            if (essai != _essai) return;
            if (allume && _surAndroid && !sansGoogle) {
              return _ecouter(sansGoogle: true);
            }
            arreter();
            _signaler(
              allume
                  ? const ErreurPosition(
                      'Votre position reste introuvable. Mettez-vous à '
                      'découvert.',
                    )
                  : _eteinte,
            );
          },
        );
    if (_surAndroid && !sansGoogle) {
      _rappel = Timer(_attente, () => _ecouter(sansGoogle: true));
    }
  }
}
