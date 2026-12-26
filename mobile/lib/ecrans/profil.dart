import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../compte.dart';
import '../composants.dart';
import '../formulaire.dart';
import '../theme.dart';
import 'choix_compte.dart';
import 'donnees.dart';

/// Profil : nom, engin, accord à la géolocalisation, sortie (EF1.2 à EF1.4).
class EcranProfil extends StatefulWidget {
  const EcranProfil({super.key});

  @override
  State<EcranProfil> createState() => _EcranProfilState();
}

class _EcranProfilState extends State<EcranProfil> {
  bool _enCours = false;

  /// Chaque réglage est envoyé dès qu'il change, et revient seul en cas d'échec.
  Future<void> _regler(Future<void> Function() action) async {
    if (_enCours) return;
    setState(() => _enCours = true);
    try {
      await action();
    } on ErreurApi catch (e) {
      // Session finie ou compte suspendu : l'écran qui arrive le dit déjà.
      final compte = mounted ? Compte.de(context) : null;
      if (compte?.profil != null && compte?.suspension == null && mounted) {
        annoncer(context, e.message);
      }
    } finally {
      if (mounted) setState(() => _enCours = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final compte = Compte.de(context);
    final profil = compte.profil;
    // Le temps que l'écran de connexion prenne la place.
    if (profil == null) return const Scaffold();
    final textes = Theme.of(context).textTheme;
    return Scaffold(
      body: Column(
        children: [
          const EnTete('Profil'),
          SizedBox(
            height: 3,
            child: _enCours ? const LinearProgressIndicator() : null,
          ),
          Expanded(
            child: ListView(
              padding: const EdgeInsets.fromLTRB(20, 14, 20, 24),
              children: [
                Panneau(
                  child: Row(
                    children: [
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(profil.nom, style: textes.titleMedium),
                            Text(profil.email, style: textes.bodyMedium),
                          ],
                        ),
                      ),
                      TextButton(
                        onPressed: () => showDialog<void>(
                          context: context,
                          builder: (_) => _Nom(actuel: profil.nom),
                        ),
                        child: const Text('Modifier'),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 20),
                Text('Votre engin', style: textes.titleMedium),
                const SizedBox(height: 6),
                ChoixEngin(
                  choisi: profil.engin,
                  changer: (engin) {
                    if (engin != profil.engin) {
                      _regler(() => compte.modifier(engin: engin));
                    }
                  },
                ),
                const SizedBox(height: 8),
                Text(
                  'Il décide des rues proposées. Un changement vaut à partir du '
                  'prochain calcul.',
                  style: textes.bodyMedium,
                ),
                const SizedBox(height: 20),
                AccordPosition(
                  accord: profil.consentementGps,
                  actif: !_enCours,
                  changer: (accord) => _regler(() => compte.consentir(accord)),
                ),
                const SizedBox(height: 20),
                FilledButton(
                  style: FilledButton.styleFrom(
                    backgroundColor: Colors.white,
                    foregroundColor: Couleurs.encre,
                  ),
                  onPressed: _enCours
                      ? null
                      : () => _regler(compte.deconnecter),
                  child: const Text('Se déconnecter'),
                ),
                const SizedBox(height: 8),
                TextButton(
                  onPressed: () => expliquerDonnees(context),
                  child: const Text('Ce que nous faisons de vos données'),
                ),
                TextButton(
                  style: TextButton.styleFrom(foregroundColor: Couleurs.alerte),
                  onPressed: _enCours
                      ? null
                      : () => showDialog<void>(
                          context: context,
                          builder: (_) => const _Fermeture(),
                        ),
                  child: const Text('Fermer mon compte'),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _Nom extends StatefulWidget {
  const _Nom({required this.actuel});

  final String actuel;

  @override
  State<_Nom> createState() => _NomState();
}

class _NomState extends State<_Nom> with Envoi {
  late final _nom = TextEditingController(text: widget.actuel);

  @override
  void dispose() {
    _nom.dispose();
    super.dispose();
  }

  Future<void> _enregistrer() async {
    if (!verifier({'nom': obligatoire(_nom.text)})) return;
    final compte = Compte.de(context);
    final fait = await envoyer(() => compte.modifier(nom: _nom.text.trim()));
    if (fait && mounted) Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    scrollable: true,
    title: const Text('Modifier mon nom'),
    content: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Champ(
          nom: 'Nom',
          controleur: _nom,
          change: () => corriger('nom'),
          erreur: erreurs['nom'] ?? erreur,
          fond: Couleurs.page,
          valider: _enregistrer,
        ),
        const SizedBox(height: 20),
        BoutonEnvoi(
          texte: 'Enregistrer',
          enCours: enCours,
          action: _enregistrer,
        ),
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Annuler'),
        ),
      ],
    ),
  );
}

class _Fermeture extends StatefulWidget {
  const _Fermeture();

  @override
  State<_Fermeture> createState() => _FermetureState();
}

class _FermetureState extends State<_Fermeture> with Envoi {
  final _motDePasse = TextEditingController();

  @override
  void dispose() {
    _motDePasse.dispose();
    super.dispose();
  }

  Future<void> _fermer() async {
    if (!verifier({'motDePasse': obligatoire(_motDePasse.text)})) return;
    final compte = Compte.de(context);
    await envoyer(() => compte.fermer(_motDePasse.text));
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    scrollable: true,
    title: const Text('Fermer mon compte ?'),
    content: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const Text(
          'Votre nom, votre adresse email et les lieux de vos tournées seront '
          'effacés, et votre tournée en cours arrêtée. Vos signalements et les '
          'chiffres de vos tournées restent, sans votre nom. Impossible de '
          'revenir en arrière.',
        ),
        const SizedBox(height: 16),
        Champ(
          nom: 'Mot de passe',
          controleur: _motDePasse,
          change: () => corriger('motDePasse'),
          erreur: erreurs['motDePasse'] ?? erreur,
          secret: true,
          fond: Couleurs.page,
          valider: _fermer,
        ),
        const SizedBox(height: 20),
        BoutonEnvoi(
          texte: 'Fermer mon compte',
          enCours: enCours,
          couleur: Couleurs.alerte,
          action: _fermer,
        ),
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Garder mon compte'),
        ),
      ],
    ),
  );
}
