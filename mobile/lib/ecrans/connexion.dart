import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../compte.dart';
import '../composants.dart';
import '../formulaire.dart';
import '../theme.dart';
import 'inscription.dart';
import 'mot_de_passe.dart';

class EcranConnexion extends StatefulWidget {
  const EcranConnexion({super.key});

  @override
  State<EcranConnexion> createState() => _EcranConnexionState();
}

class _EcranConnexionState extends State<EcranConnexion> with Envoi {
  final _email = TextEditingController();
  final _motDePasse = TextEditingController();

  @override
  void dispose() {
    _email.dispose();
    _motDePasse.dispose();
    super.dispose();
  }

  Future<void> _connecter() async {
    if (!verifier({
      'email': obligatoire(_email.text),
      'motDePasse': obligatoire(_motDePasse.text),
    })) {
      return;
    }
    FocusScope.of(context).unfocus();
    final compte = Compte.de(context);
    await envoyer(() async {
      await compte.connecter(_email.text.trim(), _motDePasse.text);
      TextInput.finishAutofillContext();
    });
  }

  void _ouvrir(Widget ecran) =>
      Navigator.push(context, MaterialPageRoute<void>(builder: (_) => ecran));

  @override
  Widget build(BuildContext context) => PageFormulaire(
    haut: const _Bandeau(),
    champs: [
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
        secret: true,
        remplissage: AutofillHints.password,
        valider: _connecter,
      ),
      Align(
        alignment: Alignment.centerLeft,
        child: TextButton(
          style: TextButton.styleFrom(padding: EdgeInsets.zero),
          onPressed: () => _ouvrir(EcranMotDePasse(email: _email.text.trim())),
          child: const Text('Mot de passe oublié'),
        ),
      ),
    ],
    bas: [
      MessageErreur(erreur ?? Compte.de(context).avis),
      BoutonEnvoi(texte: 'Se connecter', enCours: enCours, action: _connecter),
      const SizedBox(height: 12),
      FilledButton(
        style: FilledButton.styleFrom(
          backgroundColor: Colors.white,
          foregroundColor: Couleurs.encre,
        ),
        onPressed: enCours ? null : () => _ouvrir(const EcranInscription()),
        child: const Text('Créer un compte'),
      ),
    ],
  );
}

class _Bandeau extends StatelessWidget {
  const _Bandeau();

  @override
  Widget build(BuildContext context) => AnnotatedRegion(
    value: SystemUiOverlayStyle.light.copyWith(
      statusBarColor: Colors.transparent,
    ),
    child: DecoratedBox(
      decoration: const BoxDecoration(
        color: Couleurs.vert,
        borderRadius: BorderRadius.vertical(bottom: Radius.circular(34)),
      ),
      child: SafeArea(
        bottom: false,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const SizedBox(height: 12),
            const Trajet(),
            Padding(
              padding: const EdgeInsets.fromLTRB(24, 12, 24, 26),
              child: Text(
                'Des tournées plus courtes à Lomé',
                style: Theme.of(context).textTheme.headlineMedium?.copyWith(
                  color: Colors.white,
                  fontWeight: FontWeight.w600,
                  height: 1.15,
                ),
              ),
            ),
          ],
        ),
      ),
    ),
  );
}
