import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'theme.dart';

/// Envoi d'un formulaire : attente, message d'erreur, erreurs par champ.
mixin Envoi<T extends StatefulWidget> on State<T> {
  bool enCours = false;
  String? erreur;
  Map<String, String> erreurs = const {};

  /// Rend vrai si [action] a réussi. Un second appui pendant l'envoi est ignoré.
  Future<bool> envoyer(Future<void> Function() action) async {
    if (enCours) return false;
    setState(() {
      enCours = true;
      erreur = null;
      erreurs = const {};
    });
    try {
      await action();
      return true;
    } on ErreurApi catch (e) {
      if (mounted) {
        setState(() {
          erreurs = e.champs;
          erreur = e.champs.isEmpty ? e.message : null;
        });
      }
      return false;
    } finally {
      if (mounted) setState(() => enCours = false);
    }
  }

  /// Le livreur corrige ce champ : son erreur ne le concerne plus.
  void corriger(String cle) {
    if (erreur == null && !erreurs.containsKey(cle)) return;
    setState(() {
      erreur = null;
      erreurs = {...erreurs}..remove(cle);
    });
  }

  /// Montre des erreurs trouvées sans déranger le serveur. Vrai s'il n'y en a pas.
  bool verifier(Map<String, String?> controles) {
    setState(() {
      erreur = null;
      erreurs = {
        for (final MapEntry(:key, :value) in controles.entries) key: ?value,
      };
    });
    return erreurs.isEmpty;
  }
}

String? obligatoire(String valeur) =>
    valeur.trim().isEmpty ? 'Ce champ est obligatoire.' : null;

String? nouveauMotDePasse(String valeur) =>
    valeur.length < 8 ? 'Choisissez au moins 8 caractères.' : null;

/// Champ blanc, avec son nom au-dessus et son erreur en dessous.
class Champ extends StatefulWidget {
  const Champ({
    super.key,
    required this.nom,
    required this.controleur,
    required this.change,
    this.erreur,
    this.aide,
    this.secret = false,
    this.clavier,
    this.remplissage,
    this.formats = const [],
    this.longueurMax,
    this.valider,
    this.fond = Colors.white,
  });

  final String nom;
  final TextEditingController controleur;
  final VoidCallback change;
  final String? erreur;
  final String? aide;
  final bool secret;
  final TextInputType? clavier;

  /// Ce que le téléphone peut proposer de remplir (AutofillHints).
  final String? remplissage;
  final List<TextInputFormatter> formats;
  final int? longueurMax;

  /// Appelé par la touche du clavier. Absent, elle passe au champ suivant.
  final VoidCallback? valider;
  final Color fond;

  @override
  State<Champ> createState() => _ChampState();
}

class _ChampState extends State<Champ> {
  late bool _cache = widget.secret;

  @override
  Widget build(BuildContext context) {
    final textes = Theme.of(context).textTheme;
    OutlineInputBorder bord(Color couleur) => OutlineInputBorder(
      borderRadius: BorderRadius.circular(16),
      borderSide: BorderSide(color: couleur, width: 2),
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        ExcludeSemantics(child: Text(widget.nom, style: textes.titleMedium)),
        const SizedBox(height: 6),
        Semantics(
          label: widget.nom,
          child: TextField(
            controller: widget.controleur,
            onChanged: (_) => widget.change(),
            obscureText: _cache,
            autocorrect: false,
            enableSuggestions: !widget.secret,
            keyboardType: widget.clavier,
            autofillHints: widget.remplissage == null
                ? null
                : [widget.remplissage!],
            inputFormatters: [
              ...widget.formats,
              if (widget.longueurMax case final max?)
                LengthLimitingTextInputFormatter(max),
            ],
            textInputAction: widget.valider == null
                ? TextInputAction.next
                : TextInputAction.done,
            onSubmitted: widget.valider == null
                ? null
                : (_) => widget.valider!(),
            style: textes.bodyLarge?.copyWith(fontWeight: FontWeight.w500),
            decoration: InputDecoration(
              filled: true,
              fillColor: widget.fond,
              contentPadding: const EdgeInsets.all(16),
              enabledBorder: bord(Colors.transparent),
              focusedBorder: bord(Couleurs.vert),
              errorBorder: bord(Couleurs.alerte),
              focusedErrorBorder: bord(Couleurs.alerte),
              errorText: widget.erreur,
              errorMaxLines: 3,
              helperText: widget.aide,
              helperMaxLines: 3,
              suffixIcon: widget.secret
                  ? IconButton(
                      tooltip: _cache
                          ? 'Montrer le mot de passe'
                          : 'Cacher le mot de passe',
                      icon: Icon(
                        _cache
                            ? Icons.visibility_outlined
                            : Icons.visibility_off_outlined,
                        color: Couleurs.discret,
                      ),
                      onPressed: () => setState(() => _cache = !_cache),
                    )
                  : null,
            ),
          ),
        ),
      ],
    );
  }
}

