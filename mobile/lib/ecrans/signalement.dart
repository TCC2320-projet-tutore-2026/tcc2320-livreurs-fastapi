import 'package:flutter_map/flutter_map.dart';
import 'package:material_ui/material_ui.dart';

import '../compte.dart';
import '../composants.dart';
import '../signalement.dart';
import '../theme.dart';

/// La rue choisie, allumée sur la carte, ou l'endroit touché en attendant.
class CoucheSignalement extends StatelessWidget {
  const CoucheSignalement(this.signalisation, {super.key});

  final Signalisation signalisation;

  @override
  Widget build(BuildContext context) {
    final endroit = signalisation.endroit;
    if (signalisation.cherche && endroit != null) {
      return CircleLayer(
        circles: [
          CircleMarker(
            point: endroit,
            radius: 18,
            color: Couleurs.vert.withValues(alpha: 0.25),
            borderColor: Couleurs.vert,
            borderStrokeWidth: 3,
          ),
        ],
      );
    }
    return PolylineLayer(
      polylines: [
        for (final ligne in signalisation.rue?.lignes ?? const [])
          Polyline(
            points: ligne,
            color: Couleurs.vert,
            strokeWidth: 13,
            borderColor: Colors.white,
            borderStrokeWidth: 2,
          ),
      ],
    );
  }
}

/// En haut de la carte : quoi faire, ce qui se passe, ou ce qui a échoué.
class AideSignalement extends StatelessWidget {
  const AideSignalement(this.signalisation, {super.key});

  final Signalisation signalisation;

  @override
  Widget build(BuildContext context) {
    if (signalisation.envoi) return const Attente('Envoi du signalement…');
    if (signalisation.cherche) return const Attente('Recherche de la rue…');
    if (signalisation.erreur case final erreur?) {
      return Bandeau((texte: erreur, alerte: true, bouton: null, action: null));
    }
    return Semantics(
      liveRegion: true,
      child: Material(
        color: Colors.white,
        borderRadius: BorderRadius.circular(26),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 14),
          child: Text(
            'Touchez la rue à signaler',
            textAlign: TextAlign.center,
            style: Theme.of(context).textTheme.titleMedium,
          ),
        ),
      ),
    );
  }
}

/// Les quatre choix, par-dessus la carte (EF5.1).
class PanneauSignalement extends StatelessWidget {
  const PanneauSignalement({
    super.key,
    required this.signalisation,
    required this.engin,
    required this.envoyer,
    required this.fermer,
  });

  final Signalisation signalisation;

  /// L'engin du livreur, proposé en premier pour une voie interdite.
  final Engin engin;
  final void Function(TypeSignalement type, Engin? engin) envoyer;
  final VoidCallback fermer;

  @override
  Widget build(BuildContext context) {
    final rue = signalisation.rue;
    return Material(
      color: Colors.white,
      borderRadius: const BorderRadius.vertical(top: Radius.circular(28)),
      clipBehavior: Clip.antiAlias,
      child: SafeArea(
        top: false,
        child: AnimatedSize(
          duration: MediaQuery.disableAnimationsOf(context)
              ? Duration.zero
              : const Duration(milliseconds: 220),
          curve: Curves.easeOutCubic,
          alignment: Alignment.topCenter,
          child: ConstrainedBox(
            constraints: BoxConstraints(
              // La carte reste visible, même avec de très grands textes.
              maxHeight: MediaQuery.sizeOf(context).height * 0.6,
            ),
            child: SingleChildScrollView(
              padding: const EdgeInsets.fromLTRB(20, 18, 20, 20),
              child: rue == null
                  ? FilledButton(
                      style: FilledButton.styleFrom(
                        backgroundColor: Couleurs.page,
                        foregroundColor: Couleurs.encre,
                        minimumSize: const Size.fromHeight(58),
                      ),
                      onPressed: fermer,
                      child: const Text('Annuler'),
                    )
                  // Une autre rue touchée : on repart des quatre choix.
                  : _Choix(
                      key: ValueKey(rue.id),
                      rue: rue,
                      engin: engin,
                      envoyer: signalisation.envoi || signalisation.cherche
                          ? null
                          : envoyer,
                      fermer: fermer,
                    ),
            ),
          ),
        ),
      ),
    );
  }
}

