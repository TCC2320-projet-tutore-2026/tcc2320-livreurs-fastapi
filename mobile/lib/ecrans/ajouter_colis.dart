import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/services.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';
import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../carte.dart';
import '../formulaire.dart';
import '../theme.dart';
import '../tournee.dart';
import 'choix_priorite.dart';

/// Ajouter des colis à la suite, par le nom du lieu ou sur la carte (EF2.1).
class EcranAjouterColis extends StatefulWidget {
  const EcranAjouterColis({super.key});

  @override
  State<EcranAjouterColis> createState() => _EcranAjouterColisState();
}

class _EcranAjouterColisState extends State<EcranAjouterColis> with Envoi {
  final _carte = MapController();
  final _recherche = TextEditingController();
  final _saisie = FocusNode();
  final _nom = TextEditingController();
  Timer? _attente;

  /// `null` tant qu'aucune recherche n'a abouti.
  List<Lieu>? _lieux;
  String? _erreurRecherche;

  LatLng? _endroit;
  bool _parRecherche = false;

  /// Nom du colis qui vient d'être ajouté.
  String? _ajoute;
  bool _urgent = false;

  @override
  void dispose() {
    _attente?.cancel();
    _carte.dispose();
    _recherche.dispose();
    _saisie.dispose();
    _nom.dispose();
    super.dispose();
  }

  void _taper(String saisie) {
    _attente?.cancel();
    final texte = saisie.trim();
    setState(() {
      _erreurRecherche = null;
      if (texte.length < 2) _lieux = null;
      // Il cherche autre chose : la liste a besoin de la place.
      if (texte.isNotEmpty) _endroit = null;
    });
    if (texte.length < 2) return;
    // Une seule demande quand le livreur a fini de taper.
    _attente = Timer(const Duration(milliseconds: 350), () => _chercher(texte));
  }

  Future<void> _chercher(String texte) async {
    List<Lieu>? lieux;
    String? message;
    try {
      lieux = await Tournees.de(context).chercher(texte);
    } on ErreurApi catch (e) {
      message = e.message;
    }
    // Le livreur a continué à taper, ou a déjà choisi.
    if (!mounted || texte != _recherche.text.trim()) return;
    setState(() {
      _lieux = lieux;
      _erreurRecherche = message;
    });
  }

  void _choisirLieu(Lieu lieu) =>
      _choisir(LatLng(lieu.latitude, lieu.longitude), lieu.nom, zoom: 17);

  Future<void> _toucherCarte(LatLng endroit) async {
    if (enCours) return;
    _choisir(endroit, '');
    final rue = await Tournees.de(context)
        .nommerRue(endroit.latitude, endroit.longitude);
    if (!mounted || _endroit != endroit || _nom.text.isNotEmpty) return;
    if (rue != null) _nom.text = rue;
  }

  void _choisir(LatLng endroit, String nom, {double? zoom}) {
    _attente?.cancel();
    _saisie.unfocus();
    _recherche.clear();
    setState(() {
      _lieux = null;
      _erreurRecherche = null;
      _endroit = endroit;
      _parRecherche = nom.isNotEmpty;
      _nom.text = nom;
      _urgent = false;
      erreur = null;
      erreurs = const {};
    });
    // Au-dessus du panneau, qui le cacherait.
    _carte.move(
      endroit,
      zoom ?? _carte.camera.zoom,
      offset: const Offset(0, -110),
    );
  }

  Future<void> _ajouter() async {
    final endroit = _endroit!;
    final nom = _nom.text.trim().isEmpty
        ? 'Point sur la carte'
        : _nom.text.trim();
    final tournees = Tournees.de(context);
    final fait = await envoyer(
      () => tournees.ajouter(
        libelle: nom,
        latitude: endroit.latitude,
        longitude: endroit.longitude,
        urgent: _urgent,
      ),
    );
    if (!fait || !mounted) return;
    setState(() {
      _endroit = null;
      _ajoute = nom;
    });
    // Le clavier revient pour le colis suivant.
    if (_parRecherche) _saisie.requestFocus();
  }

