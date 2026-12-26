import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../composants.dart';
import '../theme.dart';
import 'carte_ville.dart';

/// Accueil provisoire du socle : la tournée et l'historique le rempliront.
class EcranAccueil extends StatelessWidget {
  const EcranAccueil({super.key});

  @override
  Widget build(BuildContext context) {
    final textes = Theme.of(context).textTheme;
    return Scaffold(
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.fromLTRB(20, 20, 20, 24),
          children: [
            Text('Bonjour', style: textes.headlineMedium),
            const SizedBox(height: 20),
            Panneau(
              couleur: Couleurs.vert,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    'Lomé et ses environs',
                    style: textes.titleLarge?.copyWith(color: Colors.white),
                  ),
                  const SizedBox(height: 8),
                  const Trajet(),
                  const SizedBox(height: 16),
                  FilledButton(
                    style: FilledButton.styleFrom(
                      backgroundColor: Colors.white,
                      foregroundColor: Couleurs.vertFonce,
                    ),
                    onPressed: () => Navigator.push(
                      context,
                      MaterialPageRoute<void>(
                        builder: (_) => const EcranCarteVille(),
                      ),
                    ),
                    child: const Text('Ouvrir la carte'),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 14),
            const EtatServeur(),
          ],
        ),
      ),
    );
  }
}

/// Dit si le serveur répond, avec de quoi réessayer.
class EtatServeur extends StatefulWidget {
  const EtatServeur({super.key});

  @override
  State<EtatServeur> createState() => _EtatServeurState();
}

class _EtatServeurState extends State<EtatServeur> {
  late Future<void> _essai = Api.de(context).verifierSante();

  @override
  Widget build(BuildContext context) => FutureBuilder(
    future: _essai,
    builder: (context, etat) {
      final attente = etat.connectionState != ConnectionState.done;
      final erreur = attente ? null : etat.error;
      final (titre, detail) = switch (erreur) {
        _ when attente => ('Connexion au serveur', 'Un instant…'),
        null => ('Serveur joint', 'Tout est prêt.'),
        ErreurApi(:final message) => ('Serveur injoignable', message),
        _ => ('Serveur injoignable', 'Une erreur est survenue.'),
      };
      final couleur = erreur == null ? Couleurs.vert : Couleurs.alerte;
      final textes = Theme.of(context).textTheme;
      return Panneau(
        child: Row(
          children: [
            CircleAvatar(
              radius: 23,
              backgroundColor: erreur == null
                  ? Couleurs.vertPale
                  : Couleurs.alertePale,
              child: attente
                  ? const SizedBox.square(
                      dimension: 20,
                      child: CircularProgressIndicator(strokeWidth: 2.5),
                    )
                  : Icon(
                      erreur == null ? Icons.check : Icons.cloud_off,
                      color: couleur,
                    ),
            ),
            const SizedBox(width: 14),
            Expanded(
              child: Semantics(
                liveRegion: true,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(titre, style: textes.titleMedium),
                    Text(detail, style: textes.bodyMedium),
                    if (erreur != null)
                      TextButton(
                        style: TextButton.styleFrom(padding: EdgeInsets.zero),
                        onPressed: () => setState(() {
                          _essai = Api.de(context).verifierSante();
                        }),
                        child: const Text('Réessayer'),
                      ),
                  ],
                ),
              ),
            ),
          ],
        ),
      );
    },
  );
}
