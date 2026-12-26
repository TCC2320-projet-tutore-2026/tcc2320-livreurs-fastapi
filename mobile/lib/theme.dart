import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

/// La même palette que la page d'administration (`web/src/styles.css`).
abstract final class Couleurs {
  static const vert = Color(0xFF138250);
  static const vertFonce = Color(0xFF0E6A41);
  static const vertPale = Color(0xFFE2F1EA);
  static const page = Color(0xFFF2F2F2);
  static const encre = Color(0xFF16191B);
  static const discret = Color(0xFF63686B);

  /// Réservé à ce qui ne va pas, toujours avec un mot.
  static const alerte = Color(0xFFC2410C);
  static const alerteFonce = Color(0xFF9A3412);
  static const alertePale = Color(0xFFFCECE4);
}

/// Fond clair partout : l'application se lit en plein soleil.
ThemeData construireTheme() {
  final couleurs = ColorScheme.fromSeed(
    seedColor: Couleurs.vert,
    primary: Couleurs.vert,
    onPrimary: Colors.white,
    surface: Couleurs.page,
    onSurface: Couleurs.encre,
    onSurfaceVariant: Couleurs.discret,
    error: Couleurs.alerte,
  );
  const texteBouton = TextStyle(
    fontFamily: 'Urbanist',
    fontSize: 17,
    fontWeight: FontWeight.w600,
  );
  final base = ThemeData(colorScheme: couleurs, fontFamily: 'Urbanist');
  final textes = base.textTheme;
  return base.copyWith(
    scaffoldBackgroundColor: Couleurs.page,
    textTheme: textes.copyWith(
      displaySmall: textes.displaySmall?.copyWith(
        fontSize: 38,
        fontWeight: FontWeight.w600,
        letterSpacing: -0.8,
        height: 1.15,
      ),
      headlineMedium: textes.headlineMedium?.copyWith(
        fontSize: 28,
        fontWeight: FontWeight.w500,
        letterSpacing: -0.5,
      ),
      titleLarge: textes.titleLarge?.copyWith(
        fontSize: 25,
        fontWeight: FontWeight.w600,
        letterSpacing: -0.4,
      ),
      titleMedium: textes.titleMedium?.copyWith(
        fontSize: 17,
        fontWeight: FontWeight.w600,
        letterSpacing: 0,
      ),
      bodyLarge: textes.bodyLarge?.copyWith(fontSize: 16, letterSpacing: 0),
      bodyMedium: textes.bodyMedium?.copyWith(
        fontSize: 15,
        letterSpacing: 0,
        color: Couleurs.discret,
      ),
    ),
    snackBarTheme: SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      backgroundColor: Couleurs.encre,
      contentTextStyle: texteBouton.copyWith(fontSize: 15, color: Colors.white),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
    ),
    bottomSheetTheme: const BottomSheetThemeData(
      backgroundColor: Colors.white,
      showDragHandle: true,
    ),
    dialogTheme: DialogThemeData(
      backgroundColor: Colors.white,
      titleTextStyle: texteBouton.copyWith(fontSize: 20, color: Couleurs.encre),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        // Gros boutons : on les touche d'une main, parfois avec des gants.
        minimumSize: const Size(64, 58),
        padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 12),
        textStyle: texteBouton,
        shape: const StadiumBorder(),
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(
        // Le vert courant manque de contraste sur le fond gris.
        foregroundColor: Couleurs.vertFonce,
        minimumSize: const Size(48, 48),
        textStyle: texteBouton.copyWith(fontSize: 16),
      ),
    ),
  );
}

/// Icônes foncées de la barre d'état, sur nos fonds clairs.
const barreEtat = SystemUiOverlayStyle(
  statusBarColor: Colors.transparent,
  statusBarIconBrightness: Brightness.dark,
  statusBarBrightness: Brightness.light,
);
