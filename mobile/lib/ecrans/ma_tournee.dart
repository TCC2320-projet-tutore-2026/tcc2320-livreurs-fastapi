import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../compte.dart';
import '../composants.dart';
import '../formulaire.dart';
import '../position.dart';
import '../theme.dart';
import '../tournee.dart';
import 'ajouter_colis.dart';
import 'choix_priorite.dart';
import 'navigation.dart';
import 'profil.dart';

/// Les colis de la tournée, puis leur ordre de passage (EF2.1 à EF2.3, EF7.1).
class EcranMaTournee extends StatefulWidget {
  const EcranMaTournee({super.key, this.enRoute = false});

  /// Ouvert par-dessus la navigation, qui recalcule d'elle-même au retour.
  final bool enRoute;

  @override
  State<EcranMaTournee> createState() => _EcranMaTourneeState();
}

typedef _Probleme = ({String message, String? bouton, VoidCallback? action});

class _EcranMaTourneeState extends State<EcranMaTournee> {
  final _defilement = ScrollController();

  /// Ce que fait le calcul en ce moment, ou `null`.
  String? _calcul;
  _Probleme? _probleme;

  /// Colis dont la priorité est en train d'être envoyée.
  final _envois = <String>{};

  @override
  void dispose() {
    _defilement.dispose();
    super.dispose();
  }

  void _montrer(String message, {String? bouton, VoidCallback? action}) {
    if (!mounted) return;
    setState(
      () => _probleme = (message: message, bouton: bouton, action: action),
    );
    if (_defilement.hasClients) _defilement.jumpTo(0);
  }

  Future<void> _calculer() async {
    if (_calcul != null) return;
    final tournees = Tournees.de(context);
    if (!Compte.de(context).profil!.consentementGps) {
      return _montrer(
        'Le calcul part de votre position, et vous ne l’avez pas autorisée.',
        bouton: 'L’autoriser dans mon profil',
        action: () => ouvrir(context, const EcranProfil()),
      );
    }
    setState(() {
      _probleme = null;
      _calcul = 'Lecture de votre position…';
    });
    try {
      final depart = await lirePosition();
      if (mounted) setState(() => _calcul = 'Recherche du meilleur ordre…');
      await tournees.calculer(
        latitude: depart.latitude,
        longitude: depart.longitude,
      );
      if (mounted && _defilement.hasClients) _defilement.jumpTo(0);
    } on ErreurPosition catch (e) {
      final reglages = e.reglages;
      _montrer(
        e.message,
        bouton: reglages == null ? null : 'Ouvrir les réglages',
        action: reglages,
      );
    } on ErreurApi catch (e) {
      _montrer(
        e.code == 'hors_de_lome'
            ? 'Vous êtes en dehors de Lomé et de ses environs. Le calcul part '
                  'de l’endroit où vous êtes.'
            : e.message,
      );
    } finally {
      if (mounted) setState(() => _calcul = null);
    }
  }

  Future<void> _changerPriorite(PointLivraison point) async {
    if (!_envois.add(point.id)) return;
    setState(() {});
    try {
      await Tournees.de(context).modifier(point, urgent: !point.urgent);
    } on ErreurApi catch (e) {
      if (mounted) annoncer(context, e.message);
    } finally {
      _envois.remove(point.id);
      if (mounted) setState(() {});
    }
  }

  Future<void> _ouvrirPoint(PointLivraison point) async {
    final message = await showModalBottomSheet<String>(
      context: context,
      isScrollControlled: true,
      builder: (_) =>
          point.aLivrer ? _FeuillePoint(point) : _FeuilleMarque(point),
    );
    if (message != null && mounted) annoncer(context, message);
  }

