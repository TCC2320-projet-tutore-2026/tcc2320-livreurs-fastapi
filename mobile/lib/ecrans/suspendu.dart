import 'package:material_ui/material_ui.dart';

import '../compte.dart';
import '../composants.dart';
import '../formulaire.dart';
import '../theme.dart';

/// Compte suspendu par un administrateur : plus rien d'autre n'est possible (EF1.5).
class EcranSuspendu extends StatefulWidget {
  const EcranSuspendu({super.key});

  @override
  State<EcranSuspendu> createState() => _EcranSuspenduState();
}

class _EcranSuspenduState extends State<EcranSuspendu> with Envoi {
  Future<void> _verifier() async {
    final compte = Compte.de(context);
    await envoyer(compte.actualiser);
    // Toujours suspendu : le motif est déjà à l'écran.
    if (mounted && erreur == compte.suspension) setState(() => erreur = null);
  }

  @override
  Widget build(BuildContext context) {
    final textes = Theme.of(context).textTheme;
    final compte = Compte.de(context);
    return PageFormulaire(
      haut: const SafeArea(bottom: false, child: SizedBox(height: 40)),
      champs: [
        const Align(
          alignment: Alignment.centerLeft,
          child: CircleAvatar(
            radius: 32,
            backgroundColor: Couleurs.alertePale,
            child: Icon(Icons.block, size: 32, color: Couleurs.alerte),
          ),
        ),
        Text('Compte suspendu', style: textes.headlineMedium),
        Panneau(child: Text(compte.suspension ?? '', style: textes.bodyLarge)),
        Text(
          'Vous ne pouvez plus calculer de tournée ni envoyer de signalement '
          'tant que la suspension dure.',
          style: textes.bodyMedium,
        ),
      ],
      bas: [
        MessageErreur(erreur),
        BoutonEnvoi(
          texte: 'Vérifier à nouveau',
          enCours: enCours,
          action: _verifier,
        ),
        const SizedBox(height: 8),
        TextButton(
          onPressed: enCours ? null : compte.deconnecter,
          child: const Text('Se déconnecter'),
        ),
      ],
    );
  }
}
