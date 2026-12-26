import 'package:material_ui/material_ui.dart';

import '../carte.dart';
import '../composants.dart';

/// La carte seule. Elle servira à placer un colis, naviguer et signaler.
class EcranCarteVille extends StatelessWidget {
  const EcranCarteVille({super.key});

  @override
  Widget build(BuildContext context) => Scaffold(
    body: Stack(
      children: [
        CarteLome(basLibre: MediaQuery.paddingOf(context).bottom),
        SafeArea(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: BoutonRond(
              icone: Icons.arrow_back_ios_new,
              nom: 'Retour',
              action: () => Navigator.pop(context),
            ),
          ),
        ),
      ],
    ),
  );
}
