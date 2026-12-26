import 'package:material_ui/material_ui.dart';

/// Ce que le livreur accepte en donnant sa position (EF1.4).
void expliquerPosition(BuildContext context) =>
    _expliquer(context, 'Votre position', const {
      'Quand elle est envoyée':
          'Au calcul d’une tournée et à l’envoi d’un signalement, jamais le '
          'reste du temps. Pendant la tournée, votre téléphone la lit pour '
          'vous guider, sans nous l’envoyer.',
      'Ce qui est gardé':
          'Le trajet calculé, avec votre tournée, et l’endroit de chaque '
          'signalement. Les autres livreurs ne voient ni votre nom ni votre '
          'position.',
      'Si vous refusez':
          'Votre compte fonctionne, mais sans calcul de tournée, sans guidage '
          'et sans signalement.',
      'Si vous changez d’avis': 'Éteignez l’interrupteur dans votre profil.',
    });

/// Les informations dues au livreur avant qu'il donne ses données (articles 18
/// et 35 de la loi n° 2019-014). À tenir d'accord avec `docs/donnees_personnelles.md`.
void expliquerDonnees(BuildContext context) => _expliquer(
  context,
  'Vos données',
  const {
    'Qui en est responsable':
        // La loi demande une vraie adresse avant la publication.
        'Le groupe TCC2320, qui a créé cette application. Notre adresse de '
        'contact sera indiquée ici avant l’ouverture au public.',
    'À quoi elles servent':
        'À calculer vos tournées, à vous guider et à connaître l’état des '
        'routes. Elles ne sont ni vendues ni utilisées pour de la publicité.',
    'Ce que nous gardons':
        'Votre nom, votre adresse email, votre engin, vos tournées et vos '
        'signalements. Votre mot de passe est gardé sous une forme illisible, '
        'même pour nous. Tout est nécessaire, sauf la position, que vous '
        'pouvez refuser.',
    'Qui les voit':
        'L’équipe de l’application. Les autres livreurs ne voient rien de '
        'vous. OpenStreetMap, qui fournit la carte, reçoit la zone affichée '
        'et l’adresse Internet de votre téléphone, sans votre nom. Google '
        'transporte les emails que nous vous envoyons.',
    'Vos clients':
        'Pour nommer un colis, un lieu suffit. N’écrivez ni le nom ni le '
        'numéro de téléphone d’un client.',
    'Combien de temps':
        'Les lieux et les trajets de vos tournées s’effacent après 12 mois ; '
        'leurs dates, colis et kilomètres restent. Si vous fermez votre '
        'compte, votre nom, votre adresse email, votre mot de passe, vos '
        'lieux et vos trajets sont effacés aussitôt. Vos signalements et les '
        'chiffres de vos tournées restent, sans votre nom.',
    'Vos droits':
        'Vous corrigez votre nom et votre engin dans votre profil. Vous '
        'pouvez aussi nous demander une copie de vos données, leur '
        'correction ou leur effacement. Sans réponse après un mois, '
        'adressez-vous à l’IPDCP, qui veille au respect de la loi '
        'n° 2019-014.',
  },
);

void _expliquer(
  BuildContext context,
  String titre,
  Map<String, String> points,
) => showModalBottomSheet<void>(
  context: context,
  isScrollControlled: true,
  useSafeArea: true,
  builder: (context) {
    final textes = Theme.of(context).textTheme;
    return SafeArea(
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(24, 0, 24, 24),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(titre, style: textes.titleLarge),
            const SizedBox(height: 16),
            for (final MapEntry(:key, :value) in points.entries) ...[
              Text(key, style: textes.titleMedium),
              Text(value, style: textes.bodyMedium),
              const SizedBox(height: 16),
            ],
            FilledButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('J’ai compris'),
            ),
          ],
        ),
      ),
    );
  },
);