  @override
  Widget build(BuildContext context) {
    final profil = Compte.de(context).profil;
    if (profil == null) return const Scaffold();
    final tournees = Tournees.de(context);
    final tournee = tournees.enCours;
    final horsLigne = tournees.horsLigne;
    final points = tournee?.points ?? const <PointLivraison>[];
    final aJour = tournee?.aJour(profil.engin) ?? true;
    final calculee = points.any((p) => p.rang != null || p.acces != null);
    final restants = tournee?.restants.length ?? 0;

    return Scaffold(
      // Ici, les messages courts passent au-dessus du bouton.
      bottomNavigationBar: restants == 0 && !widget.enRoute
          ? null
          : SafeArea(
              top: false,
              child: Padding(
                padding: const EdgeInsets.fromLTRB(20, 8, 20, 16),
                child: widget.enRoute
                    ? FilledButton(
                        onPressed: () => Navigator.pop(context),
                        child: const Text('Retour à la carte'),
                      )
                    : _calcul == null && calculee && aJour
                    ? Column(
                        mainAxisSize: MainAxisSize.min,
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        spacing: 4,
                        children: [
                          FilledButton(
                            onPressed: () =>
                                ouvrir(context, const EcranNavigation()),
                            child: Text(
                              points.any((p) => !p.aLivrer)
                                  ? 'Reprendre la route'
                                  : 'Démarrer',
                            ),
                          ),
                          TextButton(
                            onPressed: horsLigne ? null : _calculer,
                            child: const Text('Calculer à nouveau'),
                          ),
                        ],
                      )
                    : _BoutonCalcul(
                        enCours: _calcul,
                        texte: calculee
                            ? 'Calculer à nouveau'
                            : 'Calculer ma tournée',
                        detail: horsLigne
                            ? 'Dès le retour du réseau'
                            : '$restants colis, depuis votre position',
                        action: horsLigne ? null : _calculer,
                      ),
              ),
            ),
      body: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const EnTete('Ma tournée'),
          Expanded(
            child: AbsorbPointer(
              // Un changement pendant le calcul le ferait échouer.
              absorbing: _calcul != null,
              child: ListView(
                controller: _defilement,
                padding: const EdgeInsets.fromLTRB(20, 18, 20, 20),
                children: [
                  if (horsLigne) ...[
                    HorsConnexion(tournees.aEnvoyer),
                    const SizedBox(height: 14),
                  ],
                  if (_probleme case final probleme?) _Avis(probleme),
                  if (calculee && !aJour)
                    _Avis((
                      message: widget.enRoute
                          ? 'Votre tournée a changé. L’ordre se met à jour '
                                'tout seul au retour sur la carte.'
                          : 'Votre tournée a changé. Calculez à nouveau pour '
                                'mettre l’ordre à jour.',
                      bouton: null,
                      action: null,
                    ), alerte: false)
                  else if (tournee?.itineraire case final itineraire?)
                    _Resume(itineraire),
                  const _BoutonAjouter(),
                  const SizedBox(height: 14),
                  if (points.isEmpty)
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 24),
                      child: Text(
                        'Aucun colis pour l’instant. Ajoutez le premier lieu à '
                        'livrer.',
                        textAlign: TextAlign.center,
                        style: Theme.of(context).textTheme.bodyMedium,
                      ),
                    )
                  else
                    Material(
                      color: Colors.white,
                      borderRadius: BorderRadius.circular(24),
                      clipBehavior: Clip.antiAlias,
                      child: Column(
                        children: [
                          for (final (i, point) in points.indexed) ...[
                            if (i > 0)
                              const Divider(
                                height: 1,
                                indent: 16,
                                endIndent: 16,
                                color: Couleurs.page,
                              ),
                            _LignePoint(
                              key: ValueKey(point.id),
                              point: point,
                              engin: tournee!.engin,
                              calculee: calculee,
                              envoi: _envois.contains(point.id),
                              changerPriorite: () => _changerPriorite(point),
                              ouvrir: () => _ouvrirPoint(point),
                            ),
                          ],
                        ],
                      ),
                    ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _BoutonAjouter extends StatelessWidget {
  const _BoutonAjouter();

  @override
  Widget build(BuildContext context) => FilledButton.icon(
    style: FilledButton.styleFrom(
      backgroundColor: Colors.white,
      foregroundColor: Couleurs.encre,
      alignment: Alignment.centerLeft,
    ),
    onPressed: () => ouvrir(context, const EcranAjouterColis()),
    icon: const Icon(Icons.search),
    label: const Text('Ajouter un lieu'),
  );
}

class _BoutonCalcul extends StatelessWidget {
  const _BoutonCalcul({
    required this.enCours,
    required this.texte,
    required this.detail,
    required this.action,
  });

  final String? enCours;
  final String texte;
  final String detail;

  /// `null` sans réseau.
  final VoidCallback? action;

  @override
  Widget build(BuildContext context) {
    return FilledButton(
      style: FilledButton.styleFrom(
        disabledBackgroundColor: enCours == null ? null : Couleurs.vert,
        disabledForegroundColor: enCours == null ? null : Colors.white,
      ),
      onPressed: enCours == null ? action : null,
      child: enCours == null
          ? Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(texte, textAlign: TextAlign.center),
                Text(
                  detail,
                  textAlign: TextAlign.center,
                  style: const TextStyle(
                    fontSize: 14,
                    fontWeight: FontWeight.w500,
                  ),
                ),
              ],
            )
          : Semantics(
              liveRegion: true,
              child: Row(
                mainAxisAlignment: MainAxisAlignment.center,
                spacing: 12,
                children: [
                  const SizedBox.square(
                    dimension: 22,
                    child: CircularProgressIndicator(
                      strokeWidth: 2.5,
                      color: Colors.white,
                    ),
                  ),
                  Flexible(child: Text(enCours!)),
                ],
              ),
            ),
    );
  }
}

/// Durée et distance de la tournée calculée.
class _Resume extends StatelessWidget {
  const _Resume(this.itineraire);

  final Itineraire itineraire;

  @override
  Widget build(BuildContext context) {
    final textes = Theme.of(context).textTheme;
    Widget chiffre(String valeur, String nom) => Expanded(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          FittedBox(
            child: Text(
              valeur,
              style: textes.headlineMedium?.copyWith(
                color: Colors.white,
                fontWeight: FontWeight.w600,
              ),
            ),
          ),
          Text(nom, style: textes.bodyMedium?.copyWith(color: Colors.white)),
        ],
      ),
    );
    return Padding(
      padding: const EdgeInsets.only(bottom: 14),
      child: Panneau(
        couleur: Couleurs.vert,
        child: Row(
          spacing: 14,
          children: [
            chiffre(duree(itineraire.dureeMin), 'arrêts compris'),
            chiffre(distance(itineraire.distanceKm), 'à parcourir'),
          ],
        ),
      ),
    );
  }
}

class _Avis extends StatelessWidget {
  const _Avis(this.probleme, {this.alerte = true});

  final _Probleme probleme;
  final bool alerte;

  @override
  Widget build(BuildContext context) {
    final encre = alerte ? Couleurs.alerteFonce : Couleurs.vertFonce;
    return Semantics(
      liveRegion: true,
      child: Container(
        margin: const EdgeInsets.only(bottom: 14),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
        decoration: BoxDecoration(
          color: alerte ? Couleurs.alertePale : Couleurs.vertPale,
          borderRadius: BorderRadius.circular(20),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              probleme.message,
              style: Theme.of(context).textTheme.bodyLarge
                  ?.copyWith(color: encre, fontWeight: FontWeight.w500),
            ),
            if (probleme.bouton case final bouton?)
              TextButton(
                style: TextButton.styleFrom(
                  padding: EdgeInsets.zero,
                  foregroundColor: encre,
                ),
                onPressed: probleme.action,
                child: Text(bouton),
              ),
          ],
        ),
      ),
    );
  }
}

