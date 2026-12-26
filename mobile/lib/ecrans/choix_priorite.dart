import 'package:material_ui/material_ui.dart';

import '../theme.dart';

/// Non urgent ou urgent (EF2.2), au moment d'ajouter ou de modifier un colis.
class ChoixPriorite extends StatelessWidget {
  const ChoixPriorite({super.key, required this.urgent, required this.changer});

  final bool urgent;
  final ValueChanged<bool> changer;

  @override
  Widget build(BuildContext context) => Material(
    color: Couleurs.page,
    borderRadius: BorderRadius.circular(28),
    clipBehavior: Clip.antiAlias,
    child: Padding(
      padding: const EdgeInsets.all(4),
      child: Row(
        children: [
          for (final (valeur, texte) in const [
            (false, 'Non urgent'),
            (true, 'Urgent'),
          ])
            Expanded(
              child: Semantics(
                inMutuallyExclusiveGroup: true,
                checked: valeur == urgent,
                child: Material(
                  color: valeur == urgent ? Couleurs.vert : Couleurs.page,
                  borderRadius: BorderRadius.circular(24),
                  clipBehavior: Clip.antiAlias,
                  child: InkWell(
                    onTap: () => changer(valeur),
                    child: ConstrainedBox(
                      constraints: const BoxConstraints(minHeight: 48),
                      child: Center(
                        child: Text(
                          texte,
                          style: Theme.of(context).textTheme.titleMedium
                              ?.copyWith(
                                color: valeur == urgent
                                    ? Colors.white
                                    : Couleurs.discret,
                              ),
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    ),
  );
}