/// Erreur d'un envoi, lue à voix haute par les lecteurs d'écran.
///
/// La page défile jusqu'en bas quand elle arrive : sur un petit écran, elle
/// resterait cachée sous le bord.
class MessageErreur extends StatefulWidget {
  const MessageErreur(this.message, {super.key});

  final String? message;

  @override
  State<MessageErreur> createState() => _MessageErreurState();
}

class _MessageErreurState extends State<MessageErreur> {
  @override
  void initState() {
    super.initState();
    if (widget.message != null) _montrer();
  }

  @override
  void didUpdateWidget(MessageErreur ancien) {
    super.didUpdateWidget(ancien);
    if (widget.message != null && widget.message != ancien.message) _montrer();
  }

  void _montrer() => WidgetsBinding.instance.addPostFrameCallback((_) {
    final page = mounted ? Scrollable.maybeOf(context)?.position : null;
    if (page == null || page.pixels >= page.maxScrollExtent) return;
    if (MediaQuery.disableAnimationsOf(context)) {
      page.jumpTo(page.maxScrollExtent);
    } else {
      page.animateTo(
        page.maxScrollExtent,
        duration: const Duration(milliseconds: 220),
        curve: Curves.easeOut,
      );
    }
  });

  @override
  Widget build(BuildContext context) {
    final message = widget.message;
    if (message == null) return const SizedBox.shrink();
    return Semantics(
      liveRegion: true,
      child: Container(
        margin: const EdgeInsets.only(bottom: 14),
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: Couleurs.alertePale,
          borderRadius: BorderRadius.circular(16),
        ),
        child: Text(
          message,
          style: Theme.of(context).textTheme.bodyLarge?.copyWith(
            color: Couleurs.alerteFonce,
            fontWeight: FontWeight.w500,
          ),
        ),
      ),
    );
  }
}

/// Bouton principal d'un formulaire, avec un rond d'attente pendant l'envoi.
class BoutonEnvoi extends StatelessWidget {
  const BoutonEnvoi({
    super.key,
    required this.texte,
    required this.enCours,
    required this.action,
    this.couleur = Couleurs.vert,
  });

  final String texte;
  final bool enCours;
  final VoidCallback action;
  final Color couleur;

  @override
  Widget build(BuildContext context) => FilledButton(
    style: FilledButton.styleFrom(
      backgroundColor: couleur,
      disabledBackgroundColor: couleur,
      disabledForegroundColor: Colors.white,
    ),
    onPressed: enCours ? null : action,
    child: enCours
        ? Semantics(
            label: 'Envoi en cours',
            child: const SizedBox.square(
              dimension: 22,
              child: CircularProgressIndicator(
                strokeWidth: 2.5,
                color: Colors.white,
              ),
            ),
          )
        : Text(texte, textAlign: TextAlign.center),
  );
}

/// Page qui défile avec le clavier ouvert, son bouton gardé en bas sinon.
class PageFormulaire extends StatelessWidget {
  const PageFormulaire({
    super.key,
    this.haut,
    required this.champs,
    required this.bas,
  });

  final Widget? haut;
  final List<Widget> champs;
  final List<Widget> bas;

  @override
  Widget build(BuildContext context) => Scaffold(
    body: LayoutBuilder(
      builder: (context, place) => SingleChildScrollView(
        keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
        child: ConstrainedBox(
          constraints: BoxConstraints(minHeight: place.maxHeight),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  ?haut,
                  Padding(
                    padding: const EdgeInsets.fromLTRB(20, 20, 20, 0),
                    child: AutofillGroup(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        spacing: 16,
                        children: champs,
                      ),
                    ),
                  ),
                ],
              ),
              SafeArea(
                top: false,
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(20, 24, 20, 20),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: bas,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    ),
  );
}
