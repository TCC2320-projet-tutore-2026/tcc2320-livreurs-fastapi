import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile/carte.dart';

final _image = base64Decode(
  'R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7',
);

/// Charge une tuile du centre de Lomé et dit si une image est arrivée.
Future<bool> _charger(TileProvider tuiles) {
  final fini = Completer<bool>();
  tuiles
      .getImageWithCancelLoadingSupport(
        const TileCoordinates(8247, 7911, 14),
        TileLayer(urlTemplate: 'https://tuiles.test/{z}/{x}/{y}.png'),
        Completer<void>().future,
      )
      .resolve(ImageConfiguration.empty)
      .addListener(
        ImageStreamListener(
          (_, _) => fini.complete(true),
          onError: (_, _) => fini.complete(false),
        ),
      );
  return fini.future;
}

void main() {
  testWidgets('sans réseau, la carte déjà vue reste affichée', (tester) async {
    await tester.runAsync(() async {
      final dossier = await Directory.systemTemp.createTemp('tuiles');
      late http.BaseRequest demande;
      // Comme OpenStreetMap : une tuile déjà à revérifier quand elle arrive.
      final enLigne = MockClient((recue) async {
        demande = recue;
        return http.Response.bytes(
          _image,
          200,
          headers: {'cache-control': 'max-age=100', 'age': '200'},
        );
      });
      final horsLigne = MockClient(
        (_) async => throw http.ClientException('pas de réseau'),
      );

      expect(
        await _charger(tuilesEnCache(client: horsLigne, dossier: dossier.path)),
        isFalse,
      );
      expect(
        await _charger(tuilesEnCache(client: enLigne, dossier: dossier.path)),
        isTrue,
      );
      final version = RegExp(
        r'^version: ([\d.]+)\+',
        multiLine: true,
      ).firstMatch(File('pubspec.yaml').readAsStringSync())![1];
      expect(demande.headers['User-Agent'], 'com.tcc2320.mobile/$version');

      // L'écriture se fait en arrière-plan.
      await Future<void>.delayed(const Duration(milliseconds: 500));
      PaintingBinding.instance.imageCache
        ..clear()
        ..clearLiveImages();
      expect(
        await _charger(tuilesEnCache(client: horsLigne, dossier: dossier.path)),
        isTrue,
      );

      await BuiltInMapCachingProvider.getOrCreateInstance().destroy(
        deleteCache: true,
      );
      if (dossier.existsSync()) await dossier.delete(recursive: true);
    });
  });
}
