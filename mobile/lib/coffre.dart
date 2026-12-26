import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Stockage chiffré du téléphone, pour le jeton et le profil.
///
/// S'il est illisible, par exemple après une restauration du téléphone, le
/// livreur se reconnecte simplement : aucune erreur ne remonte.
abstract final class Coffre {
  static const _stockage = FlutterSecureStorage();

  static Future<String?> lire(String cle) async {
    try {
      return await _stockage.read(key: cle);
    } on PlatformException {
      await effacer(cle);
      return null;
    }
  }

  static Future<void> ecrire(String cle, String valeur) async {
    try {
      await _stockage.write(key: cle, value: valeur);
    } on PlatformException {
      // La valeur reste utilisable jusqu'à la fermeture de l'application.
    }
  }

  static Future<void> effacer(String cle) async {
    try {
      await _stockage.delete(key: cle);
    } on PlatformException {
      // Rien de plus à faire : la valeur n'est déjà plus utilisée.
    }
  }
}
