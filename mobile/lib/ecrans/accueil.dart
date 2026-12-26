import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../compte.dart';
import '../composants.dart';
import '../theme.dart';
import '../tournee.dart';
import 'ajouter_colis.dart';
import 'historique.dart';
import 'ma_tournee.dart';
import 'navigation.dart';
import 'profil.dart';

/// Accueil : la grande carte verte mène toujours à la tournée du moment.
class EcranAccueil extends StatefulWidget {
  const EcranAccueil({super.key});

  @override
  State<EcranAccueil> createState() => _EcranAccueilState();
}

class _EcranAccueilState extends State<EcranAccueil> {
  String? _erreur;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _charger());
  }

  Future<void> _charger() async {
    if (!mounted) return;
    final tournees = Tournees.de(context);
    setState(() => _erreur = null);
    try {
      await Future.wait([tournees.charger(), tournees.chargerTotaux()]);
    } on ErreurApi catch (e) {
      if (mounted) setState(() => _erreur = e.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    final profil = Compte.de(context).profil;
    if (profil == null) return const Scaffold();
    final tournees = Tournees.de(context);
    final textes = Theme.of(context).textTheme;
    return Scaffold(
      body: SafeArea(
        child: RefreshIndicator(
          onRefresh: _charger,
          child: ListView(
            padding: const EdgeInsets.fromLTRB(20, 20, 20, 24),
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      'Bonjour, ${profil.prenom}',
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: textes.headlineMedium,
                    ),
                  ),
                  const SizedBox(width: 12),
                  IconButton(
                    tooltip: 'Mon profil',
                    onPressed: () => ouvrir(context, const EcranProfil()),
                    style: IconButton.styleFrom(
                      backgroundColor: Couleurs.vert,
                      foregroundColor: Colors.white,
                      minimumSize: const Size.square(48),
                    ),
                    icon: const Icon(Icons.person_outline),
                  ),
                ],
              ),
              const SizedBox(height: 20),
              if (tournees.horsLigne && tournees.chargee) ...[
                HorsConnexion(tournees.aEnvoyer),
                const SizedBox(height: 14),
              ],
              _CarteTournee(
                tournee: tournees.enCours,
                aEnvoyer: tournees.aEnvoyer,
                chargee: tournees.chargee,
                erreur: _erreur,
                recharger: _charger,
              ),
              if (tournees.totaux case final totaux?) ...[
                const SizedBox(height: 14),
                Row(
                  spacing: 14,
                  children: [
                    _Total(
                      nombre(totaux.colisLivres),
                      totaux.colisLivres > 1 ? 'colis livrés' : 'colis livré',
                    ),
                    _Total(nombre(totaux.distanceKm), 'km parcourus'),
                  ],
                ),
              ],
              const SizedBox(height: 14),
              const _LienHistorique(),
              if (!profil.consentementGps) ...[
                const SizedBox(height: 14),
                Panneau(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('Position non autorisée', style: textes.titleMedium),
                      Text(
                        'Sans elle, pas de calcul de tournée, de guidage ni de '
                        'signalement.',
                        style: textes.bodyMedium,
                      ),
                      TextButton(
                        style: TextButton.styleFrom(padding: EdgeInsets.zero),
                        onPressed: () => ouvrir(context, const EcranProfil()),
                        child: const Text('L’autoriser dans mon profil'),
                      ),
                    ],
                  ),
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

class _CarteTournee extends StatelessWidget {
  const _CarteTournee({
    required this.tournee,
    required this.aEnvoyer,
    required this.chargee,
    required this.erreur,
    required this.recharger,
  });

  final Tournee? tournee;

  /// Livraisons d'une tournée finie que le serveur n'a pas encore reçues.
  final int aEnvoyer;
  final bool chargee;
  final String? erreur;
  final VoidCallback recharger;

  @override
  Widget build(BuildContext context) {
    final textes = Theme.of(context).textTheme;
    final blanc = textes.titleMedium?.copyWith(color: Colors.white);
    final points = tournee?.points ?? const [];
    final commencee = points.any((p) => !p.aLivrer);

    final (
      String titre,
      Widget detail,
      String bouton,
      VoidCallback action,
    ) = switch (null) {
      _ when !chargee => (
        'Ma tournée',
        erreur == null
            ? const LinearProgressIndicator(
                color: Colors.white,
                backgroundColor: Colors.white24,
                semanticsLabel: 'Chargement de la tournée',
              )
            : Text(erreur!, style: blanc),
        'Réessayer',
        recharger,
      ),
      _ when tournee == null && aEnvoyer > 0 => (
        'Tournée terminée',
        Text(
          'Elle est gardée dans votre téléphone et partira toute seule au '
          'retour du réseau.',
          style: blanc,
        ),
        'Envoyer maintenant',
        recharger,
      ),
      _ when points.isEmpty => (
        'Nouvelle tournée',
        Text('Ajoutez vos colis, l’ordre se calcule tout seul.', style: blanc),
        'Commencer',
        () {
          ouvrir(context, const EcranMaTournee());
          ouvrir(context, const EcranAjouterColis());
        },
      ),
      _ => (
        commencee ? 'Tournée en cours' : 'Tournée à faire',
        _Avancement(
          nombre: commencee ? tournee!.livres : points.length,
          texte: commencee
              ? '${tournee!.livres > 1 ? 'livrés' : 'livré'} '
                    'sur ${points.length}'
              : 'à livrer',
          part: commencee
              ? points.where((p) => !p.aLivrer).length / points.length
              : null,
        ),
        'Continuer',
        () {
          ouvrir(context, const EcranMaTournee());
          // Déjà en route : la carte directement, la liste juste derrière.
          if (commencee && tournee?.itineraire != null) {
            ouvrir(context, const EcranNavigation());
          }
        },
      ),
    };

    return Panneau(
      couleur: Couleurs.vert,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(titre, style: textes.titleLarge?.copyWith(color: Colors.white)),
          const SizedBox(height: 4),
          detail,
          const SizedBox(height: 8),
          const Trajet(hauteur: 130),
          const SizedBox(height: 14),
          FilledButton(
            style: FilledButton.styleFrom(
              backgroundColor: Colors.white,
              foregroundColor: Couleurs.vertFonce,
              disabledBackgroundColor: Colors.white24,
              disabledForegroundColor: Colors.white,
            ),
            onPressed: !chargee && erreur == null ? null : action,
            child: Text(!chargee && erreur == null ? 'Un instant…' : bouton),
          ),
        ],
      ),
    );
  }
}

class _Avancement extends StatelessWidget {
  const _Avancement({
    required this.nombre,
    required this.texte,
    required this.part,
  });

  final int nombre;
  final String texte;

  /// Part des colis déjà marqués, entre 0 et 1.
  final double? part;

  @override
  Widget build(BuildContext context) {
    final textes = Theme.of(context).textTheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text.rich(
          TextSpan(
            text: '$nombre',
            children: [
              TextSpan(
                text: ' colis $texte',
                style: textes.titleMedium?.copyWith(color: Colors.white),
              ),
            ],
          ),
          style: textes.displaySmall?.copyWith(color: Colors.white),
        ),
        if (part != null) ...[
          const SizedBox(height: 8),
          LinearProgressIndicator(
            value: part,
            minHeight: 8,
            borderRadius: BorderRadius.circular(4),
            color: Colors.white,
            backgroundColor: Colors.white24,
          ),
        ],
      ],
    );
  }
}

class _LienHistorique extends StatelessWidget {
  const _LienHistorique();

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    child: Material(
      color: Colors.white,
      borderRadius: BorderRadius.circular(24),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: () => ouvrir(context, const EcranHistorique()),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(12, 12, 16, 12),
          child: Row(
            spacing: 14,
            children: [
              const CircleAvatar(
                radius: 23,
                backgroundColor: Couleurs.vertPale,
                child: Icon(Icons.history, color: Couleurs.vert),
              ),
              Expanded(
                child: Text(
                  'Historique',
                  style: Theme.of(context).textTheme.titleMedium,
                ),
              ),
              const Icon(Icons.chevron_right, color: Couleurs.discret),
            ],
          ),
        ),
      ),
    ),
  );
}

class _Total extends StatelessWidget {
  const _Total(this.valeur, this.nom);

  final String valeur;
  final String nom;

  @override
  Widget build(BuildContext context) {
    final textes = Theme.of(context).textTheme;
    return Expanded(
      child: Panneau(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            FittedBox(child: Text(valeur, style: textes.displaySmall)),
            Text(nom, style: textes.bodyMedium),
          ],
        ),
      ),
    );
  }
}
