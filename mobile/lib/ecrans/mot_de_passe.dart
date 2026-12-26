import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../compte.dart';
import '../composants.dart';
import '../formulaire.dart';

/// Mot de passe oublié : un code reçu par email, puis un nouveau mot de passe.
class EcranMotDePasse extends StatefulWidget {
  const EcranMotDePasse({super.key, this.email = ''});

  final String email;

  @override
  State<EcranMotDePasse> createState() => _EcranMotDePasseState();
}

class _EcranMotDePasseState extends State<EcranMotDePasse> with Envoi {
  /// Le serveur ignore, sans le dire, un second code demandé dans la minute.
  static const _attente = 60;

  late final _email = TextEditingController(text: widget.email);
  final _code = TextEditingController();
  final _motDePasse = TextEditingController();
  Timer? _minuterie;
  int _secondes = 0;
  bool _demande = false;
  bool _change = false;

  @override
  void dispose() {
    _minuterie?.cancel();
    _email.dispose();
    _code.dispose();
    _motDePasse.dispose();
    super.dispose();
  }

  Future<void> _demander() async {
    if (!verifier({'email': obligatoire(_email.text)})) return;
    final compte = Compte.de(context);
    if (!await envoyer(() => compte.demanderCode(_email.text.trim())) ||
        !mounted) {
      return;
    }
    _minuterie?.cancel();
    _minuterie = Timer.periodic(const Duration(seconds: 1), (minuterie) {
      setState(() => _secondes--);
      if (_secondes == 0) minuterie.cancel();
    });
    setState(() {
      _demande = true;
      _secondes = _attente;
    });
  }

  Future<void> _changer() async {
    if (!verifier({
      'code': _code.text.length == 6 ? null : 'Le code a 6 chiffres.',
      'motDePasse': nouveauMotDePasse(_motDePasse.text),
    })) {
      return;
    }
    FocusScope.of(context).unfocus();
    final compte = Compte.de(context);
    final email = _email.text.trim();
    await envoyer(() async {
      // Le code ne sert qu'une fois : après une coupure, seule la connexion reste
      // à refaire.
      if (!_change) {
        await compte.changerMotDePasse(
          email: email,
          code: _code.text,
          motDePasse: _motDePasse.text,
        );
        _change = true;
      }
      await compte.connecter(email, _motDePasse.text);
      TextInput.finishAutofillContext();
    });
  }

  @override
  Widget build(BuildContext context) {
    final textes = Theme.of(context).textTheme;
    if (!_demande) {
      return PageFormulaire(
        haut: const EnTete('Mot de passe oublié'),
        champs: [
          Text(
            'Nous vous envoyons un code par email pour en choisir un nouveau.',
            style: textes.bodyLarge,
          ),
          Champ(
            key: const ValueKey('email'),
            nom: 'Adresse email',
            controleur: _email,
            change: () => corriger('email'),
            erreur: erreurs['email'],
            clavier: TextInputType.emailAddress,
            remplissage: AutofillHints.email,
            valider: _demander,
          ),
        ],
        bas: [
          MessageErreur(erreur),
          BoutonEnvoi(
            texte: 'Recevoir un code',
            enCours: enCours,
            action: _demander,
          ),
        ],
      );
    }
    return PageFormulaire(
      haut: const EnTete('Vérifiez vos emails'),
      champs: [
        Text(
          'Si un compte existe pour ${_email.text.trim()}, un code vient de '
          'partir. Il est valable 15 minutes. Regardez aussi dans les '
          'courriers indésirables.',
          style: textes.bodyLarge,
        ),
        Champ(
          key: const ValueKey('code'),
          nom: 'Code reçu',
          controleur: _code,
          change: () => corriger('code'),
          erreur: erreurs['code'],
          clavier: TextInputType.number,
          remplissage: AutofillHints.oneTimeCode,
          formats: [
            FilteringTextInputFormatter.digitsOnly,
            LengthLimitingTextInputFormatter(6),
          ],
        ),
        Champ(
          key: const ValueKey('motDePasse'),
          nom: 'Nouveau mot de passe',
          controleur: _motDePasse,
          change: () => corriger('motDePasse'),
          erreur: erreurs['motDePasse'],
          aide: '8 caractères au moins',
          secret: true,
          remplissage: AutofillHints.newPassword,
          valider: _changer,
        ),
        Wrap(
          spacing: 16,
          children: [
            TextButton(
              style: TextButton.styleFrom(padding: EdgeInsets.zero),
              onPressed: _secondes > 0 || enCours ? null : _demander,
              child: Text(
                _secondes > 0
                    ? 'Renvoyer un code dans $_secondes s'
                    : 'Renvoyer un code',
              ),
            ),
            TextButton(
              style: TextButton.styleFrom(padding: EdgeInsets.zero),
              onPressed: enCours
                  ? null
                  : () => setState(() {
                      _demande = false;
                      _change = false;
                      erreur = null;
                      _code.clear();
                    }),
              child: const Text('Changer d’adresse'),
            ),
          ],
        ),
      ],
      bas: [
        MessageErreur(erreur),
        BoutonEnvoi(
          texte: 'Changer mon mot de passe',
          enCours: enCours,
          action: _changer,
        ),
      ],
    );
  }
}
