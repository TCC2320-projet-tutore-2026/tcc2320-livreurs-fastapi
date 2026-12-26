import 'package:material_ui/material_ui.dart';

import '../compte.dart';
import '../composants.dart';
import '../theme.dart';
import 'carte_ville.dart';
import 'profil.dart';

/// Accueil. La tournée du moment et l'historique le rempliront.
class EcranAccueil extends StatelessWidget {
  const EcranAccueil({super.key});

  @override
  Widget build(BuildContext context) {
    final profil = Compte.de(context).profil;
    if (profil == null) return const Scaffold();
    final textes = Theme.of(context).textTheme;
    void ouvrir(Widget ecran) =>
        Navigator.push(context, MaterialPageRoute<void>(builder: (_) => ecran));
    return Scaffold(
      body: SafeArea(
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
                  onPressed: () => ouvrir(const EcranProfil()),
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
                    onPressed: () => ouvrir(const EcranCarteVille()),
                    child: const Text('Ouvrir la carte'),
                  ),
                ],
              ),
            ),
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
                      onPressed: () => ouvrir(const EcranProfil()),
                      child: const Text('L’autoriser dans mon profil'),
                    ),
                  ],
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
