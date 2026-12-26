import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:geolocator_platform_interface/geolocator_platform_interface.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile/composants.dart';

import 'outils.dart';

Map<String, Object?> passee(
  int numero,
  DateTime fin, {
  double? km = 14.2,
  List<(String, String)> colis = const [
    ('Dékon', 'LIVRE'),
    ('Assigamé', 'CLIENT_ABSENT'),
    ('CHU Tokoin', 'LIVRE'),
  ],
}) => {
  'id': 'h$numero',
  'dateCreation': fin.subtract(const Duration(hours: 14)).toIso8601String(),
  'dateFin': fin.toIso8601String(),
  'engin': 'MOTO',
  'distanceParcourueKm': km,
  'nombreColis': colis.length,
  'nombreLivres': colis.where((c) => c.$2 == 'LIVRE').length,
  'itineraire': null,
  'points': [
    // Le serveur ne promet pas l'ordre de passage.
    for (final (i, (nom, statut)) in colis.indexed.toList().reversed)
      {
        'id': 'p$i',
        'libelleRepere': nom,
        'latitude': 6.13,
        'longitude': 1.22,
        'priorite': i == 0 ? 'URGENT' : 'NON_URGENT',
        'rangPassage': i + 1,
        'acces': 'NORMAL',
        'statut': statut,
      },
  ],
};

void main() {
  late FauxServeur serveur;
  final annee = DateTime.now().year;

  setUpAll(chargerPolices);
  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    serveur = FauxServeur();
    GeolocatorPlatform.instance = FauxGps(LocationPermission.whileInUse);
  });

  Future<void> ouvrirHistorique(WidgetTester tester) async {
    regler(tester);
    await demarrerConnecte(tester, serveur);
    await toucher(tester, 'Historique');
  }

  test('les dates se lisent en français', () {
    final maintenant = DateTime(2026, 12, 26);
    expect(
      jour(DateTime(2026, 12, 26), maintenant: maintenant),
      'Samedi 26 décembre',
    );
    expect(
      jour(DateTime(2025, 8), maintenant: maintenant),
      'Vendredi 1er août 2025',
    );
  });

  testWidgets('la liste, puis le détail d’une tournée', (tester) async {
    final fin = DateTime(annee, 3, 5, 11, 42);
    serveur.passees.addAll([
      passee(1, fin),
      passee(2, DateTime(annee, 3, 4, 9, 5), km: null, colis: [('A', 'LIVRE')]),
    ]);
    await ouvrirHistorique(tester);
    expect(find.text('1\u202f204'), findsOneWidget);
    expect(find.text('2\u202f318'), findsOneWidget);
    expect(find.text(jour(fin)), findsOneWidget);
    expect(find.text('2 livrés sur 3, 14,2 km'), findsOneWidget);
    expect(find.text('11 h 42'), findsOneWidget);
    expect(find.text('1 livré sur 1'), findsOneWidget);
    expect(find.text('Voir les tournées plus anciennes'), findsNothing);

    await toucher(tester, jour(fin));
    expect(find.text('En moto, terminée à 11 h 42'), findsOneWidget);
    expect(find.text('14,2'), findsOneWidget);
    expect(find.text('Livré, urgent'), findsOneWidget);
    expect(find.text('Client absent'), findsOneWidget);
    final hauteurs = [
      for (final nom in ['Dékon', 'Assigamé', 'CHU Tokoin'])
        tester.getTopLeft(find.text(nom)).dy,
    ];
    expect(hauteurs, [...hauteurs]..sort());

    await tester.tap(find.byTooltip('Retour'));
    await tester.pumpAndSettle();
    await toucher(tester, '1 livré sur 1');
    expect(find.textContaining('Kilomètres non reçus.'), findsOneWidget);
    expect(find.text('km parcourus'), findsNothing);
  });

  testWidgets('les plus anciennes arrivent à la demande, sans doublon', (
    tester,
  ) async {
    DateTime fin(int i) =>
        DateTime(annee, 1, 28).subtract(Duration(days: i, minutes: i));
    serveur.passees.addAll([for (var i = 0; i < 23; i++) passee(i, fin(i))]);
    await ouvrirHistorique(tester);
    // Une tournée finie sur un autre téléphone décale la page suivante.
    serveur.passees.insert(0, passee(99, DateTime(annee, 1, 29)));
    await toucher(tester, 'Voir les tournées plus anciennes');
    await tester.scrollUntilVisible(
      find.text(jour(fin(22))),
      300,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('Voir les tournées plus anciennes'), findsNothing);
    expect(
      find.text('2 livrés sur 3, 14,2 km', skipOffstage: false),
      findsNWidgets(23),
    );
  });

  testWidgets('après 12 mois, les chiffres restent sans les lieux', (
    tester,
  ) async {
    final fin = DateTime(annee - 2, 3, 5, 11, 42);
    serveur.passees.add(passee(1, fin)..['points'] = <Object?>[]);
    await ouvrirHistorique(tester);
    await toucher(tester, jour(fin));
    expect(find.text('14,2'), findsOneWidget);
    expect(find.textContaining('que 12 mois'), findsOneWidget);
    expect(find.text('Dékon'), findsNothing);
  });

  testWidgets('sans aucune tournée, on le dit', (tester) async {
    await ouvrirHistorique(tester);
    expect(
      find.text('Vos tournées terminées apparaîtront ici.'),
      findsOneWidget,
    );
  });

  testWidgets('sans réseau, un message, puis la liste arrive seule', (
    tester,
  ) async {
    serveur.passees.add(passee(1, DateTime(annee, 3, 5, 11, 42)));
    regler(tester);
    await demarrerConnecte(tester, serveur);
    serveur.enPanne = true;
    await toucher(tester, 'Historique');
    expect(find.textContaining('Impossible de joindre'), findsOneWidget);
    expect(find.text('Lecture de l’historique…'), findsNothing);
    serveur.enPanne = false;
    await attendreEssai(tester);
    expect(find.textContaining('Impossible de joindre'), findsNothing);
    expect(find.text('2 livrés sur 3, 14,2 km'), findsOneWidget);
  });

  for (final textes in [1.0, 1.6]) {
    testWidgets('sur 320 × 568, textes × $textes, l’historique tient', (
      tester,
    ) async {
      serveur.passees.add(
        passee(
          1,
          DateTime(annee - 1, 9, 23, 11, 42),
          km: 121.4,
          colis: [('Pharmacie du Grand Marché, entrée nord', 'LIVRE')],
        ),
      );
      regler(tester, taille: const Size(320, 568), textes: textes);
      await demarrerConnecte(tester, serveur);
      for (final texte in ['Historique', '1 livré sur 1, 121,4 km']) {
        await toucher(tester, texte);
        expect(tester.takeException(), isNull);
        await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
        await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
      }
    });
  }
}