class _LignePoint extends StatelessWidget {
  const _LignePoint({
    super.key,
    required this.point,
    required this.engin,
    required this.calculee,
    required this.envoi,
    required this.changerPriorite,
    required this.ouvrir,
  });

  final PointLivraison point;
  final Engin engin;
  final bool calculee;
  final bool envoi;
  final VoidCallback changerPriorite;
  final VoidCallback ouvrir;

  @override
  Widget build(BuildContext context) {
    final textes = Theme.of(context).textTheme;
    final detail = switch (point) {
      PointLivraison(statut: StatutLivraison.livre) => ('Livré', false),
      PointLivraison(statut: StatutLivraison.clientAbsent) => (
        'Client absent',
        false,
      ),
      PointLivraison(acces: Acces.inaccessible) => (
        'Inaccessible en ${engin.nom.toLowerCase()} : voie interdite',
        true,
      ),
      PointLivraison(acces: Acces.routeDegradee) => (
        'Accès par une route dégradée',
        true,
      ),
      _ when calculee && point.acces == null => (
        'Pas encore dans l’ordre',
        false,
      ),
      _ => null,
    };
    return Semantics(
      button: true,
      child: InkWell(
        onTap: ouvrir,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 8, 8),
          child: Row(
            children: [
              if (calculee) ...[_Rang(point), const SizedBox(width: 12)],
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      point.libelle,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: textes.titleMedium?.copyWith(
                        height: 1.25,
                        color: point.aLivrer ? null : Couleurs.discret,
                      ),
                    ),
                    if (detail case (final texte, final alerte))
                      Text(
                        texte,
                        style: textes.bodyMedium?.copyWith(
                          color: alerte ? Couleurs.alerte : null,
                        ),
                      ),
                  ],
                ),
              ),
              if (point.aLivrer)
                _PastilleUrgent(
                  nom: point.libelle,
                  urgent: point.urgent,
                  envoi: envoi,
                  changer: changerPriorite,
                )
              else
                const SizedBox(height: 48),
            ],
          ),
        ),
      ),
    );
  }
}

