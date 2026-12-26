import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';

import '../compte.dart';
import '../composants.dart';
import '../position.dart';
import '../theme.dart';

/// Moto ou voiture (EF1.3).
class ChoixEngin extends StatelessWidget {
  const ChoixEngin({super.key, required this.choisi, required this.changer});

  final Engin? choisi;
  final ValueChanged<Engin> changer;

  @override
  Widget build(BuildContext context) => Row(
    spacing: 10,
    children: [
      for (final engin in Engin.values)
        Expanded(
          child: Semantics(
            inMutuallyExclusiveGroup: true,
            checked: engin == choisi,
            child: Material(
              color: engin == choisi ? Couleurs.vert : Colors.white,
              borderRadius: BorderRadius.circular(18),
              clipBehavior: Clip.antiAlias,
              child: InkWell(
                onTap: () => changer(engin),
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 12),
                  child: IconTheme(
                    data: IconThemeData(
                      size: 30,
                      color: engin == choisi ? Colors.white : Couleurs.discret,
                    ),
                    child: Column(
                      children: [
                        Icon(engin.icone),
                        const SizedBox(height: 4),
                        Text(
                          engin.nom,
                          style: Theme.of(context).textTheme.titleMedium
                              ?.copyWith(
                                color: engin == choisi
                                    ? Colors.white
                                    : Couleurs.discret,
                              ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
    ],
  );
}

/// Accord à la géolocalisation (EF1.4), éteint tant que le livreur n'a pas dit oui.
///
/// L'accord n'est donné que si le téléphone autorise aussi la position : sinon
/// l'interrupteur dirait oui alors que rien ne marcherait.
class AccordPosition extends StatefulWidget {
  const AccordPosition({
    super.key,
    required this.accord,
    required this.changer,
    this.actif = true,
  });

  final bool accord;
  final ValueChanged<bool> changer;
  final bool actif;

  @override
  State<AccordPosition> createState() => _AccordPositionState();
}

class _AccordPositionState extends State<AccordPosition> {
  AccesPosition? _refus;
  bool _demande = false;

  Future<void> _changer(bool accord) async {
    if (_demande) return;
    setState(() => _refus = null);
    if (!accord) return widget.changer(false);
    _demande = true;
    final acces = await demanderPosition();
    _demande = false;
    if (!mounted) return;
    if (acces == AccesPosition.accorde) {
      widget.changer(true);
    } else {
      setState(() => _refus = acces);
    }
  }

  @override
  Widget build(BuildContext context) {
    final textes = Theme.of(context).textTheme;
    return Panneau(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          MergeSemantics(
            child: InkWell(
              onTap: widget.actif ? () => _changer(!widget.accord) : null,
              child: Row(
                children: [
                  Expanded(
                    child: Text(
                      'Utiliser ma position',
                      style: textes.titleMedium,
                    ),
                  ),
                  Switch(
                    value: widget.accord,
                    onChanged: widget.actif ? _changer : null,
                  ),
                ],
              ),
            ),
          ),
          Text(
            'Seulement pour calculer une tournée, vous guider ou envoyer un '
            'signalement. Vous pouvez changer d’avis quand vous voulez.',
            style: textes.bodyMedium,
          ),
          if (_refus != null)
            Padding(
              padding: const EdgeInsets.only(top: 10),
              child: Semantics(
                liveRegion: true,
                child: Text(
                  _refus == AccesPosition.bloque
                      ? 'Votre téléphone bloque la position pour cette '
                            'application. Autorisez-la dans ses réglages, puis '
                            'réessayez.'
                      : 'Votre téléphone n’a pas donné la position. Vous '
                            'pourrez l’autoriser plus tard dans votre profil.',
                  style: textes.bodyMedium?.copyWith(color: Couleurs.alerte),
                ),
              ),
            ),
          Wrap(
            spacing: 16,
            children: [
              TextButton(
                style: TextButton.styleFrom(padding: EdgeInsets.zero),
                onPressed: () => _expliquer(context),
                child: const Text('En savoir plus'),
              ),
              if (_refus == AccesPosition.bloque && !kIsWeb)
                TextButton(
                  style: TextButton.styleFrom(padding: EdgeInsets.zero),
                  onPressed: ouvrirReglages,
                  child: const Text('Ouvrir les réglages'),
                ),
            ],
          ),
        ],
      ),
    );
  }
}

/// Ce que le livreur accepte, en clair (loi n° 2019-014).
void _expliquer(BuildContext context) => showModalBottomSheet<void>(
  context: context,
  isScrollControlled: true,
  builder: (context) {
    final textes = Theme.of(context).textTheme;
    Widget point(String titre, String texte) => Padding(
      padding: const EdgeInsets.only(bottom: 16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(titre, style: textes.titleMedium),
          Text(texte, style: textes.bodyMedium),
        ],
      ),
    );
    return SafeArea(
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(24, 0, 24, 24),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text('Votre position', style: textes.titleLarge),
            const SizedBox(height: 16),
            point(
              'Quand elle est envoyée',
              'Au calcul d’une tournée et à l’envoi d’un signalement, jamais '
                  'le reste du temps. Pendant la tournée, votre téléphone la '
                  'lit pour vous guider, sans nous l’envoyer.',
            ),
            point(
              'Ce qui est gardé',
              'Le trajet calculé, avec votre tournée, et l’endroit de chaque '
                  'signalement. Les autres livreurs ne voient ni votre nom ni '
                  'votre position.',
            ),
            point(
              'Si vous refusez',
              'Votre compte fonctionne, mais sans calcul de tournée, sans '
                  'guidage et sans signalement.',
            ),
            point(
              'Si vous changez d’avis',
              'Éteignez l’interrupteur dans votre profil. Si vous fermez votre '
                  'compte, votre nom et votre adresse email sont effacés. Vos '
                  'signalements restent, sans lien avec vous.',
            ),
            FilledButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('J’ai compris'),
            ),
          ],
        ),
      ),
    );
  },
);