  @override
  Widget build(BuildContext context) {
    final points = Tournees.de(context).enCours?.points ?? const [];
    final nombre = points.where((p) => p.aLivrer).length;
    return AnnotatedRegion<SystemUiOverlayStyle>(
      value: barreEtat,
      child: Scaffold(
        body: Stack(
          children: [
            CarteLome(
              controleur: _carte,
              toucher: _toucherCarte,
              avecMention: false,
              couches: [
                MarkerLayer(
                  markers: [
                    for (final point in points)
                      Marker(
                        point: LatLng(point.latitude, point.longitude),
                        width: 18,
                        height: 18,
                        child: const DecoratedBox(
                          decoration: BoxDecoration(
                            color: Couleurs.vert,
                            shape: BoxShape.circle,
                            border: Border.fromBorderSide(
                              BorderSide(color: Colors.white, width: 3),
                            ),
                          ),
                        ),
                      ),
                    if (_endroit case final endroit?)
                      Marker(
                        point: endroit,
                        width: 56,
                        height: 56,
                        alignment: Alignment.topCenter,
                        child: const Icon(
                          Icons.location_on,
                          size: 56,
                          color: Couleurs.vert,
                          shadows: [Shadow(color: Colors.white, blurRadius: 6)],
                        ),
                      ),
                  ],
                ),
              ],
            ),
            SafeArea(
              bottom: false,
              child: LayoutBuilder(
                builder: (context, place) => Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Padding(
                      padding: const EdgeInsets.fromLTRB(14, 8, 14, 8),
                      child: _BarreRecherche(
                        controleur: _recherche,
                        focus: _saisie,
                        taper: _taper,
                      ),
                    ),
                    // Vide, cette place laisse passer les doigts jusqu'à la carte.
                    Expanded(
                      child: _lieux == null && _erreurRecherche == null
                          ? const SizedBox()
                          : Align(
                              alignment: Alignment.topCenter,
                              child: _Resultats(
                                lieux: _lieux ?? const [],
                                erreur: _erreurRecherche,
                                choisir: _choisirLieu,
                              ),
                            ),
                    ),
                    const Align(
                      alignment: Alignment.bottomRight,
                      child: MentionCarte(),
                    ),
                    if (_endroit != null)
                      ConstrainedBox(
                        constraints: BoxConstraints(
                          // Laisse la recherche et la mention de la carte.
                          maxHeight: math.max(
                            0,
                            place.maxHeight -
                                75 -
                                MediaQuery.textScalerOf(context).scale(40),
                          ),
                        ),
                        child: _Feuille(
                          children: [
                            if (_parRecherche)
                              Text(
                                _nom.text,
                                style: Theme.of(context).textTheme.titleLarge
                                    ?.copyWith(fontSize: 20),
                              )
                            else
                              Champ(
                                nom: 'Nom du colis',
                                controleur: _nom,
                                change: () => corriger('libelleRepere'),
                                erreur: erreurs['libelleRepere'],
                                longueurMax: 200,
                                fond: Couleurs.page,
                                valider: _ajouter,
                              ),
                            const SizedBox(height: 14),
                            ChoixPriorite(
                              urgent: _urgent,
                              changer: (urgent) =>
                                  setState(() => _urgent = urgent),
                            ),
                            const SizedBox(height: 14),
                            MessageErreur(erreur),
                            BoutonEnvoi(
                              texte: 'Ajouter ce colis',
                              enCours: enCours,
                              action: _ajouter,
                            ),
                          ],
                        ),
                      )
                    else if (nombre > 0)
                      SafeArea(
                        top: false,
                        child: Padding(
                          padding: const EdgeInsets.fromLTRB(14, 8, 14, 14),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            spacing: 8,
                            children: [
                              if (_ajoute case final nom?) _Ajoute(nom),
                              FilledButton(
                                onPressed: () => Navigator.pop(context),
                                child: Text('Voir ma tournée, $nombre colis'),
                              ),
                            ],
                          ),
                        ),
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

/// Confirmation posée au-dessus du bouton : un message flottant le cacherait.
class _Ajoute extends StatelessWidget {
  const _Ajoute(this.nom);

  final String nom;

  @override
  Widget build(BuildContext context) => Semantics(
    liveRegion: true,
    child: Material(
      color: Couleurs.vertPale,
      borderRadius: BorderRadius.circular(18),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
        child: Row(
          spacing: 10,
          children: [
            const Icon(Icons.check, size: 20, color: Couleurs.vertFonce),
            Expanded(
              child: Text(
                '$nom est ajouté',
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: Theme.of(context).textTheme.titleMedium
                    ?.copyWith(color: Couleurs.vertFonce),
              ),
            ),
          ],
        ),
      ),
    ),
  );
}

class _BarreRecherche extends StatelessWidget {
  const _BarreRecherche({
    required this.controleur,
    required this.focus,
    required this.taper,
  });

  final TextEditingController controleur;
  final FocusNode focus;
  final ValueChanged<String> taper;

  @override
  Widget build(BuildContext context) => Material(
    color: Colors.white,
    elevation: 3,
    shadowColor: Colors.black38,
    borderRadius: BorderRadius.circular(29),
    child: Row(
      children: [
        const SizedBox(width: 5),
        IconButton(
          tooltip: 'Retour',
          onPressed: () => Navigator.maybePop(context),
          icon: const Icon(Icons.arrow_back_ios_new, size: 20),
        ),
        Expanded(
          child: Semantics(
            label: 'Chercher un lieu',
            child: TextField(
              controller: controleur,
              focusNode: focus,
              autofocus: true,
              onChanged: taper,
              autocorrect: false,
              textInputAction: TextInputAction.search,
              inputFormatters: [LengthLimitingTextInputFormatter(100)],
              style: Theme.of(context).textTheme.bodyLarge,
              decoration: const InputDecoration(
                hintText: 'Pharmacie, marché, quartier…',
                hintStyle: TextStyle(color: Couleurs.discret),
                border: InputBorder.none,
                contentPadding: EdgeInsets.symmetric(vertical: 17),
              ),
            ),
          ),
        ),
        ValueListenableBuilder(
          valueListenable: controleur,
          builder: (_, valeur, _) => valeur.text.isEmpty
              ? const SizedBox(width: 20)
              : IconButton(
                  tooltip: 'Effacer',
                  onPressed: () {
                    controleur.clear();
                    taper('');
                  },
                  icon: const Icon(Icons.close, size: 20),
                ),
        ),
      ],
    ),
  );
}

class _Resultats extends StatelessWidget {
  const _Resultats({
    required this.lieux,
    required this.erreur,
    required this.choisir,
  });

  final List<Lieu> lieux;
  final String? erreur;
  final ValueChanged<Lieu> choisir;

  @override
  Widget build(BuildContext context) {
    final textes = Theme.of(context).textTheme;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 14),
      child: Material(
        color: Colors.white,
        elevation: 3,
        shadowColor: Colors.black38,
        borderRadius: BorderRadius.circular(24),
        clipBehavior: Clip.antiAlias,
        child: lieux.isEmpty
            ? Semantics(
                liveRegion: true,
                child: Padding(
                  padding: const EdgeInsets.all(18),
                  child: Text(
                    erreur ??
                        'Aucun lieu trouvé. Essayez un autre nom, ou touchez '
                            'l’endroit sur la carte.',
                    style: textes.bodyLarge,
                  ),
                ),
              )
            : ListView.separated(
                shrinkWrap: true,
                padding: const EdgeInsets.symmetric(vertical: 6),
                itemCount: lieux.length,
                separatorBuilder: (_, _) => const Divider(
                  height: 1,
                  indent: 18,
                  endIndent: 18,
                  color: Couleurs.page,
                ),
                itemBuilder: (_, i) => InkWell(
                  onTap: () => choisir(lieux[i]),
                  child: Padding(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 18,
                      vertical: 9,
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(lieux[i].nom, style: textes.titleMedium),
                        Text(lieux[i].categorie, style: textes.bodyMedium),
                      ],
                    ),
                  ),
                ),
              ),
      ),
    );
  }
}

/// Panneau blanc posé en bas de la carte.
class _Feuille extends StatelessWidget {
  const _Feuille({required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Material(
    color: Colors.white,
    elevation: 8,
    borderRadius: const BorderRadius.vertical(top: Radius.circular(28)),
    clipBehavior: Clip.antiAlias,
    child: SafeArea(
      top: false,
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(20, 20, 20, 16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          mainAxisSize: MainAxisSize.min,
          children: children,
        ),
      ),
    ),
  );
}
