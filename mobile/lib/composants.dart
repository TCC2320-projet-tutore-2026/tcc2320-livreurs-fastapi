import 'package:material_ui/material_ui.dart';

import 'theme.dart';

/// Carte blanche très arrondie, sans ombre.
class Panneau extends StatelessWidget {
  const Panneau({super.key, required this.child, this.couleur = Colors.white});

  final Widget child;
  final Color couleur;

  @override
  Widget build(BuildContext context) => Material(
    color: couleur,
    borderRadius: BorderRadius.circular(24),
    clipBehavior: Clip.antiAlias,
    child: Padding(padding: const EdgeInsets.all(18), child: child),
  );
}

/// Deux ou trois chiffres importants, sur fond vert.
class PanneauChiffres extends StatelessWidget {
  const PanneauChiffres(this.chiffres, {super.key, this.grand = false});

  /// La valeur, puis ce qu'elle compte.
  final List<(String, String)> chiffres;
  final bool grand;

  @override
  Widget build(BuildContext context) {
    final textes = Theme.of(context).textTheme;
    final style = grand ? textes.displaySmall : textes.headlineMedium;
    return Panneau(
      couleur: Couleurs.vert,
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 14,
        children: [
          for (final (valeur, nom) in chiffres)
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  FittedBox(
                    child: Text(
                      valeur,
                      style: style?.copyWith(
                        color: Colors.white,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ),
                  Text(
                    nom,
                    style: textes.bodyMedium?.copyWith(color: Colors.white),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

class BoutonRond extends StatelessWidget {
  const BoutonRond({
    super.key,
    required this.icone,
    required this.nom,
    required this.action,
  });

  final IconData icone;

  /// Lu par les lecteurs d'écran.
  final String nom;
  final VoidCallback action;

  @override
  Widget build(BuildContext context) => IconButton(
    onPressed: action,
    tooltip: nom,
    icon: Icon(icone),
    style: IconButton.styleFrom(
      backgroundColor: Colors.white,
      foregroundColor: Couleurs.encre,
      minimumSize: const Size.square(48),
    ),
  );
}

/// Titre d'un écran, avec le retour quand il y en a un.
class EnTete extends StatelessWidget {
  const EnTete(this.titre, {super.key});

  final String titre;

  @override
  Widget build(BuildContext context) => SafeArea(
    bottom: false,
    child: Padding(
      padding: const EdgeInsets.fromLTRB(20, 14, 20, 0),
      child: Row(
        children: [
          BoutonRond(
            icone: Icons.arrow_back_ios_new,
            nom: 'Retour',
            action: () => Navigator.maybePop(context),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Semantics(
              header: true,
              child: Text(titre, style: Theme.of(context).textTheme.titleLarge),
            ),
          ),
        ],
      ),
    ),
  );
}

Future<void> ouvrir(BuildContext context, Widget ecran) {
  // Le message d'un écran cacherait les boutons du suivant.
  ScaffoldMessenger.of(context).removeCurrentSnackBar();
  return Navigator.push(
    context,
    MaterialPageRoute<void>(builder: (_) => ecran),
  );
}

/// « 1 204 » : les milliers se lisent mieux séparés.
String nombre(num valeur) => valeur.round().toString().replaceAllMapped(
  RegExp(r'\B(?=(\d{3})+$)'),
  (_) => '\u202f',
);

/// « 45 min », « 1 h 05 ».
String duree(int minutes) => minutes < 60
    ? '$minutes min'
    : '${minutes ~/ 60} h ${'${minutes % 60}'.padLeft(2, '0')}';

/// « 6,8 km ».
String distance(double km) =>
    '${km.toStringAsFixed(1).replaceFirst('.', ',')} km';

/// « 650 m », « 6,8 km » : à moins d'un kilomètre, on compte en mètres.
String distanceProche(double metres) =>
    metres < 995 ? '${(metres / 10).round() * 10} m' : distance(metres / 1000);

const _jours = [
  'Lundi',
  'Mardi',
  'Mercredi',
  'Jeudi',
  'Vendredi',
  'Samedi',
  'Dimanche',
];
const _mois = [
  'janvier',
  'février',
  'mars',
  'avril',
  'mai',
  'juin',
  'juillet',
  'août',
  'septembre',
  'octobre',
  'novembre',
  'décembre',
];

/// « Samedi 26 décembre », avec l'année si ce n'est pas celle en cours.
String jour(DateTime date, {DateTime? maintenant}) {
  final annee = (maintenant ?? DateTime.now()).year;
  return '${_jours[date.weekday - 1]} ${date.day == 1 ? '1er' : date.day} '
      '${_mois[date.month - 1]}${date.year == annee ? '' : ' ${date.year}'}';
}

/// « 11 h 42 ».
String heure(DateTime moment) =>
    '${moment.hour} h ${'${moment.minute}'.padLeft(2, '0')}';

/// Message court en bas de l'écran.
void annoncer(BuildContext context, String message) =>
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(message)));

/// Le motif de l'application : un trajet qui se dessine, puis ses arrêts.
class Trajet extends StatefulWidget {
  const Trajet({super.key, this.hauteur = 150});

  final double hauteur;

  @override
  State<Trajet> createState() => _TrajetState();
}

class _TrajetState extends State<Trajet> with SingleTickerProviderStateMixin {
  late final _dessin = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 1400),
  );
  late final _avancee = CurvedAnimation(
    parent: _dessin,
    curve: Curves.easeInOutCubic,
  );

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (MediaQuery.disableAnimationsOf(context)) {
      _dessin.value = 1;
    } else if (_dessin.isDismissed) {
      _dessin.forward();
    }
  }

  @override
  void dispose() {
    _avancee.dispose();
    _dessin.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ExcludeSemantics(
    child: RepaintBoundary(
      child: CustomPaint(
        size: Size(double.infinity, widget.hauteur),
        painter: _PeintreTrajet(_avancee),
      ),
    ),
  );
}

class _PeintreTrajet extends CustomPainter {
  _PeintreTrajet(this.avancee) : super(repaint: avancee);

  final Animation<double> avancee;

  // Dessiné sur 410 × 150, puis mis à l'échelle de la largeur.
  static const _arrets = [
    Offset(112, 52),
    Offset(206, 104),
    Offset(292, 24),
    Offset(372, 24),
  ];
  static final _chemin = Path()
    ..moveTo(38, 122)
    ..lineTo(112, 122)
    ..lineTo(112, 52)
    ..lineTo(206, 52)
    ..lineTo(206, 104)
    ..lineTo(292, 104)
    ..lineTo(292, 24)
    ..lineTo(372, 24);
  static final _mesure = _chemin.computeMetrics().first;
  static final _chiffres = [
    for (var i = 1; i <= _arrets.length; i++)
      TextPainter(
        text: TextSpan(
          text: '$i',
          style: const TextStyle(
            fontFamily: 'Urbanist',
            fontSize: 14,
            fontWeight: FontWeight.w700,
            color: Couleurs.vertFonce,
          ),
        ),
        textDirection: TextDirection.ltr,
      )..layout(),
  ];

  /// Distance de chaque arrêt depuis le départ, le long du chemin.
  static const _distances = [144.0, 290.0, 456.0, 536.0];

  @override
  void paint(Canvas canvas, Size taille) {
    canvas.clipRect(Offset.zero & taille);
    canvas.translate(0, (taille.height - 150 * taille.width / 410) / 2);
    canvas.scale(taille.width / 410);
    final rues = Paint()
      ..color = Colors.white.withValues(alpha: 0.13)
      ..strokeWidth = 5;
    for (final y in const [24.0, 52.0, 104.0, 122.0]) {
      canvas.drawLine(Offset(0, y), Offset(410, y), rues);
    }
    for (final x in const [38.0, 112.0, 206.0, 292.0, 372.0]) {
      canvas.drawLine(Offset(x, -80), Offset(x, 230), rues);
    }
    canvas.drawLine(const Offset(-10, 0), const Offset(170, 230), rues);

    final parcouru = _mesure.length * avancee.value;
    canvas.drawPath(
      _mesure.extractPath(0, parcouru),
      Paint()
        ..color = Colors.white
        ..style = PaintingStyle.stroke
        ..strokeWidth = 4
        ..strokeJoin = StrokeJoin.round,
    );
    final blanc = Paint()..color = Colors.white;
    canvas.drawCircle(const Offset(38, 122), 6, blanc);
    for (final (i, centre) in _arrets.indexed) {
      if (parcouru < _distances[i] - 1) break;
      canvas.drawCircle(centre, 17, Paint()..color = Couleurs.vert);
      canvas.drawCircle(centre, 13, blanc);
      final chiffre = _chiffres[i];
      chiffre.paint(
        canvas,
        centre - Offset(chiffre.width / 2, chiffre.height / 2),
      );
    }
  }

  @override
  bool shouldRepaint(_PeintreTrajet ancien) => ancien.avancee != avancee;
}

/// Ce que montre un [Bandeau], avec au plus un geste à faire.
typedef Message = ({
  String texte,
  bool alerte,
  String? bouton,
  VoidCallback? action,
});

/// Une attente, par-dessus la carte.
class Attente extends StatelessWidget {
  const Attente(this.texte, {super.key});

  final String texte;

  @override
  Widget build(BuildContext context) => Semantics(
    liveRegion: true,
    child: Material(
      color: Colors.white,
      borderRadius: BorderRadius.circular(20),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        child: Row(
          spacing: 12,
          children: [
            const SizedBox.square(
              dimension: 20,
              child: CircularProgressIndicator(strokeWidth: 2.5),
            ),
            Expanded(
              child: Text(texte, style: Theme.of(context).textTheme.bodyLarge),
            ),
          ],
        ),
      ),
    ),
  );
}

/// Une réussite ou un problème, par-dessus la carte.
class Bandeau extends StatelessWidget {
  const Bandeau(this.message, {super.key});

  final Message message;

  @override
  Widget build(BuildContext context) {
    final encre = message.alerte ? Couleurs.alerteFonce : Couleurs.vertFonce;
    return Semantics(
      liveRegion: true,
      child: Material(
        color: message.alerte ? Couleurs.alertePale : Couleurs.vertPale,
        borderRadius: BorderRadius.circular(20),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
          child: OverflowBar(
            alignment: MainAxisAlignment.spaceBetween,
            overflowAlignment: OverflowBarAlignment.start,
            children: [
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 10),
                child: Text(
                  message.texte,
                  style: Theme.of(context).textTheme.bodyLarge
                      ?.copyWith(color: encre, fontWeight: FontWeight.w500),
                ),
              ),
              if (message.bouton case final bouton?)
                TextButton(
                  style: TextButton.styleFrom(
                    padding: EdgeInsets.zero,
                    foregroundColor: encre,
                  ),
                  onPressed: message.action,
                  child: Text(bouton),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Dit au livreur que l'application marche sans réseau, et ce qui attend (RG9).
class HorsConnexion extends StatelessWidget {
  const HorsConnexion(this.aEnvoyer, {super.key});

  /// Livraisons marquées que le serveur n'a pas encore reçues.
  final int aEnvoyer;

  @override
  Widget build(BuildContext context) => Semantics(
    liveRegion: true,
    child: Material(
      color: Colors.white,
      borderRadius: BorderRadius.circular(20),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        child: Row(
          spacing: 12,
          children: [
            const Icon(Icons.cloud_off, size: 22, color: Couleurs.discret),
            Expanded(
              child: Text(
                switch (aEnvoyer) {
                  0 => 'Hors connexion',
                  1 => 'Hors connexion, 1 livraison à envoyer',
                  _ => 'Hors connexion, $aEnvoyer livraisons à envoyer',
                },
                style: Theme.of(context).textTheme.bodyLarge
                    ?.copyWith(fontWeight: FontWeight.w500),
              ),
            ),
          ],
        ),
      ),
    ),
  );
}
