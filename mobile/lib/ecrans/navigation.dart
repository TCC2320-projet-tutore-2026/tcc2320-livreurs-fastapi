import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/services.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wakelock_plus/wakelock_plus.dart';

import '../api.dart';
import '../carte.dart';
import '../compte.dart';
import '../composants.dart';
import '../guidage.dart';
import '../position.dart';
import '../signalement.dart';
import '../theme.dart';
import '../tournee.dart';
import 'ma_tournee.dart';
import 'profil.dart';
import 'signalement.dart';

/// La tournée en route : carte, prochain colis et marquage (EF2.4, EF4.2, EF4.3).
class EcranNavigation extends StatefulWidget {
  const EcranNavigation({super.key});

  @override
  State<EcranNavigation> createState() => _EcranNavigationState();
}

class _EcranNavigationState extends State<EcranNavigation> {
  static const _zoom = 17.0;

  final _carte = MapController();
  final _ecart = Ecart();
  late final Tournees _tournees = Tournees.de(context);
  late final _suivi = SuiviPosition(recue: _recevoir, erreur: _perdre);
  late final AppLifecycleListener _cycle;

  Releve? _releve;
  ErreurPosition? _panne;
  bool? _accord;

  /// La carte suit le livreur, tant qu'il ne la déplace pas lui-même.
  bool _centree = true;

  Message? _message;
  Timer? _finMessage;

  bool _calcul = false;

  /// Délai avant un autre calcul automatique.
  Timer? _repos;
  bool _dernierCalculRate = false;

  /// Un marquage est en route vers le serveur.
  bool _envoi = false;

  /// Le livreur choisit une rue à signaler, sans quitter la carte (EF4.4).
  Signalisation? _signalisation;

  /// La dernière tournée affichée, et celle que le marquage en route donnera.
  Tournee? _derniere;
  Tournee? _marquee;
  double _km = 0;

  /// L'heure de fin prévue avance même à l'arrêt.
  late final Timer _horloge;

  @override
  void initState() {
    super.initState();
    _cycle = AppLifecycleListener(onHide: _arreter, onShow: _demarrer);
    _horloge = Timer.periodic(
      const Duration(seconds: 30),
      (_) => setState(() {}),
    );
    WidgetsBinding.instance.addPostFrameCallback((_) => _cadrer());
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final tournee = Tournees.de(context).enCours;
    final accord = Compte.de(context).profil?.consentementGps ?? false;
    if (tournee == null) {
      _arreter();
    } else {
      _derniere = tournee;
      if (accord != _accord) {
        _accord = accord;
        accord ? _demarrer() : _arreter();
      }
    }
    WidgetsBinding.instance.addPostFrameCallback((_) => _verifier());
  }

  @override
  void dispose() {
    _arreter();
    _cycle.dispose();
    _horloge.cancel();
    _finMessage?.cancel();
    _repos?.cancel();
    _signalisation?.dispose();
    _carte.dispose();
    super.dispose();
  }

  Future<void> _demarrer() async {
    final tournee = _tournees.enCours;
    if (tournee == null || _accord != true) return;
    _garderAllume(true);
    final compteur = _tournees.compteur;
    await compteur.lire();
    if (!mounted) return;
    compteur.ouvrir(tournee.id);
    _km = compteur.km;
    await _suivi.demarrer();
  }

  void _arreter() {
    _suivi.arreter();
    _garderAllume(false);
    if (_tournees.compteur.tournee != null) _tournees.compteur.garder();
  }

  /// L'écran ne s'éteint pas pendant qu'on roule.
  Future<void> _garderAllume(bool allume) async {
    try {
      await WakelockPlus.toggle(enable: allume);
    } on Object {
      // Le téléphone refuse, par exemple batterie faible : on guide quand même.
      // Dans un navigateur, ce refus n'est pas une Exception.
    }
  }

