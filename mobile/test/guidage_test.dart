import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:latlong2/latlong.dart';
import 'package:mobile/guidage.dart';
import 'package:mobile/tournee.dart';

/// Un repère en mètres, au centre de Lomé.
LatLng lieu(double est, double nord) =>
    LatLng(6.13 + nord / 111195, 1.22 + est / 110560);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  var heure = DateTime(2026);
  Releve releve(
    double est,
    double nord, {
    int secondes = 10,
    double precision = 8,
  }) {
    heure = heure.add(Duration(seconds: secondes));
    return Releve(lieu(est, nord), precisionM: precision, heure: heure);
  }

  /// 1 km vers l'est, puis 500 m vers le nord.
  final etape = Etape(
    pointId: 'a',
    ligne: [lieu(0, 0), lieu(1000, 0), lieu(1000, 500)],
    distanceKm: 1.5,
    dureeMin: 6,
  );

  group('avancée sur le chemin', () {
    test('la distance suit les rues, pas le vol d’oiseau', () {
      final avancee = Avancee.sur(etape.ligne, lieu(400, 30));
      expect(avancee.ecartM, closeTo(30, 1));
      expect(avancee.resteM, closeTo(1100, 3));
      expect(avancee.part, closeTo(1130 / 1500, 0.01));
      expect(avancee.devant, hasLength(3));
      expect(metresEntre(avancee.devant.first, lieu(400, 0)), lessThan(1));
    });

    test('loin au-delà de l’arrivée, il reste du chemin à faire', () {
      final avancee = Avancee.sur(etape.ligne, lieu(1000, 1100));
      expect(avancee.resteM, closeTo(0, 1));
      expect(avancee.aFaireM, closeTo(600, 2));
    });

    test('aux deux bouts, et sur un chemin sans longueur', () {
      expect(Avancee.sur(etape.ligne, lieu(-80, 0)).ecartM, closeTo(80, 1));
      expect(Avancee.sur(etape.ligne, lieu(-80, 0)).part, closeTo(1.05, 0.01));
      expect(Avancee.sur(etape.ligne, lieu(1000, 520)).resteM, closeTo(0, 1));
      for (final ligne in [
        [lieu(0, 0)],
        [lieu(0, 0), lieu(0, 0)],
      ]) {
        final avancee = Avancee.sur(ligne, lieu(0, 60));
        expect(avancee.ecartM, closeTo(60, 1));
        expect((avancee.resteM, avancee.part), (0, 0));
      }
    });
  });

  group('écart au chemin', () {
    late Ecart ecart;
    setUp(() => ecart = Ecart());
    void constater(Releve releve, {LatLng? arrivee, LatLng? depart}) =>
        ecart.constater(
          releve: releve,
          etape: etape,
          arrivee: arrivee ?? lieu(1000, 500),
          depart: depart,
          ecartMaxM: 50,
        );

    test('il faut trois constats de suite', () {
      constater(releve(400, 60));
      constater(releve(410, 70));
      expect(ecart.quitte, isFalse);
      // De retour sur le chemin : on recommence à compter.
      constater(releve(420, 10));
      constater(releve(430, 60));
      constater(releve(440, 70));
      expect(ecart.quitte, isFalse);
      constater(releve(450, 80));
      expect(ecart.quitte, isTrue);
      ecart.oublier();
      expect(ecart.quitte, isFalse);
    });

    test('une position floue ne compte pas', () {
      for (var i = 0; i < 5; i++) {
        constater(releve(400, 90, precision: 80));
      }
      expect(ecart.quitte, isFalse);
      constater(releve(400, 90));
      constater(releve(400, 90));
      constater(releve(400, 0, precision: 80));
      constater(releve(400, 90));
      expect(ecart.quitte, isTrue);
    });

    test('finir à pied jusqu’à la porte n’est pas un écart', () {
      // La porte est à 120 m de la rue où le chemin s'arrête.
      for (final nord in [560, 590, 620, 620]) {
        constater(releve(1000, nord.toDouble()), arrivee: lieu(1000, 620));
      }
      expect(ecart.quitte, isFalse);
      // Pareil pour repartir de chez le client d'avant.
      for (var i = 0; i < 4; i++) {
        constater(releve(0, -100), depart: lieu(0, -100));
      }
      expect(ecart.quitte, isFalse);
      for (var i = 0; i < 3; i++) {
        constater(releve(0, -100));
      }
      expect(ecart.quitte, isTrue);
    });
  });

  group('kilomètres', () {
    late Compteur compteur;
    setUp(() async {
      FlutterSecureStorage.setMockInitialValues({});
      compteur = Compteur();
      await compteur.lire();
      compteur.ouvrir('t1');
    });

    test('à l’arrêt, le tremblement du GPS ne compte pas', () {
      compteur.ajouter(releve(0, 0));
      for (var i = 0; i < 200; i++) {
        compteur.ajouter(releve(i.isEven ? 6 : -3, i % 3 * 2));
      }
      expect(compteur.km, 0);
    });

    test('un trajet s’additionne', () {
      for (var est = 0; est <= 3000; est += 25) {
        compteur.ajouter(releve(est.toDouble(), est % 50 == 0 ? 3 : -3));
      }
      expect(compteur.km, closeTo(3, 0.1));
    });

    test('un saut du GPS est ignoré, une première position fausse aussi', () {
      compteur
        ..ajouter(releve(0, 0))
        ..ajouter(releve(5000, 0, secondes: 2))
        ..ajouter(releve(100, 0));
      expect(compteur.km, closeTo(0.1, 0.01));

      final autre = Compteur()..ouvrir('t2');
      autre.ajouter(releve(9000, 0));
      for (var i = 0; i < 6; i++) {
        autre.ajouter(releve(i * 50, 0, secondes: 3));
      }
      expect(autre.km, lessThan(0.3));
    });

    test('une position floue ne compte pas', () {
      compteur
        ..ajouter(releve(0, 0))
        ..ajouter(releve(400, 0, precision: 300));
      expect(compteur.km, 0);
    });

    test('application fermée puis rouverte, le compte continue', () async {
      compteur
        ..ajouter(releve(0, 0))
        ..ajouter(releve(200, 0));
      await compteur.garder();

      final rouvert = Compteur();
      await rouvert.lire();
      rouvert.ouvrir('t1');
      expect(rouvert.km, closeTo(0.2, 0.01));
      // Pendant la coupure, il a suivi le chemin et son angle droit.
      rouvert.ajouter(
        releve(1000, 400, secondes: 300),
        etape: etape,
        ecartMaxM: 50,
      );
      expect(rouvert.km, closeTo(1.4, 0.02));
    });

    test('hors du chemin, une coupure se compte à vol d’oiseau', () {
      compteur
        ..ajouter(releve(0, 0))
        ..ajouter(releve(300, 400, secondes: 300), etape: etape, ecartMaxM: 50);
      expect(compteur.km, closeTo(0.5, 0.01));
    });

    test('un total pas encore envoyé survit à la tournée suivante', () async {
      compteur
        ..ajouter(releve(0, 0))
        ..ajouter(releve(1234, 0, secondes: 60))
        ..ouvrir('t2');
      expect(compteur.km, 0);
      await compteur.garder();
      final rouvert = Compteur();
      await rouvert.lire();
      expect(rouvert.enAttente.keys, ['t1']);
      expect(rouvert.enAttente['t1'], closeTo(1.23, 0.01));
      expect(rouvert.tournee, 't2');
    });

    test('à la déconnexion, le total reste mais plus la position', () async {
      compteur
        ..ajouter(releve(0, 0))
        ..ajouter(releve(500, 0, secondes: 30));
      await compteur.oublierPosition();
      final garde = await const FlutterSecureStorage().read(key: 'distance');
      expect(garde, contains('t1'));
      expect(garde, isNot(contains('6.13')));
    });

    test('un stockage abîmé ne bloque rien', () async {
      FlutterSecureStorage.setMockInitialValues({'distance': '{"metres":'});
      final rouvert = Compteur();
      await rouvert.lire();
      expect(rouvert.km, 0);
    });
  });
}
