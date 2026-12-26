import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../compte.dart';
import '../composants.dart';
import '../formulaire.dart';
import '../theme.dart';
import 'choix_compte.dart';
import 'donnees.dart';

class EcranInscription extends StatefulWidget {
  const EcranInscription({super.key});

  @override
  State<EcranInscription> createState() => _EcranInscriptionState();
}

class _EcranInscriptionState extends State<EcranInscription> with Envoi {
  final _nom = TextEditingController();
  final _email = TextEditingController();
  final _motDePasse = TextEditingController();
  Engin? _engin;
  bool _accord = false;

  @override
  void dispose() {
    _nom.dispose();
    _email.dispose();
    _motDePasse.dispose();
    super.dispose();
  }

  Future<void> _creer() async {
    final engin = _engin;
    if (!verifier({
          'nom': obligatoire(_nom.text),
          'email': obligatoire(_email.text),
          'motDePasse': nouveauMotDePasse(_motDePasse.text),
          'engin': engin == null ? 'Choisissez votre engin.' : null,
        }) ||
        engin == null) {
      return;
    }
    FocusScope.of(context).unfocus();
    final compte = Compte.de(context);
    await envoyer(() async {
      await compte.inscrire(
        nom: _nom.text.trim(),
        email: _email.text.trim(),
        motDePasse: _motDePasse.text,
        engin: engin,
        consentement: _accord,
      );
      TextInput.finishAutofillContext();
    });
  }

  @override
  Widget build(BuildContext context) {
    final textes = Theme.of(context).textTheme;
    return PageFormulaire(
      haut: const EnTete('Créer un compte'),
      champs: [
        Champ(
          nom: 'Nom',
          controleur: _nom,
          change: () => corriger('nom'),
          erreur: erreurs['nom'],
          clavier: TextInputType.name,
          remplissage: AutofillHints.name,
          longueurMax: 100,
        ),
        Champ(
          nom: 'Adresse email',
          controleur: _email,
          change: () => corriger('email'),
          erreur: erreurs['email'],
          clavier: TextInputType.emailAddress,
          remplissage: AutofillHints.email,
        ),
        Champ(
          nom: 'Mot de passe',
          controleur: _motDePasse,
          change: () => corriger('motDePasse'),
          erreur: erreurs['motDePasse'],
          aide: '8 caractères au moins',
          secret: true,
          remplissage: AutofillHints.newPassword,
        ),
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Votre engin', style: textes.titleMedium),
            const SizedBox(height: 6),
            ChoixEngin(
              choisi: _engin,
              changer: (engin) {
                corriger('engin');
                setState(() => _engin = engin);
              },
            ),
            if (erreurs['engin'] case final message?)
              Padding(
                padding: const EdgeInsets.only(top: 8, left: 16),
                child: Text(
                  message,
                  style: textes.bodyMedium?.copyWith(color: Couleurs.alerte),
                ),
              ),
          ],
        ),
        AccordPosition(
          accord: _accord,
          changer: (accord) => setState(() => _accord = accord),
        ),
      ],
      bas: [
        MessageErreur(
          erreur ?? (erreurs.isEmpty ? null : 'Vérifiez les champs signalés.'),
        ),
        BoutonEnvoi(
          texte: 'Créer mon compte',
          enCours: enCours,
          action: _creer,
        ),
        TextButton(
          onPressed: () => expliquerDonnees(context),
          child: const Text('Ce que nous faisons de vos données'),
        ),
      ],
    );
  }
}
