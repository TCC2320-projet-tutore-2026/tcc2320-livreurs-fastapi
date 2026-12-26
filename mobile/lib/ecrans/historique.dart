import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../composants.dart';
import '../historique.dart';
import '../theme.dart';
import '../tournee.dart';

/// Les tournées passées et les totaux du livreur (EF8.2).
class EcranHistorique extends StatefulWidget {
  const EcranHistorique({super.key});

  @override
  State<EcranHistorique> createState() => _EcranHistoriqueState();
}

class _EcranHistoriqueState extends State<EcranHistorique>
    with _Lecture<EcranHistorique> {
  /// `null` tant que la première page n'est pas arrivée.
  List<TourneePassee>? _passees;
  int _page = 0;

  @override
  Future<void> lire(Tournees tournees) async {
    final recues = await tournees.lirePassees();
    _passees = recues;
    _page = 1;
  }

  Future<void> _lireLaSuite() => charger((tournees) async {
    final recues = await tournees.lirePassees(page: _page + 1);
    _page++;
    // Une tournée finie entre-temps décale les pages.
    final connues = {for (final t in _passees!) t.id};
    _passees = [..._passees!, ...recues.where((t) => !connues.contains(t.id))];
  });

  @override
  Widget build(BuildContext context) {
    final totaux = Tournees.de(context).totaux;
    final passees = _passees;
    return _Page(
      titre: 'Historique',
      lecture: this,
      vide: passees == null,
      enfants: [
        if (passees != null && passees.isEmpty)
          Panneau(
            child: Text(
              'Vos tournées terminées apparaîtront ici.',
              style: Theme.of(context).textTheme.bodyLarge,
            ),
          )
        else if (passees != null) ...[
          if (totaux != null)
            PanneauChiffres(grand: true, [
              (
                nombre(totaux.colisLivres),
                totaux.colisLivres > 1 ? 'colis livrés' : 'colis livré',
              ),
              (nombre(totaux.distanceKm), 'km parcourus'),
            ]),
          _Lignes([for (final passee in passees) _LigneTournee(passee)]),
          if (totaux != null && passees.length < totaux.tournees)
            FilledButton(
              style: FilledButton.styleFrom(
                backgroundColor: Colors.white,
                foregroundColor: Couleurs.encre,
              ),
              onPressed: enCours ? null : _lireLaSuite,
              child: Text(
                enCours ? 'Un instant…' : 'Voir les tournées plus anciennes',
                textAlign: TextAlign.center,
              ),
            ),
        ],
      ],
    );
  }
}

class _LigneTournee extends StatelessWidget {
  const _LigneTournee(this.passee);

  final TourneePassee passee;

  @override
  Widget build(BuildContext context) {
    final textes = Theme.of(context).textTheme;
    final km = passee.distanceKm;
    return Semantics(
      button: true,
      child: InkWell(
        onTap: () => ouvrir(context, _EcranPassee(passee)),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 13, 10, 13),
          child: Row(
            spacing: 8,
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(jour(passee.fin), style: textes.titleMedium),
                    Text(
                      '${passee.livres} livré${passee.livres > 1 ? 's' : ''} '
                      'sur ${passee.colis}'
                      '${km == null ? '' : ', ${distance(km)}'}',
                      style: textes.bodyMedium,
                    ),
                  ],
                ),
              ),
              Text(heure(passee.fin), style: textes.bodyMedium),
              const Icon(Icons.chevron_right, color: Couleurs.discret),
            ],
          ),
        ),
      ),
    );
  }
}

/// Le détail d'une tournée terminée : ses colis, dans l'ordre de passage.
class _EcranPassee extends StatefulWidget {
  const _EcranPassee(this.passee);

  final TourneePassee passee;

  @override
  State<_EcranPassee> createState() => _EcranPasseeState();
}