class _Rang extends StatelessWidget {
  const _Rang(this.point);

  final PointLivraison point;

  @override
  Widget build(BuildContext context) {
    final fait = !point.aLivrer;
    return CircleAvatar(
      radius: 18,
      backgroundColor: point.rang == null || fait
          ? Couleurs.page
          : Couleurs.vertPale,
      child: MediaQuery.withNoTextScaling(
        child: fait
            ? const Icon(Icons.check, size: 20, color: Couleurs.discret)
            : Text(
                point.rang == null ? '–' : '${point.rang}',
                style: TextStyle(
                  fontFamily: 'Urbanist',
                  fontSize: 17,
                  fontWeight: FontWeight.w700,
                  color: point.rang == null
                      ? Couleurs.discret
                      : Couleurs.vertFonce,
                ),
              ),
      ),
    );
  }
}

/// Un geste suffit pour changer la priorité (EF2.2).
class _PastilleUrgent extends StatelessWidget {
  const _PastilleUrgent({
    required this.nom,
    required this.urgent,
    required this.envoi,
    required this.changer,
  });

  final String nom;
  final bool urgent;
  final bool envoi;
  final VoidCallback changer;

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    toggled: urgent,
    label: 'Urgent, $nom',
    onTap: envoi ? null : changer,
    excludeSemantics: true,
    child: GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTap: envoi ? null : changer,
      child: ConstrainedBox(
        constraints: const BoxConstraints(minHeight: 48, minWidth: 48),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 8),
          child: Center(
            widthFactor: 1,
            child: AnimatedOpacity(
              opacity: envoi ? 0.5 : 1,
              duration: const Duration(milliseconds: 120),
              child: AnimatedContainer(
                duration: MediaQuery.disableAnimationsOf(context)
                    ? Duration.zero
                    : const Duration(milliseconds: 160),
                padding: const EdgeInsets.symmetric(
                  horizontal: 13,
                  vertical: 6,
                ),
                decoration: BoxDecoration(
                  color: urgent ? Couleurs.vert : Couleurs.page,
                  borderRadius: BorderRadius.circular(16),
                ),
                child: Text(
                  'Urgent',
                  style: Theme.of(context).textTheme.titleMedium?.copyWith(
                    fontSize: 15,
                    color: urgent ? Colors.white : Couleurs.discret,
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    ),
  );
}

/// Reprendre un colis marqué par erreur, ou dont le client a rappelé.
class _FeuilleMarque extends StatefulWidget {
  const _FeuilleMarque(this.point);

  final PointLivraison point;

  @override
  State<_FeuilleMarque> createState() => _FeuilleMarqueState();
}

class _FeuilleMarqueState extends State<_FeuilleMarque> with Envoi {
  Future<void> _reprendre() async {
    final tournees = Tournees.de(context);
    final fait = await envoyer(
      () => tournees.marquer(widget.point, StatutLivraison.aLivrer),
    );
    if (!fait || !mounted) return;
    Navigator.pop(context, '${widget.point.libelle} est de nouveau à livrer.');
  }

  @override
  Widget build(BuildContext context) => SafeArea(
    child: SingleChildScrollView(
      padding: const EdgeInsets.fromLTRB(20, 0, 20, 16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            widget.point.libelle,
            style: Theme.of(context).textTheme.titleLarge
                ?.copyWith(fontSize: 20),
          ),
          Text(
            widget.point.statut == StatutLivraison.livre
                ? 'Livré'
                : 'Client absent',
            style: Theme.of(context).textTheme.bodyLarge,
          ),
          const SizedBox(height: 20),
          MessageErreur(erreur),
          BoutonEnvoi(
            texte: 'Remettre à livrer',
            enCours: enCours,
            action: _reprendre,
          ),
        ],
      ),
    ),
  );
}

/// Modifier ou retirer un colis (EF2.3).
class _FeuillePoint extends StatefulWidget {
  const _FeuillePoint(this.point);