  void _recevoir(Releve releve) {
    final tournee = _tournees.enCours;
    if (!mounted || tournee == null) return;
    final prochain = tournee.prochain;
    final etape = prochain == null ? null : tournee.etapeVers(prochain);
    final ecartMax = tournee.ecartMaxM;
    _tournees.compteur
      ..ajouter(releve, etape: etape, ecartMaxM: ecartMax ?? 0)
      ..garderSiBesoin();
    if (prochain != null && etape != null && ecartMax != null) {
      _ecart.constater(
        releve: releve,
        etape: etape,
        arrivee: prochain.position,
        depart: _arretAvant(tournee, etape),
        ecartMaxM: ecartMax,
      );
    }
    final premiere = _releve == null;
    setState(() {
      _releve = releve;
      _panne = null;
      _km = _tournees.compteur.km;
    });
    if (_centree) {
      // Ensuite, le livreur garde le zoom qu'il a choisi.
      _carte.move(releve.position, premiere ? _zoom : _carte.camera.zoom);
    }
    _verifier();
  }

  void _perdre(ErreurPosition panne) {
    if (mounted) setState(() => _panne = panne);
  }

  LatLng? _arretAvant(Tournee tournee, Etape etape) {
    final etapes = tournee.itineraire!.etapes;
    final rang = etapes.indexOf(etape);
    if (rang <= 0) return _tournees.departCalcul;
    return tournee.points
        .where((p) => p.id == etapes[rang - 1].pointId)
        .firstOrNull
        ?.position;
  }

  /// Recalcule si un colis a changé ou si le livreur a quitté le chemin (RG8).
  void _verifier() {
    if (!mounted || _calcul || _envoi || _releve == null) return;
    // Un signalement ou la liste par-dessus : on attend que le livreur ait fini.
    if (_signalisation != null) return;
    // Sans réseau, le retour de la connexion rappellera ici (RG9).
    if (_tournees.horsLigne) return;
    if (ModalRoute.of(context)?.isCurrent != true) return;
    final tournee = _tournees.enCours;
    final engin = Compte.de(context).profil?.engin;
    if (tournee?.prochain == null || engin == null) return;
    final aJour = tournee!.aJour(engin);
    if (aJour && !_ecart.quitte) return;
    if (_repos?.isActive == true && (aJour || _dernierCalculRate)) return;
    _recalculer();
  }

  Future<void> _recalculer() async {
    final depart = _releve!.position;
    final quitte = _ecart.quitte;
    setState(() => _calcul = true);
    var delai = const Duration(seconds: 20);
    try {
      await _tournees.calculer(
        latitude: depart.latitude,
        longitude: depart.longitude,
      );
      _dernierCalculRate = false;
      _ecart.oublier();
      _dire(
        quitte
            ? 'Vous avez quitté le chemin. En voici un nouveau.'
            : 'L’ordre de passage est à jour.',
      );
    } on ErreurApi catch (e) {
      _dernierCalculRate = true;
      // Le colis marqué pendant le calcul est connu : on refait aussitôt.
      final modifiee = e.code == 'tournee_modifiee';
      delai = Duration(seconds: modifiee || e.horsConnexion ? 1 : 60);
      // Hors connexion est déjà affiché.
      if (!modifiee && !e.horsConnexion) {
        _dire(
          'Le chemin n’est pas à jour. ${e.message}',
          alerte: true,
          bouton: 'Recalculer',
          action: () {
            _repos?.cancel();
            _verifier();
          },
        );
      }
    }
    if (!mounted) return;
    _repos?.cancel();
    _repos = Timer(delai, _verifier);
    setState(() => _calcul = false);
  }

  Future<void> _marquer(PointLivraison point, StatutLivraison statut) async {
    if (_envoi) return;
    final tournee = _tournees.enCours;
    if (tournee == null) return;
    // La dernière livraison termine la tournée : elle ne s'annule plus.
    if (tournee.restants.length == 1 && !await _confirmer(point, statut)) {
      return;
    }
    if (!mounted) return;
    setState(() => _envoi = true);
    _marquee = tournee.avec(
      points: [
        for (final p in tournee.points) p.id == point.id ? p.marque(statut) : p,
      ],
    );
    try {
      await _tournees.marquer(point, statut);
      HapticFeedback.mediumImpact();
      _ecart.oublier();
      _dire(
        statut == StatutLivraison.livre
            ? '${point.libelle} : livré.'
            : '${point.libelle} : client absent.',
        bouton: 'Annuler',
        action: () => _annuler(point),
      );
    } on ErreurApi catch (e) {
      _dire(e.message, alerte: true);
    }
    // Terminée malgré une réponse perdue : le bilan compte ce colis.
    if (_tournees.enCours != null) _marquee = null;
    if (!mounted) return;
    setState(() => _envoi = false);
    _verifier();
  }

