import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:http/http.dart' as http;
import 'package:latlong2/latlong.dart';
import 'package:material_ui/material_ui.dart';

import 'theme.dart';

/// Le centre-ville, assez au nord pour ne pas remplir l'écran de mer.
const centreLome = LatLng(6.1450, 1.2228);

/// Rectangle autour de `ZONE_LOME` (`api/app/geographie.py`), qui seule décide
/// si un point est accepté.
final limitesCarte = LatLngBounds(
  const LatLng(6.10, 1.07),
  const LatLng(6.35, 1.40),
);

/// Fond de carte OpenStreetMap, avec par-dessus les [couches] de l'écran.
///
/// Règles du service (operations.osmfoundation.org/policies/tiles) : se nommer,
/// laisser la mention des auteurs visible, et ne jamais télécharger la carte à
/// l'avance. Seules les zones déjà regardées restent dans le téléphone.
class CarteLome extends StatelessWidget {
  const CarteLome({
    super.key,
    this.controleur,
    this.couches = const [],
    this.avecMention = true,
    this.toucher,
    this.deplacer,
    this.margeTuiles = 1,
    this.horsLigne,
  });

  final MapController? controleur;
  final List<Widget> couches;

  /// À éteindre seulement si l'écran place lui-même [MentionCarte], au-dessus
  /// d'un panneau qui la cacherait.
  final bool avecMention;
  final ValueChanged<LatLng>? toucher;

  /// Le livreur a bougé la carte avec les doigts.
  final VoidCallback? deplacer;

  /// Tuiles chargées d'avance autour de l'écran. Zéro ménage les données quand
  /// la carte avance toute seule.
  final int margeTuiles;

  /// Au retour du réseau, les tuiles manquées sont redemandées.
  final ValueListenable<bool>? horsLigne;

  /// Remplacé dans les tests, qui ne vont pas sur Internet.
  @visibleForTesting
  static TileProvider Function() fabriquerTuiles = tuilesEnCache;

  static const _adresse = String.fromEnvironment(
    'CARTE_URL',
    defaultValue: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
  );

  @override
  Widget build(BuildContext context) => Semantics(
    label: 'Carte de Lomé',
    child: FlutterMap(
      mapController: controleur,
      options: MapOptions(
        initialCenter: centreLome,
        initialZoom: 14,
        minZoom: 11,
        maxZoom: 19,
        backgroundColor: const Color(0xFFEEF0EC),
        onTap: toucher == null ? null : (_, position) => toucher!(position),
        onPositionChanged: (_, geste) {
          if (geste) deplacer?.call();
        },
        cameraConstraint: CameraConstraint.containCenter(bounds: limitesCarte),
        // Le nord reste en haut : une rotation involontaire désoriente.
        interactionOptions: const InteractionOptions(
          flags: InteractiveFlag.all & ~InteractiveFlag.rotate,
          // Sinon la carte prend le clavier au champ de recherche.
          keyboardOptions: KeyboardOptions.disabled(),
        ),
      ),
      children: [
        _Tuiles(adresse: _adresse, marge: margeTuiles, horsLigne: horsLigne),
        ...couches,
        if (avecMention)
          const Align(alignment: Alignment.bottomRight, child: MentionCarte()),
      ],
    ),
  );
}

/// Tuiles téléchargées une fois, puis relues dans le téléphone.
///
/// Sans durée choisie, la carte déjà vue disparaît dès que le réseau est coupé.
/// Le serveur permet de réutiliser une tuile pendant 7 jours.
TileProvider tuilesEnCache({http.Client? client, String? dossier}) =>
    NetworkTileProvider(
      httpClient: client,
      headers: {'User-Agent': 'com.tcc2320.mobile/1.0.0'},
      cachingProvider: BuiltInMapCachingProvider.getOrCreateInstance(
        cacheDirectory: dossier,
        overrideFreshAge: const Duration(days: 7),
        maxCacheSize: 100 * 1000 * 1000,
      ),
    );

class _Tuiles extends StatefulWidget {
  const _Tuiles({
    required this.adresse,
    required this.marge,
    required this.horsLigne,
  });

  final String adresse;
  final int marge;
  final ValueListenable<bool>? horsLigne;

  @override
  State<_Tuiles> createState() => _TuilesState();
}

class _TuilesState extends State<_Tuiles> {
  // Gardé d'un affichage à l'autre, pour ne pas rouvrir les connexions.
  late final TileProvider _fournisseur = CarteLome.fabriquerTuiles();
  final _recharge = StreamController<void>.broadcast();

  @override
  void initState() {
    super.initState();
    widget.horsLigne?.addListener(_reseauChange);
  }

  @override
  void dispose() {
    widget.horsLigne?.removeListener(_reseauChange);
    _recharge.close();
    super.dispose();
  }

  void _reseauChange() {
    if (!widget.horsLigne!.value) _recharge.add(null);
  }

  @override
  Widget build(BuildContext context) => TileLayer(
    urlTemplate: widget.adresse,
    maxNativeZoom: 19,
    panBuffer: widget.marge,
    reset: _recharge.stream,
    tileProvider: _fournisseur,
    // Une tuile manquée faute de réseau est redemandée quand on y revient.
    evictErrorTileStrategy: EvictErrorTileStrategy.notVisibleRespectMargin,
  );
}

/// Mention obligatoire des auteurs de la carte, à ne jamais recouvrir.
class MentionCarte extends StatelessWidget {
  const MentionCarte({super.key});

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    child: GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTap: () => showDialog<void>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('À propos de la carte'),
          content: const SelectableText(
            'Carte et données © les contributeurs d’OpenStreetMap, '
            'sous licence ODbL.\n\n'
            'Droits : openstreetmap.org/copyright\n'
            'Corriger une erreur : openstreetmap.org/fixthemap',
          ),
          actions: [
            TextButton(
              onPressed: () => showLicensePage(context: context),
              child: const Text('Licences'),
            ),
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Fermer'),
            ),
          ],
        ),
      ),
      child: Container(
        color: Colors.white.withValues(alpha: 0.85),
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
        child: const Text(
          '© OpenStreetMap',
          style: TextStyle(fontSize: 12, color: Couleurs.encre),
        ),
      ),
    ),
  );
}
