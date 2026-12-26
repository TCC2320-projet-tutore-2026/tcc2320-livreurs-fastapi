import 'package:latlong2/latlong.dart';
import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'compte.dart';
import 'tournee.dart';

/// Ce qu'un livreur peut dire d'une rue (EF5.1).
enum TypeSignalement {
  routeDegradee('ROUTE_DEGRADEE', 'Route dégradée', Icons.warning_amber),
  embouteillage('EMBOUTEILLAGE', 'Embouteillage', Icons.traffic_outlined),
  voieInterdite(
    'VOIE_INTERDITE',
    'Voie interdite',
    Icons.do_not_disturb_on_outlined,
  ),
  routePraticable('ROUTE_PRATICABLE', 'Route praticable', Icons.check);

  const TypeSignalement(this.code, this.nom, this.icone);

  final String code;
  final String nom;
  final IconData icone;
}

/// La rue touchée sur la carte, telle que les calculs la voient.
@immutable
class Rue {
  const Rue({
    required this.id,
    required this.nom,
    required this.lignes,
    required this.degradee,
    required this.interditeA,
  });

  factory Rue.lire(Object? json) {
    final valeurs = json! as Map<String, Object?>;
    final trace = valeurs['traceGeoJson']! as Map<String, Object?>;
    return Rue(
      id: valeurs['id']! as String,
      nom: valeurs['nomVoie'] as String? ?? 'Rue sans nom',
      lignes: [
        for (final ligne in trace['coordinates']! as List<Object?>)
          lireLigne(ligne),
      ],
      degradee: valeurs['etat'] == 'DEGRADEE',
      interditeA: {
        if (valeurs['interditeMoto'] == true) Engin.moto,
        if (valeurs['interditeVoiture'] == true) Engin.voiture,
      },
    );
  }

  final String id;
  final String nom;
  final List<List<LatLng>> lignes;
  final bool degradee;
  final Set<Engin> interditeA;

  /// Ce que plusieurs livreurs ont déjà confirmé, ou `null`.
  String? get connue {
    final problemes = [
      if (degradee) 'dégradée',
      for (final engin in interditeA) 'interdite en ${engin.nom.toLowerCase()}',
    ];
    return problemes.isEmpty ? null : 'Déjà connue : ${problemes.join(', ')}';
  }
}

/// Le signalement en préparation : la rue touchée, puis son envoi (EF4.4).
class Signalisation extends ChangeNotifier {
  Signalisation(this._api);

  static const _sansReseau =
      'Un signalement a besoin du réseau. Réessayez quand la connexion revient.';

  final Api _api;
  LatLng? _endroit;
  Rue? _rue;
  String? _erreur;
  bool _cherche = false;
  bool _envoi = false;
  bool _fermee = false;

  LatLng? get endroit => _endroit;
  Rue? get rue => _rue;
  String? get erreur => _erreur;

  /// On cherche quelle rue est sous le doigt.
  bool get cherche => _cherche;
  bool get envoi => _envoi;

  Future<void> choisir(LatLng endroit) async {
    if (_envoi) return;
    _endroit = endroit;
    _erreur = null;
    _cherche = true;
    notifyListeners();
    Rue? rue;
    String? erreur;
    try {
      rue = Rue.lire(
        await _api.envoyer(
          'POST',
          '/routes/proche',
          corps: {'latitude': endroit.latitude, 'longitude': endroit.longitude},
        ),
      );
    } on ErreurApi catch (e) {
      erreur = e.horsConnexion ? _sansReseau : e.message;
    }
    // Le livreur a touché une autre rue entre-temps, ou a renoncé.
    if (_fermee || endroit != _endroit) return;
    _rue = rue;
    _erreur = erreur;
    _cherche = false;
    notifyListeners();
  }

  /// Envoie le signalement avec la position du livreur (EF5.2).
  ///
  /// Rend vrai si assez de livreurs l'ont confirmé pour que les calculs en
  /// tiennent compte, faux s'il attend, et `null` s'il n'est pas parti. Le
  /// serveur ne compte pas deux fois le même : on peut réessayer sans risque.
  Future<bool?> envoyer(
    TypeSignalement type, {
    required LatLng position,
    Engin? engin,
  }) async {
    final rue = _rue;
    if (rue == null || _envoi || _cherche) return null;
    _envoi = true;
    _erreur = null;
    notifyListeners();
    bool? valide;
    try {
      final recu = await _api.envoyer(
        'POST',
        '/signalements',
        corps: {
          'routeId': rue.id,
          'type': type.code,
          'latitude': position.latitude,
          'longitude': position.longitude,
          if (type == TypeSignalement.voieInterdite)
            'enginConcerne': engin!.code,
        },
      );
      valide = (recu! as Map)['statut'] == 'VALIDE';
    } on ErreurApi catch (e) {
      _erreur = e.horsConnexion ? _sansReseau : e.message;
    }
    _envoi = false;
    if (!_fermee) notifyListeners();
    return valide;
  }

  @override
  void dispose() {
    _fermee = true;
    super.dispose();
  }
}