  final PointLivraison point;

  @override
  State<_FeuillePoint> createState() => _FeuillePointState();
}

class _FeuillePointState extends State<_FeuillePoint> with Envoi {
  late final _nom = TextEditingController(text: widget.point.libelle);
  late bool _urgent = widget.point.urgent;

  @override
  void dispose() {
    _nom.dispose();
    super.dispose();
  }

  Future<void> _enregistrer() async {
    if (!verifier({'libelleRepere': obligatoire(_nom.text)})) return;
    final tournees = Tournees.de(context);
    final fait = await envoyer(
      () => tournees.modifier(
        widget.point,
        libelle: _nom.text.trim(),
        urgent: _urgent,
      ),
    );
    if (fait && mounted) Navigator.pop(context);
  }

  Future<void> _retirer() async {
    final tournees = Tournees.de(context);
    var finie = false;
    final fait = await envoyer(
      () async => finie = await tournees.retirer(widget.point),
    );
    if (!fait || !mounted) return;
    Navigator.pop(
      context,
      finie
          ? 'Tournée terminée : tous les autres colis étaient marqués.'
          : '${widget.point.libelle} est retiré.',
    );
  }

  @override
  Widget build(BuildContext context) => Padding(
    padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(context).bottom),
    child: SafeArea(
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(20, 0, 20, 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          mainAxisSize: MainAxisSize.min,
          children: [
            Champ(
              nom: 'Nom du colis',
              controleur: _nom,
              change: () => corriger('libelleRepere'),
              erreur: erreurs['libelleRepere'],
              longueurMax: 200,
              fond: Couleurs.page,
              valider: _enregistrer,
            ),
            const SizedBox(height: 14),
            ChoixPriorite(
              urgent: _urgent,
              changer: (urgent) => setState(() => _urgent = urgent),
            ),
            const SizedBox(height: 20),
            MessageErreur(erreur),
            BoutonEnvoi(
              texte: 'Enregistrer',
              enCours: enCours,
              action: _enregistrer,
            ),
            const SizedBox(height: 4),
            TextButton(
              style: TextButton.styleFrom(foregroundColor: Couleurs.alerte),
              onPressed: enCours ? null : _retirer,
              child: const Text('Retirer ce colis'),
            ),
          ],
        ),
      ),
    ),
  );
}