class _Choix extends StatefulWidget {
  const _Choix({
    super.key,
    required this.rue,
    required this.engin,
    required this.envoyer,
    required this.fermer,
  });

  final Rue rue;
  final Engin engin;
  final void Function(TypeSignalement type, Engin? engin)? envoyer;
  final VoidCallback fermer;

  @override
  State<_Choix> createState() => _ChoixState();
}

class _ChoixState extends State<_Choix> {
  /// « Voie interdite » est choisi : il reste à dire à quel engin.
  bool _interdite = false;

  @override
  Widget build(BuildContext context) {
    final textes = Theme.of(context).textTheme;
    final envoyer = widget.envoyer;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 14,
      children: [
        Row(
          spacing: 12,
          children: [
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Semantics(
                    header: true,
                    child: Text(
                      widget.rue.nom,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: textes.titleLarge?.copyWith(fontSize: 20),
                    ),
                  ),
                  Text(
                    _interdite
                        ? 'Interdite à quel engin ?'
                        : widget.rue.connue ?? 'Que se passe-t-il ici ?',
                    style: textes.bodyMedium,
                  ),
                ],
              ),
            ),
            IconButton(
              tooltip: _interdite ? 'Retour aux choix' : 'Fermer',
              onPressed: _interdite
                  ? () => setState(() => _interdite = false)
                  : widget.fermer,
              icon: Icon(_interdite ? Icons.arrow_back : Icons.close),
              style: IconButton.styleFrom(
                backgroundColor: Couleurs.page,
                foregroundColor: Couleurs.encre,
                minimumSize: const Size.square(48),
              ),
            ),
          ],
        ),
        if (_interdite)
          _Paire([
            for (final engin in [
              widget.engin,
              ...Engin.values.where((e) => e != widget.engin),
            ])
              _Tuile(
                icone: engin.icone,
                nom: engin.nom,
                action: envoyer == null
                    ? null
                    : () => envoyer(TypeSignalement.voieInterdite, engin),
              ),
          ])
        else
          for (final paire in const [
            [TypeSignalement.routeDegradee, TypeSignalement.embouteillage],
            [TypeSignalement.voieInterdite, TypeSignalement.routePraticable],
          ])
            _Paire([
              for (final type in paire)
                _Tuile(
                  icone: type.icone,
                  nom: type.nom,
                  bon: type == TypeSignalement.routePraticable,
                  action: envoyer == null
                      ? null
                      : type == TypeSignalement.voieInterdite
                      ? () => setState(() => _interdite = true)
                      : () => envoyer(type, null),
                ),
            ]),
      ],
    );
  }
}

class _Paire extends StatelessWidget {
  const _Paire(this.tuiles);

  final List<Widget> tuiles;

  @override
  Widget build(BuildContext context) => IntrinsicHeight(
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 10,
      children: [for (final tuile in tuiles) Expanded(child: tuile)],
    ),
  );
}

class _Tuile extends StatelessWidget {
  const _Tuile({
    required this.icone,
    required this.nom,
    required this.action,
    this.bon = false,
  });

  final IconData icone;
  final String nom;
  final VoidCallback? action;

  /// Une bonne nouvelle, en vert.
  final bool bon;

  @override
  Widget build(BuildContext context) {
    final encre = bon ? Couleurs.vertFonce : Couleurs.encre;
    return Semantics(
      button: true,
      enabled: action != null,
      child: Material(
        color: bon ? Couleurs.vertPale : Couleurs.page,
        borderRadius: BorderRadius.circular(20),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: action,
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              spacing: 8,
              children: [
                Icon(icone, size: 28, color: encre),
                Text(
                  nom,
                  style: Theme.of(context).textTheme.titleMedium
                      ?.copyWith(fontSize: 16, color: encre),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