class _EcranPasseeState extends State<_EcranPassee>
    with _Lecture<_EcranPassee> {
  Tournee? _tournee;

  @override
  Future<void> lire(Tournees tournees) async =>
      _tournee = await tournees.lirePassee(widget.passee.id);

  @override
  Widget build(BuildContext context) {
    final passee = widget.passee;
    final tournee = _tournee;
    final km = passee.distanceKm;
    return _Page(
      titre: jour(passee.fin),
      lecture: this,
      vide: tournee == null,
      enfants: [
        // Déjà connus par la liste : ils s'affichent sans attendre.
        PanneauChiffres(grand: true, [
          (
            nombre(passee.livres),
            passee.livres > 1 ? 'colis livrés' : 'colis livré',
          ),
          if (km != null)
            (km.toStringAsFixed(1).replaceFirst('.', ','), 'km parcourus'),
        ]),
        Text(
          'En ${passee.engin.nom.toLowerCase()}, terminée à '
          '${heure(passee.fin)}'
          '${km == null ? '. Kilomètres non reçus.' : ''}',
          style: Theme.of(context).textTheme.bodyMedium,
        ),
        if (tournee != null && tournee.points.isEmpty)
          Text(
            'Les lieux et le trajet de cette tournée sont effacés : nous ne '
            'les gardons que 12 mois.',
            style: Theme.of(context).textTheme.bodyMedium,
          )
        else if (tournee != null)
          _Lignes([for (final point in tournee.points) _LigneColis(point)]),
      ],
    );
  }
}

class _LigneColis extends StatelessWidget {
  const _LigneColis(this.point);

  final PointLivraison point;

  @override
  Widget build(BuildContext context) {
    final textes = Theme.of(context).textTheme;
    final livre = point.statut == StatutLivraison.livre;
    return MergeSemantics(
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        child: Row(
          spacing: 12,
          children: [
            CircleAvatar(
              radius: 18,
              backgroundColor: livre ? Couleurs.vertPale : Couleurs.page,
              child: Icon(
                livre ? Icons.check : Icons.person_off_outlined,
                size: 20,
                color: livre ? Couleurs.vertFonce : Couleurs.discret,
              ),
            ),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    point.libelle,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: textes.titleMedium?.copyWith(height: 1.25),
                  ),
                  Text(
                    '${livre ? 'Livré' : 'Client absent'}'
                    '${point.urgent ? ', urgent' : ''}',
                    style: textes.bodyMedium,
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Lit une page de l'historique, et recommence seul au retour du réseau.
mixin _Lecture<T extends StatefulWidget> on State<T> {
  bool enCours = false;
  String? erreur;
  bool _sansReseau = false;

  Future<void> lire(Tournees tournees);

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => charger());
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_sansReseau && !Tournees.de(context).horsLigne) {
      _sansReseau = false;
      WidgetsBinding.instance.addPostFrameCallback((_) => charger());
    }
  }

  Future<void> charger([Future<void> Function(Tournees)? lecture]) async {
    if (!mounted || enCours) return;
    setState(() {
      enCours = true;
      erreur = null;
    });
    try {
      await (lecture ?? lire)(Tournees.de(context));
    } on ErreurApi catch (e) {
      erreur = e.message;
      _sansReseau = e.horsConnexion;
    }
    enCours = false;
    if (mounted) setState(() {});
  }
}

class _Page extends StatelessWidget {
  const _Page({
    required this.titre,
    required this.lecture,
    required this.vide,
    required this.enfants,
  });

  final String titre;
  final _Lecture lecture;

  /// Rien n'est encore arrivé du serveur.
  final bool vide;
  final List<Widget> enfants;

  @override
  Widget build(BuildContext context) {
    final erreur = lecture.erreur;
    return Scaffold(
      body: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          EnTete(titre),
          Expanded(
            child: RefreshIndicator(
              onRefresh: lecture.charger,
              child: ListView(
                physics: const AlwaysScrollableScrollPhysics(),
                padding: const EdgeInsets.fromLTRB(20, 18, 20, 24),
                children: [
                  for (final enfant in [
                    ...enfants,
                    if (vide && erreur == null)
                      const Attente('Lecture de l’historique…'),
                    if (erreur != null)
                      Bandeau((
                        texte: erreur,
                        alerte: true,
                        bouton: 'Réessayer',
                        action: lecture.charger,
                      )),
                  ])
                    Padding(
                      padding: const EdgeInsets.only(bottom: 14),
                      child: enfant,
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

class _Lignes extends StatelessWidget {
  const _Lignes(this.lignes);

  final List<Widget> lignes;

  @override
  Widget build(BuildContext context) => Material(
    color: Colors.white,
    borderRadius: BorderRadius.circular(24),
    clipBehavior: Clip.antiAlias,
    child: Column(
      children: [
        for (final (i, ligne) in lignes.indexed) ...[
          if (i > 0)
            const Divider(
              height: 1,
              indent: 16,
              endIndent: 16,
              color: Couleurs.page,
            ),
          ligne,
        ],
      ],
    ),
  );
}