  Future<void> _annuler(PointLivraison point) async {
    if (_envoi || _tournees.enCours == null) return;
    setState(() => _envoi = true);
    try {
      await _tournees.marquer(point, StatutLivraison.aLivrer);
      _dire('${point.libelle} est de nouveau à livrer.');
    } on ErreurApi catch (e) {
      _dire(e.message, alerte: true);
    }
    if (!mounted) return;
    setState(() => _envoi = false);
    _verifier();
  }

  Future<bool> _confirmer(PointLivraison point, StatutLivraison statut) async =>
      await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Terminer la tournée ?'),
          content: Text(
            '${point.libelle} est le dernier colis. Une fois marqué '
            '« ${statut == StatutLivraison.livre ? 'livré' : 'client absent'} »'
            ', il ne se modifie plus.',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: const Text('Pas encore'),
            ),
            TextButton(
              onPressed: () => Navigator.pop(context, true),
              child: const Text('Terminer'),
            ),
          ],
        ),
      ) ??
      false;

  void _dire(
    String texte, {
    bool alerte = false,
    String? bouton,
    VoidCallback? action,
  }) {
    if (!mounted) return;
    _finMessage?.cancel();
    setState(
      () => _message = (
        texte: texte,
        alerte: alerte,
        bouton: bouton,
        action: action == null
            ? null
            : () {
                setState(() => _message = null);
                action();
              },
      ),
    );
    _finMessage = Timer(Duration(seconds: alerte ? 15 : 8), () {
      if (mounted) setState(() => _message = null);
    });
  }

  /// Avant la première position, la carte montre le chemin du prochain colis.
  void _cadrer() {
    final tournee = _derniere;
    final prochain = tournee?.prochain;
    if (!mounted || _releve != null || prochain == null) return;
    _carte.fitCamera(
      CameraFit.coordinates(
        coordinates: [
          prochain.position,
          ...?tournee?.etapeVers(prochain)?.ligne,
        ],
        padding: const EdgeInsets.fromLTRB(40, 150, 40, 200),
        maxZoom: _zoom,
      ),
    );
  }

  void _recentrer() {
    setState(() => _centree = true);
    if (_releve case final releve?) {
      _carte.move(releve.position, math.max(15, _carte.camera.zoom));
    } else {
      _cadrer();
    }
  }

  Future<void> _ouvrirListe() async {
    await ouvrir(context, const EcranMaTournee(enRoute: true));
    _verifier();
  }

  void _signaler() {
    if (_releve == null || _accord != true || _panne != null) {
      _refuserSignalement();
      return;
    }
    final signalisation = Signalisation(Compte.de(context).api);
    signalisation.addListener(() => _montrerRue(signalisation));
    // La carte ne bouge plus sous le doigt, et les rues sont assez grandes.
    setState(() {
      _centree = false;
      _signalisation = signalisation;
    });
    if (_carte.camera.zoom < 16) _carte.move(_carte.camera.center, 16);
  }

  /// Un signalement est joint à la position du livreur (EF3.2).
  void _refuserSignalement() => showDialog<void>(
    context: context,
    builder: (context) => AlertDialog(
      title: const Text('Position nécessaire'),
      content: Text(
        _accord == true
            ? 'Un signalement part avec votre position, que votre téléphone ne '
                  'donne pas encore. Réessayez dans un instant.'
            : 'Un signalement part avec votre position. Autorisez-la dans '
                  'votre profil pour signaler une rue.',
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Compris'),
        ),
      ],
    ),
  );

  /// Remonte la rue choisie si les quatre choix la cachent.
  void _montrerRue(Signalisation signalisation) {
    if (!mounted) return;
    setState(() {});
    final endroit = signalisation.endroit;
    if (signalisation.rue == null || signalisation.cherche || endroit == null) {
      return;
    }
    final camera = _carte.camera;
    final hauteur = camera.nonRotatedSize.height;
    if (camera.latLngToScreenOffset(endroit).dy < hauteur * 0.42) return;
    _carte.move(endroit, camera.zoom, offset: Offset(0, -hauteur * 0.22));
  }

  Future<void> _envoyerSignalement(TypeSignalement type, Engin? engin) async {
    final signalisation = _signalisation!;
    final rue = signalisation.rue!;
    final valide = await signalisation.envoyer(
      type,
      position: _releve!.position,
      engin: engin,
    );
    // Pas parti : l'erreur est affichée, et les choix restent ouverts.
    if (!mounted || valide == null) return;
    HapticFeedback.mediumImpact();
    if (_signalisation == signalisation) _fermerSignalement();
    if (!valide) {
      _dire(
        '${rue.nom} : signalement envoyé. Il comptera quand d’autres livreurs '
        'l’auront confirmé.',
      );
      return;
    }
    _dire(
      '${rue.nom} : confirmé par plusieurs livreurs. Les prochains calculs en '
      'tiennent compte.',
      bouton: 'Recalculer',
      action: () {
        if (!_calcul && !_envoi && _releve != null) _recalculer();
      },
    );
    try {
      // La carte montre tout de suite la route écartée, ou rouverte.
      await _tournees.charger();
    } on ErreurApi {
      // Elle la montrera au prochain calcul.
    }
  }

  void _fermerSignalement() {
    _signalisation?.dispose();
    _signalisation = null;
    _recentrer();
    _verifier();
  }

  /// Ce qui empêche d'avancer passe avant la confirmation d'un geste.
  Message? get _aDire {
    if (_accord != true) {
      return (
        texte: 'Sans votre position, l’application ne peut pas vous guider.',
        alerte: true,
        bouton: 'L’autoriser dans mon profil',
        action: () => ouvrir(context, const EcranProfil()),
      );
    }
    if (_panne case final panne?) {
      final reglages = panne.reglages;
      return (
        texte: panne.message,
        alerte: true,
        bouton: reglages == null ? 'Réessayer' : 'Ouvrir les réglages',
        action: reglages ?? _demarrer,
      );
    }
    return _message;
  }

  @override
  Widget build(BuildContext context) {
    final tournees = Tournees.de(context);
    final horsLigne = tournees.horsLigne;
    final tournee = tournees.enCours;
    final prochain = tournee?.prochain;
    if (tournee == null || prochain == null) {
      return _Bilan(
        tournee: _marquee ?? _derniere,
        km: _km,
        enAttente: horsLigne && tournees.aEnvoyer > 0,
      );
    }
    final etape = tournee.etapeVers(prochain);
    final releve = _releve;
    final avancee = etape == null || releve == null
        ? null
        : Avancee.sur(etape.ligne, releve.position);
    final attente = _calcul
        ? 'Mise à jour du chemin…'
        : releve == null && _accord == true && _panne == null
        ? 'Recherche de votre position…'
        : null;

    final signalisation = _signalisation;

    return PopScope(
      // « Retour » quitte d'abord le signalement.
      canPop: signalisation == null,
      onPopInvokedWithResult: (parti, _) {
        if (!parti) _fermerSignalement();
      },
      child: Scaffold(
        body: Stack(
          children: [
            CarteLome(
              controleur: _carte,
              avecMention: false,
              margeTuiles: 0,
              horsLigne: tournees.api.horsLigne,
              toucher: signalisation?.choisir,
              deplacer: () {
                if (_centree) setState(() => _centree = false);
              },
              couches: [
                _Chemins(
                  tournee,
                  etape: etape,
                  avancee: avancee,
                  enRetrait: signalisation != null,
                ),
                if (signalisation != null) CoucheSignalement(signalisation),
                _Marques(tournee, releve: releve),
              ],
            ),
            // Déjà gros, ces textes ne doivent pas chasser la carte de l'écran.
            MediaQuery.withClampedTextScaling(
              maxScaleFactor: 1.3,
              child: SafeArea(
                bottom: false,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Padding(
                      padding: const EdgeInsets.fromLTRB(14, 8, 14, 0),
                      child: signalisation != null
                          ? AideSignalement(signalisation)
                          : _CarteProchain(
                              point: prochain,
                              engin: tournee.engin,
                              etape: etape,
                              avancee: avancee,
                              // Devant la porte, ou au bout du chemin s'il s'arrête avant.
                              arrive:
                                  releve != null &&
                                  (metresEntre(
                                            releve.position,
                                            prochain.position,
                                          ) <=
                                          40 ||
                                      (avancee?.aFaireM ?? 100) <= 30),
                              ouvrirListe: _ouvrirListe,
                            ),
                    ),
                    // Vide, cette place laisse passer les doigts jusqu'à la carte.
                    Expanded(
                      child: signalisation != null
                          ? const SizedBox.expand()
                          : Stack(
                              children: [
                                Positioned(
                                  right: 14,
                                  bottom: 8,
                                  child: Column(
                                    crossAxisAlignment: CrossAxisAlignment.end,
                                    spacing: 10,
                                    children: [
                                      if (!_centree)
                                        BoutonRond(
                                          icone: Icons.my_location,
                                          nom: 'Me recentrer',
                                          action: _recentrer,
                                        ),
                                      _BoutonSignaler(
                                        horsLigne ? null : _signaler,
                                      ),
                                    ],
                                  ),
                                ),
                                Align(
                                  alignment: Alignment.topCenter,
                                  child: SingleChildScrollView(
                                    padding: const EdgeInsets.fromLTRB(
                                      14,
                                      8,
                                      14,
                                      0,
                                    ),
                                    hitTestBehavior:
                                        HitTestBehavior.deferToChild,
                                    child: Column(
                                      crossAxisAlignment:
                                          CrossAxisAlignment.stretch,
                                      spacing: 8,
                                      children: [
                                        if (attente != null) Attente(attente),
                                        if (horsLigne)
                                          HorsConnexion(tournees.aEnvoyer),
                                        if (horsLigne && _ecart.quitte)
                                          const Bandeau((
                                            texte:
                                                'Vous avez quitté le chemin. Sans '
                                                'réseau, il ne change pas : rejoignez '
                                                'le tracé vert.',
                                            alerte: true,
                                            bouton: null,
                                            action: null,
                                          )),
                                        if (_aDire case final message?)
                                          Bandeau(message),
                                      ],
                                    ),
                                  ),
                                ),
                              ],
                            ),
                    ),
                    Row(
                      children: [
                        if (tournee.routesEcartees.isNotEmpty) const _Legende(),
                        const Spacer(),
                        const MentionCarte(),
                      ],
                    ),
                    if (signalisation != null)
                      PanneauSignalement(
                        signalisation: signalisation,
                        engin: tournee.engin,
                        envoyer: _envoyerSignalement,
                        fermer: _fermerSignalement,
                      )
                    else
                      _Commandes(
                        tournee: tournee,
                        etape: etape,
                        avancee: avancee,
                        envoi: _envoi,
                        marquer: (statut) => _marquer(prochain, statut),
                      ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Le chemin à suivre, celui d'après, et les routes écartées (EF4.2, EF4.5).
class _Chemins extends StatelessWidget {
  const _Chemins(
    this.tournee, {
    required this.etape,
    required this.avancee,
    required this.enRetrait,
  });

  final Tournee tournee;
  final Etape? etape;
  final Avancee? avancee;

  /// Pâli, pour laisser voir la rue à signaler.
  final bool enRetrait;

  @override
  Widget build(BuildContext context) {
    final restants = {for (final p in tournee.restants) p.id};
    return PolylineLayer(
      polylines: [
        for (final e in tournee.itineraire?.etapes ?? const <Etape>[])
          if (e != etape && restants.contains(e.pointId))
            Polyline(
              points: e.ligne,
              color: Couleurs.vert.withValues(alpha: 0.4),
              strokeWidth: 5,
            ),
        for (final ligne in tournee.routesEcartees)
          Polyline(
            points: ligne,
            color: Couleurs.alerte,
            strokeWidth: 6,
            pattern: const StrokePattern.dotted(spacingFactor: 1.8),
          ),
        if (etape != null)
          Polyline(
            points: avancee?.devant ?? etape!.ligne,
            color: enRetrait
                ? Couleurs.vert.withValues(alpha: 0.4)
                : Couleurs.vert,
            strokeWidth: 7,
            borderColor: Colors.white,
            borderStrokeWidth: 2,
          ),
      ],
    );
  }
}

class _BoutonSignaler extends StatelessWidget {
  const _BoutonSignaler(this.action);

  /// `null` sans réseau : un signalement n'attend pas (EF5.3).
  final VoidCallback? action;

  @override
  Widget build(BuildContext context) => FilledButton.icon(
    style: FilledButton.styleFrom(
      backgroundColor: Colors.white,
      foregroundColor: Couleurs.encre,
      disabledBackgroundColor: Colors.white70,
      minimumSize: const Size(64, 54),
      padding: const EdgeInsets.symmetric(horizontal: 20),
    ),
    onPressed: action,
    icon: const Icon(Icons.flag_outlined, size: 22),
    label: const Text('Signaler'),
  );
}

class _Legende extends StatelessWidget {
  const _Legende();

  @override
  Widget build(BuildContext context) => Container(
    color: Colors.white.withValues(alpha: 0.85),
    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
    child: const Row(
      mainAxisSize: MainAxisSize.min,
      spacing: 4,
      children: [
        CircleAvatar(radius: 3, backgroundColor: Couleurs.alerte),
        CircleAvatar(radius: 3, backgroundColor: Couleurs.alerte),
        CircleAvatar(radius: 3, backgroundColor: Couleurs.alerte),
        SizedBox(width: 2),
        Text(
          'Route écartée',
          style: TextStyle(fontSize: 12, color: Couleurs.encre),
        ),
      ],
    ),
  );
}

/// Les colis à livrer, numérotés, et la position du livreur.
class _Marques extends StatelessWidget {
  const _Marques(this.tournee, {required this.releve});

  static const _bleu = Color(0xFF1A73E8);

  final Tournee tournee;
  final Releve? releve;

  @override
  Widget build(BuildContext context) => MarkerLayer(
    markers: [
      // À l'envers : le prochain colis reste au-dessus des autres.
      for (final (i, point)
          in tournee.restants.toList().indexed.toList().reversed)
        Marker(
          point: point.position,
          width: i == 0 ? 40 : 30,
          height: i == 0 ? 40 : 30,
          child: Semantics(
            label: 'Colis ${point.rang ?? 'sans rang'}, ${point.libelle}',
            excludeSemantics: true,
            child: _Pastille(point, prochain: i == 0),
          ),
        ),
      if (releve != null)
        Marker(
          point: releve!.position,
          width: 44,
          height: 44,
          child: Semantics(
            label: 'Votre position',
            child: DecoratedBox(
              decoration: BoxDecoration(
                color: _bleu.withValues(alpha: 0.2),
                shape: BoxShape.circle,
              ),
              child: Center(
                child: Container(
                  width: 20,
                  height: 20,
                  decoration: BoxDecoration(
                    color: _bleu,
                    shape: BoxShape.circle,
                    border: Border.all(color: Colors.white, width: 3),
                  ),
                ),
              ),
            ),
          ),
        ),
    ],
  );
}

class _Pastille extends StatelessWidget {
  const _Pastille(this.point, {required this.prochain});

  final PointLivraison point;
  final bool prochain;

  @override
  Widget build(BuildContext context) {
    final couleur = point.acces == Acces.inaccessible
        ? Couleurs.alerte
        : Couleurs.vert;
    return DecoratedBox(
      decoration: BoxDecoration(
        color: prochain ? couleur : Colors.white,
        shape: BoxShape.circle,
        border: Border.all(color: prochain ? Colors.white : couleur, width: 3),
      ),
      child: Center(
        child: MediaQuery.withNoTextScaling(
          child: Text(
            point.rang == null ? '–' : '${point.rang}',
            style: TextStyle(
              fontFamily: 'Urbanist',
              fontSize: prochain ? 18 : 13,
              height: 1,
              fontWeight: FontWeight.w700,
              color: prochain ? Colors.white : couleur,
            ),
          ),
        ),
      ),
    );
  }
}

class _CarteProchain extends StatelessWidget {
  const _CarteProchain({
    required this.point,
    required this.engin,
    required this.etape,
    required this.avancee,
    required this.arrive,
    required this.ouvrirListe,
  });

  final PointLivraison point;
  final Engin engin;
  final Etape? etape;
  final Avancee? avancee;
  final bool arrive;
  final VoidCallback ouvrirListe;

  String get _detail {
    if (point.acces == Acces.inaccessible) {
      return 'Inaccessible en ${engin.nom.toLowerCase()} : voie interdite';
    }
    final etape = this.etape;
    if (etape == null) return 'Pas encore dans l’ordre';
    if (arrive) return 'Vous y êtes';
    final reste = avancee?.aFaireM ?? etape.distanceKm * 1000;
    final minutes = math.max(
      1,
      (etape.dureeMin * (avancee?.part ?? 1)).round(),
    );
    return '${distanceProche(reste)}, environ $minutes min';
  }

  @override
  Widget build(BuildContext context) {
    final textes = Theme.of(context).textTheme;
    return Material(
      color: Couleurs.vert,
      borderRadius: BorderRadius.circular(24),
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Row(
          spacing: 14,
          children: [
            CircleAvatar(
              radius: 24,
              backgroundColor: Colors.white,
              child: MediaQuery.withNoTextScaling(
                child: Text(
                  point.rang == null ? '–' : '${point.rang}',
                  style: const TextStyle(
                    fontFamily: 'Urbanist',
                    fontSize: 22,
                    fontWeight: FontWeight.w700,
                    color: Couleurs.vertFonce,
                  ),
                ),
              ),
            ),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    point.libelle,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: textes.titleLarge?.copyWith(
                      fontSize: 21,
                      height: 1.2,
                      color: Colors.white,
                    ),
                  ),
                  Text(
                    _detail,
                    style: textes.bodyLarge?.copyWith(
                      color: Colors.white,
                      fontWeight: FontWeight.w500,
                    ),
                  ),
                  if (point.acces == Acces.routeDegradee)
                    Text(
                      'Accès par une route dégradée',
                      style: textes.bodyMedium?.copyWith(color: Colors.white),
                    ),
                ],
              ),
            ),
            IconButton(
              tooltip: 'Tous les colis',
              onPressed: ouvrirListe,
              icon: const Icon(Icons.format_list_numbered),
              style: IconButton.styleFrom(
                backgroundColor: Colors.white24,
                foregroundColor: Colors.white,
                minimumSize: const Size.square(48),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Ce qu'il reste à faire, et les deux gros boutons (EF2.4).
class _Commandes extends StatelessWidget {
  const _Commandes({
    required this.tournee,
    required this.etape,
    required this.avancee,
    required this.envoi,
    required this.marquer,
  });

  final Tournee tournee;
  final Etape? etape;
  final Avancee? avancee;
  final bool envoi;
  final ValueChanged<StatutLivraison> marquer;

  @override
  Widget build(BuildContext context) {
    final textes = Theme.of(context).textTheme;
    final restants = tournee.restants.toList();
    final itineraire = tournee.itineraire;
    var minutes = 0.0;
    var km = 0.0;
    for (final point in restants) {
      final e = tournee.etapeVers(point);
      if (e == null) continue;
      final enCours = e == etape;
      minutes += e.dureeMin * (enCours ? avancee?.part ?? 1 : 1);
      minutes += itineraire!.arretMin;
      km += enCours && avancee != null ? avancee!.aFaireM / 1000 : e.distanceKm;
    }
    final fin = DateTime.now().add(Duration(seconds: (minutes * 60).round()));

    Widget info(String nom, String valeur) => Text.rich(
      TextSpan(
        text: '$nom ',
        children: [
          TextSpan(
            text: valeur,
            style: const TextStyle(
              color: Couleurs.encre,
              fontWeight: FontWeight.w700,
            ),
          ),
        ],
      ),
      style: textes.bodyLarge?.copyWith(color: Couleurs.discret),
    );
    Widget bouton(
      IconData icone,
      String texte,
      StatutLivraison statut, {
      required Color fond,
      required Color encre,
    }) => FilledButton(
      style: FilledButton.styleFrom(
        backgroundColor: fond,
        foregroundColor: encre,
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 14),
      ),
      onPressed: envoi ? null : () => marquer(statut),
      child: FittedBox(
        child: Row(spacing: 8, children: [Icon(icone, size: 24), Text(texte)]),
      ),
    );

    return Material(
      color: Colors.white,
      borderRadius: const BorderRadius.vertical(top: Radius.circular(28)),
      child: SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(20, 16, 20, 16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            spacing: 14,
            children: [
              Wrap(
                alignment: WrapAlignment.spaceBetween,
                spacing: 16,
                children: [
                  if (minutes > 0) info('Fin prévue', heure(fin)),
                  info(
                    'Reste',
                    '${restants.length} colis'
                        '${km > 0 ? ', ${distance(km)}' : ''}',
                  ),
                ],
              ),
              Row(
                spacing: 12,
                children: [
                  Expanded(
                    flex: 2,
                    child: bouton(
                      Icons.person_off_outlined,
                      'Absent',
                      StatutLivraison.clientAbsent,
                      fond: Couleurs.page,
                      encre: Couleurs.encre,
                    ),
                  ),
                  Expanded(
                    flex: 3,
                    child: bouton(
                      Icons.check,
                      'Livré',
                      StatutLivraison.livre,
                      fond: Couleurs.vert,
                      encre: Colors.white,
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// La tournée est terminée et archivée (EF2.5).
class _Bilan extends StatelessWidget {
  const _Bilan({
    required this.tournee,
    required this.km,
    required this.enAttente,
  });

  final Tournee? tournee;
  final double km;

  /// Finie sans réseau : le serveur ne la connaît pas encore.
  final bool enAttente;

  @override
  Widget build(BuildContext context) {
    final textes = Theme.of(context).textTheme;
    final livres = tournee?.livres ?? 0;
    final absents =
        tournee?.points
            .where((p) => p.statut == StatutLivraison.clientAbsent)
            .length ??
        0;
    Widget ligne(String valeur, String nom) => Padding(
      padding: const EdgeInsets.only(top: 14),
      child: Text.rich(
        TextSpan(
          text: valeur,
          children: [
            TextSpan(
              text: ' $nom',
              style: textes.titleMedium?.copyWith(color: Colors.white),
            ),
          ],
        ),
        style: textes.displaySmall?.copyWith(color: Colors.white),
      ),
    );
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(20),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: 14,
              children: [
                Panneau(
                  couleur: Couleurs.vert,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Semantics(
                        header: true,
                        child: Text(
                          'Tournée terminée',
                          style: textes.titleLarge?.copyWith(
                            color: Colors.white,
                          ),
                        ),
                      ),
                      ligne(
                        '$livres',
                        livres > 1 ? 'colis livrés' : 'colis livré',
                      ),
                      if (absents > 0)
                        ligne(
                          '$absents',
                          absents > 1 ? 'clients absents' : 'client absent',
                        ),
                      if (km > 0)
                        ligne(
                          km.toStringAsFixed(1).replaceFirst('.', ','),
                          'km parcourus',
                        ),
                      const SizedBox(height: 8),
                      const Trajet(hauteur: 130),
                    ],
                  ),
                ),
                if (enAttente)
                  const Bandeau((
                    texte:
                        'Gardée dans votre téléphone. Elle partira toute '
                        'seule au retour du réseau.',
                    alerte: false,
                    bouton: null,
                    action: null,
                  )),
                FilledButton(
                  onPressed: () =>
                      Navigator.popUntil(context, (route) => route.isFirst),
                  child: const Text('Retour à l’accueil'),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
