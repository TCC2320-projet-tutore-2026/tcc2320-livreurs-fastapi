import 'dart:async';
import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mobile/api.dart';

const _adresse = 'http://serveur.test';

http.Response _json(Object corps, int statut) => http.Response.bytes(
  utf8.encode(jsonEncode(corps)),
  statut,
  headers: {'content-type': 'application/json'},
);

Api _api(MockClientHandler repondre) =>
    Api(client: MockClient(repondre), adresse: _adresse);

Matcher _erreur(String code, {Object? message = anything}) => throwsA(
  isA<ErreurApi>()
      .having((e) => e.code, 'code', code)
      .having((e) => e.message, 'message', message),
);

final _sessionFinie = _json({
  'code': 'non_connecte',
  'message': 'Vous devez être connecté.',
  'champs': <String, String>{},
}, 401);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => FlutterSecureStorage.setMockInitialValues({}));

  test('envoie le corps en JSON et relit les accents', () async {
    late http.Request recue;
    final api = _api((demande) async {
      recue = demande;
      return _json({'nom': 'Dékon'}, 200);
    });

    final reponse = await api.envoyer(
      'POST',
      '/tournees',
      corps: {'libelleRepere': 'Marché de Bè'},
    );

    expect(reponse, {'nom': 'Dékon'});
    expect(recue.url.toString(), '$_adresse/tournees');
    expect(recue.headers['content-type'], startsWith('application/json'));
    expect(jsonDecode(recue.body), {'libelleRepere': 'Marché de Bè'});
    expect(recue.headers, isNot(contains('Authorization')));
  });

  test('protège la recherche dans l’adresse', () async {
    late Uri adresse;
    final api = _api((demande) async {
      adresse = demande.url;
      return _json([], 200);
    });
    await api.envoyer('GET', '/lieux', recherche: {'recherche': 'bè & co'});
    expect(adresse.queryParameters, {'recherche': 'bè & co'});
  });

  test('accepte une réponse vide', () async {
    final api = _api((_) async => http.Response('', 204));
    expect(await api.envoyer('POST', '/deconnexion'), isNull);
  });

  test('garde le jeton d’un démarrage à l’autre, puis l’oublie', () async {
    final entetes = <String?>[];
    Future<http.Response> repondre(http.Request demande) async {
      entetes.add(demande.headers['Authorization']);
      return _json({}, 200);
    }

    final api = _api(repondre);
    await api.demarrer();
    expect(api.connecte.value, isFalse);
    await api.garderJeton('abc');

    final apres = _api(repondre);
    await apres.demarrer();
    expect(apres.connecte.value, isTrue);
    await apres.envoyer('GET', '/moi');

    await apres.oublierJeton();
    expect(apres.connecte.value, isFalse);
    await apres.envoyer('GET', '/sante');
    expect(entetes, ['Bearer abc', null]);

    final dernier = _api(repondre);
    await dernier.demarrer();
    expect(dernier.connecte.value, isFalse);
  });

  test('une session finie déconnecte', () async {
    final api = _api((_) async => _sessionFinie);
    await api.garderJeton('ancien');
    await expectLater(api.envoyer('GET', '/moi'), _erreur('non_connecte'));
    expect(api.connecte.value, isFalse);
  });

  test('un refus tardif n’efface pas un nouveau jeton', () async {
    final retenue = Completer<http.Response>();
    final api = _api((_) => retenue.future);
    await api.garderJeton('ancien');
    final attente = expectLater(
      api.envoyer('GET', '/moi'),
      _erreur('non_connecte'),
    );
    await api.garderJeton('nouveau');
    retenue.complete(_sessionFinie);
    await attente;
    expect(api.connecte.value, isTrue);
  });

  test('transmet le message et les champs refusés', () async {
    final api = _api(
      (_) async => _json({
        'code': 'donnees_invalides',
        'message': 'Certaines informations sont invalides.',
        'champs': {'email': 'Cette adresse email n’est pas valide.'},
      }, 422),
    );
    await expectLater(
      api.envoyer('POST', '/inscription', corps: {}),
      throwsA(
        isA<ErreurApi>().having((e) => e.statut, 'statut', 422).having(
          (e) => e.champs,
          'champs',
          {'email': 'Cette adresse email n’est pas valide.'},
        ),
      ),
    );
  });

  test('sans réseau, le message dit quoi faire', () async {
    final api = _api((_) async => throw http.ClientException('refusée'));
    await expectLater(
      api.envoyer('GET', '/sante'),
      _erreur('hors_connexion', message: contains('Vérifiez votre réseau')),
    );
  });

  test('un serveur trop lent n’attend pas sans fin', () async {
    final api = _api((_) => Completer<http.Response>().future);
    await expectLater(
      api.envoyer('GET', '/sante', delai: const Duration(milliseconds: 20)),
      _erreur('hors_connexion', message: contains('trop de temps')),
    );
  });

  test('une page web à la place du JSON reste une erreur lisible', () async {
    for (final statut in [200, 502]) {
      final api = _api((_) async => http.Response('<html></html>', statut));
      await expectLater(
        api.envoyer('GET', '/sante'),
        _erreur('reponse_illisible'),
      );
    }
    final api = _api((_) async => _json({'detail': 'Not Found'}, 404));
    await expectLater(api.envoyer('GET', '/sante'), _erreur('erreur'));
  });

  test('une erreur ne montre pas son message dans le journal', () {
    const erreur = ErreurApi('x', 'kossi@exemple.tg', statut: 400);
    expect('$erreur', isNot(contains('kossi')));
  });
}
