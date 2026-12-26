import 'dart:async';
import 'dart:convert';

import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'coffre.dart';

enum Engin {
  moto('MOTO', 'Moto', Icons.two_wheeler),
  voiture('VOITURE', 'Voiture', Icons.directions_car_outlined);

  const Engin(this.code, this.nom, this.icone);

  final String code;
  final String nom;
  final IconData icone;

  static Engin lire(Object? code) => values.firstWhere((e) => e.code == code);
}

@immutable
class Profil {
  const Profil({
    required this.nom,
    required this.email,
    required this.engin,
    required this.consentementGps,
  });

  factory Profil.lire(Object? json) {
    final valeurs = json! as Map<String, Object?>;
    return Profil(
      nom: valeurs['nom']! as String,
      email: valeurs['email']! as String,
      engin: Engin.lire(valeurs['engin']),
      consentementGps: valeurs['consentementGps']! as bool,
    );
  }

  final String nom;
  final String email;
  final Engin engin;
  final bool consentementGps;

  String get prenom => nom.split(' ').first;

  Map<String, Object?> versJson() => {
    'nom': nom,
    'email': email,
    'engin': engin.code,
    'consentementGps': consentementGps,
  };
}

/// Le compte du livreur connecté (EF1.1 à EF1.5).
///
/// Le profil est gardé dans le téléphone : l'application doit s'ouvrir sans
/// réseau pour finir une tournée (RG9).
class Compte extends ChangeNotifier {
  Compte(this.api) {
    api.connecte.addListener(_sessionChangee);
    api.suspension.addListener(notifyListeners);
  }

  static const _cleProfil = 'profil';

  final Api api;
  Profil? _profil;
  bool _departVoulu = false;

  static Compte de(BuildContext context) => context
      .dependOnInheritedWidgetOfExactType<FournisseurCompte>()!
      .notifier!;

  /// `null` tant que personne n'est connecté.
  Profil? get profil => _profil;

  /// Motif envoyé par le serveur si le compte est suspendu.
  String? get suspension => api.suspension.value;

  /// À dire sur l'écran de connexion quand la session a pris fin toute seule.
  String? avis;

  Future<void> demarrer() async {
    final garde = await Coffre.lire(_cleProfil);
    if (garde != null) {
      try {
        _profil = Profil.lire(jsonDecode(garde));
      } on Object {
        // Écrit par une autre version de l'application.
        await Coffre.effacer(_cleProfil);
      }
    }
    await api.demarrer();
    if (api.connecte.value != (_profil != null)) {
      _departVoulu = true;
      _profil = null;
      await api.oublierJeton();
      await Coffre.effacer(_cleProfil);
      _departVoulu = false;
    }
  }

  Future<void> inscrire({
    required String nom,
    required String email,
    required String motDePasse,
    required Engin engin,
    required bool consentement,
  }) => _ouvrir('/inscription', {
    'nom': nom,
    'email': email,
    'motDePasse': motDePasse,
    'engin': engin.code,
    'consentementGps': consentement,
  });

  Future<void> connecter(String email, String motDePasse) =>
      _ouvrir('/connexion', {'email': email, 'motDePasse': motDePasse});

  Future<void> _ouvrir(String chemin, Map<String, Object?> corps) async {
    final reponse =
        await api.envoyer('POST', chemin, corps: corps) as Map<String, Object?>;
    avis = null;
    await _garder(Profil.lire(reponse['livreur']));
    await api.garderJeton(reponse['jeton']! as String);
  }

  /// Relit le profil. Une suspension ou une session finie se voit ici.
  Future<void> actualiser() async {
    final avant = _profil;
    if (avant == null) return;
    final recu = Profil.lire(await api.envoyer('GET', '/moi'));
    // Le profil a pu changer pendant l'attente : ce qu'on a est plus récent.
    if (identical(avant, _profil)) await _garder(recu);
  }

  Future<void> modifier({String? nom, Engin? engin}) async {
    final actuel = _profil!;
    await _modifier('/moi', {
      'nom': nom ?? actuel.nom,
      'engin': (engin ?? actuel.engin).code,
    });
  }

  /// Donne ou retire l'accord à la géolocalisation (EF1.4).
  Future<void> consentir(bool accord) =>
      _modifier('/moi/consentement', {'accord': accord});

  Future<void> _modifier(String chemin, Map<String, Object?> corps) async {
    final recu = Profil.lire(await api.envoyer('PUT', chemin, corps: corps));
    if (_profil != null) await _garder(recu);
  }

  Future<void> demanderCode(String email) =>
      api.envoyer('POST', '/mot-de-passe/code', corps: {'email': email});

  Future<void> changerMotDePasse({
    required String email,
    required String code,
    required String motDePasse,
  }) => api.envoyer(
    'POST',
    '/mot-de-passe',
    corps: {'email': email, 'code': code, 'motDePasse': motDePasse},
  );

  Future<void> deconnecter() async {
    try {
      await api.envoyer(
        'POST',
        '/deconnexion',
        delai: const Duration(seconds: 5),
      );
    } on ErreurApi {
      // Sans réseau, on quitte quand même : le jeton est effacé du téléphone.
    }
    await _quitter();
  }

  Future<void> fermer(String motDePasse) async {
    await api.envoyer(
      'POST',
      '/moi/fermeture',
      corps: {'motDePasse': motDePasse},
    );
    await _quitter();
  }

  Future<void> _quitter() async {
    _departVoulu = true;
    await api.oublierJeton();
    _departVoulu = false;
  }

  Future<void> _garder(Profil profil) async {
    _profil = profil;
    if (api.connecte.value) notifyListeners();
    await Coffre.ecrire(_cleProfil, jsonEncode(profil.versJson()));
  }

  void _sessionChangee() {
    if (!api.connecte.value && _profil != null) {
      _profil = null;
      avis = _departVoulu
          ? null
          : 'Votre session est terminée. Reconnectez-vous.';
      unawaited(Coffre.effacer(_cleProfil));
    }
    notifyListeners();
  }

  @override
  void dispose() {
    api.connecte.removeListener(_sessionChangee);
    api.suspension.removeListener(notifyListeners);
    super.dispose();
  }
}

/// Donne le même [Compte] à tous les écrans : `Compte.de(context)`.
class FournisseurCompte extends InheritedNotifier<Compte> {
  const FournisseurCompte({
    super.key,
    required Compte compte,
    required super.child,
  }) : super(notifier: compte);
}
