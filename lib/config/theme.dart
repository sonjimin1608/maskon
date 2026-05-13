import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

class AppTheme {
  AppTheme._();

  // ─── Twilight Magic Playground Palette ───
  // Light warm shell · light lavender content cards · pink/cyan accents
  // Dark bottom-nav bar to ground the bright shell.
  static const Color shell = Color(0xFFF5F2EC);
  static const Color shellDeep = Color(0xFFEBE6DC);
  static const Color cardBg = Color(0xFFE8E2F4);
  static const Color cardBgDeep = Color(0xFFD9D0EB);
  static const Color navBg = Color(0xFF160A28);

  static const Color surface = Color.fromRGBO(31, 18, 56, 0.06);
  static const Color surfaceEdge = Color.fromRGBO(31, 18, 56, 0.08);
  static const Color cardLine = Color.fromRGBO(31, 18, 56, 0.14);

  static const Color pink = Color(0xFFFF2A6D);
  static const Color cyan = Color(0xFF05D9E8);
  static const Color violet = Color(0xFFA988FF);
  static const Color mint = Color(0xFF5EEAD4);
  static const Color amber = Color(0xFFF4B942);

  static const Color glowPink = Color.fromRGBO(255, 42, 109, 0.40);
  static const Color glowCyan = Color.fromRGBO(5, 217, 232, 0.32);
  static const Color glowViolet = Color.fromRGBO(169, 136, 255, 0.40);

  static const Color textOnLight = Color(0xFF1F1238);
  static const Color textOnLightMut = Color.fromRGBO(31, 18, 56, 0.5);
  static const Color textOnLightSoft = Color.fromRGBO(31, 18, 56, 0.7);
  static const Color textOnCard = Color(0xFF1F1238);
  static const Color textOnCardMut = Color.fromRGBO(31, 18, 56, 0.45);
  static const Color textOnDark = Color(0xFFFFFFFF);
  static const Color textOnDarkMut = Color.fromRGBO(255, 255, 255, 0.62);
  static const Color textOnDarkSoft = Color.fromRGBO(255, 255, 255, 0.40);

  // ─── Studio (dark take-over) Palette ───
  static const Color studioBg = Color(0xFF080414);
  static const Color studioBgDeep = Color(0xFF04020B);
  static const Color studioCard = Color(0xFF120A26);
  static const Color studioCardDeep = Color(0xFF0C0620);
  static const Color studioCardEdge = Color.fromRGBO(180, 160, 255, 0.10);
  static const Color studioText = Color(0xFFF4F0FF);
  static const Color studioTextSec = Color.fromRGBO(244, 240, 255, 0.62);
  static const Color studioTextMut = Color.fromRGBO(244, 240, 255, 0.38);

  // ─── Legacy aliases (preserved so existing screens compile) ───
  static const Color primaryPurple = violet;
  static const Color accentOrange = pink;
  static const Color maskTeal = cyan;
  static const Color maskBlue = violet;
  static const Color maskYellow = amber;
  static const Color accentRed = pink;
  static const Color heartRed = pink;

  static const Color darkBg = studioBg;
  static const Color darkSurface = studioCard;
  static const Color darkCard = studioCardDeep;
  static const Color darkDivider = Color(0xFF2A2A2A);
  static const Color darkTextPrimary = studioText;
  static const Color darkTextSecondary = Color.fromRGBO(244, 240, 255, 0.62);
  static const Color darkTextTertiary = Color.fromRGBO(244, 240, 255, 0.38);

  static const Color lightBg = shell;
  static const Color lightSurface = cardBg;
  static const Color lightCard = cardBg;
  static const Color lightDivider = Color.fromRGBO(31, 18, 56, 0.08);
  static const Color lightTextPrimary = textOnLight;
  static const Color lightTextSecondary = textOnLightMut;

  // ─── Gradients ───
  static const LinearGradient primaryGradient = LinearGradient(
    colors: [pink, violet, cyan],
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
  );

  static const LinearGradient maskGradient = LinearGradient(
    colors: [cyan, violet, pink],
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
  );

  static const LinearGradient storyGradient = LinearGradient(
    colors: [pink, violet, cyan],
    begin: Alignment.bottomLeft,
    end: Alignment.topRight,
  );

  static const LinearGradient instagramGradient = LinearGradient(
    colors: [pink, Color(0xFFB85CFF), violet, cyan],
    begin: Alignment.bottomLeft,
    end: Alignment.topRight,
  );

  // ─── Text styles (Pretendard for body, Space Grotesk for stats/logo) ───
  static TextStyle pretendard({
    double fontSize = 14,
    FontWeight fontWeight = FontWeight.w500,
    Color? color,
    double letterSpacing = -0.1,
    double? height,
  }) =>
      GoogleFonts.notoSansKr(
        fontSize: fontSize,
        fontWeight: fontWeight,
        color: color,
        letterSpacing: letterSpacing,
        height: height,
      );

  static TextStyle spaceGrotesk({
    double fontSize = 22,
    FontWeight fontWeight = FontWeight.w700,
    Color? color,
    double letterSpacing = -0.6,
  }) =>
      GoogleFonts.spaceGrotesk(
        fontSize: fontSize,
        fontWeight: fontWeight,
        color: color,
        letterSpacing: letterSpacing,
      );

  // ─── Light Theme (Twilight Magic) ───
  static ThemeData get lightTheme {
    final base = ThemeData(
      brightness: Brightness.light,
      scaffoldBackgroundColor: shell,
      primaryColor: pink,
      colorScheme: const ColorScheme.light(
        primary: pink,
        secondary: cyan,
        surface: cardBg,
        onPrimary: Colors.white,
        onSurface: textOnCard,
        error: pink,
      ),
      appBarTheme: AppBarTheme(
        backgroundColor: shell,
        foregroundColor: textOnLight,
        elevation: 0,
        scrolledUnderElevation: 0,
        centerTitle: false,
        titleTextStyle: GoogleFonts.notoSansKr(
          color: textOnLight,
          fontSize: 20,
          fontWeight: FontWeight.w700,
          letterSpacing: -0.4,
        ),
        iconTheme: const IconThemeData(color: textOnLight),
      ),
      cardTheme: CardThemeData(
        color: cardBg,
        elevation: 0,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(26)),
      ),
      dividerTheme: const DividerThemeData(color: cardLine, thickness: 0.5),
      bottomNavigationBarTheme: const BottomNavigationBarThemeData(
        backgroundColor: navBg,
        selectedItemColor: Colors.white,
        unselectedItemColor: textOnDarkSoft,
        type: BottomNavigationBarType.fixed,
        showSelectedLabels: false,
        showUnselectedLabels: false,
        elevation: 0,
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: surface,
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 16,
          vertical: 14,
        ),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(16),
          borderSide: BorderSide.none,
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(16),
          borderSide: const BorderSide(color: cardLine),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(16),
          borderSide: const BorderSide(color: pink, width: 1.5),
        ),
        hintStyle: GoogleFonts.notoSansKr(color: textOnLightMut, fontSize: 14),
      ),
      elevatedButtonTheme: ElevatedButtonThemeData(
        style: ElevatedButton.styleFrom(
          backgroundColor: textOnLight,
          foregroundColor: Colors.white,
          elevation: 0,
          padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 14),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(16),
          ),
          textStyle: GoogleFonts.notoSansKr(
            fontSize: 15,
            fontWeight: FontWeight.w700,
          ),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: textOnLight,
          side: const BorderSide(color: cardLine),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(14),
          ),
          padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 12),
          textStyle: GoogleFonts.notoSansKr(
            fontSize: 14,
            fontWeight: FontWeight.w600,
          ),
        ),
      ),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: textOnLight,
        contentTextStyle: const TextStyle(color: Colors.white),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
        behavior: SnackBarBehavior.floating,
      ),
      iconTheme: const IconThemeData(color: textOnLight),
    );

    return base.copyWith(
      textTheme: GoogleFonts.notoSansKrTextTheme(base.textTheme).copyWith(
        displayLarge: GoogleFonts.notoSansKr(
          color: textOnLight,
          fontWeight: FontWeight.w800,
          fontSize: 28,
          letterSpacing: -0.6,
        ),
        headlineLarge: GoogleFonts.notoSansKr(
          color: textOnLight,
          fontWeight: FontWeight.w800,
          fontSize: 24,
          letterSpacing: -0.5,
        ),
        headlineMedium: GoogleFonts.notoSansKr(
          color: textOnLight,
          fontWeight: FontWeight.w700,
          fontSize: 19,
          letterSpacing: -0.4,
        ),
        headlineSmall: GoogleFonts.notoSansKr(
          color: textOnLight,
          fontWeight: FontWeight.w700,
          fontSize: 17,
          letterSpacing: -0.3,
        ),
        titleLarge: GoogleFonts.notoSansKr(
          color: textOnLight,
          fontWeight: FontWeight.w700,
          fontSize: 16,
          letterSpacing: -0.3,
        ),
        bodyLarge: GoogleFonts.notoSansKr(
          color: textOnLight,
          fontWeight: FontWeight.w500,
          fontSize: 15,
          letterSpacing: -0.2,
          height: 1.4,
        ),
        bodyMedium: GoogleFonts.notoSansKr(
          color: textOnLightSoft,
          fontWeight: FontWeight.w400,
          fontSize: 14,
          letterSpacing: -0.1,
          height: 1.4,
        ),
        bodySmall: GoogleFonts.notoSansKr(
          color: textOnLightMut,
          fontWeight: FontWeight.w400,
          fontSize: 12.5,
          letterSpacing: -0.1,
          height: 1.4,
        ),
        labelLarge: GoogleFonts.notoSansKr(
          color: textOnLight,
          fontWeight: FontWeight.w600,
          fontSize: 14,
          letterSpacing: -0.1,
        ),
      ),
    );
  }

  // ─── Dark Theme (Studio-flavoured) ───
  static ThemeData get darkTheme {
    final base = ThemeData(
      brightness: Brightness.dark,
      scaffoldBackgroundColor: studioBg,
      primaryColor: pink,
      colorScheme: const ColorScheme.dark(
        primary: pink,
        secondary: cyan,
        surface: studioCard,
        error: pink,
      ),
      appBarTheme: AppBarTheme(
        backgroundColor: studioBg,
        elevation: 0,
        scrolledUnderElevation: 0,
        titleTextStyle: GoogleFonts.notoSansKr(
          color: studioText,
          fontSize: 20,
          fontWeight: FontWeight.w700,
          letterSpacing: -0.4,
        ),
        iconTheme: const IconThemeData(color: studioText),
      ),
      cardTheme: CardThemeData(
        color: studioCard,
        elevation: 0,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(22)),
      ),
      dividerTheme: const DividerThemeData(
        color: Color.fromRGBO(255, 255, 255, 0.08),
        thickness: 0.5,
      ),
      bottomNavigationBarTheme: const BottomNavigationBarThemeData(
        backgroundColor: studioBg,
        selectedItemColor: studioText,
        unselectedItemColor: studioTextMut,
        type: BottomNavigationBarType.fixed,
        showSelectedLabels: false,
        showUnselectedLabels: false,
        elevation: 0,
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: studioCardDeep,
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 16,
          vertical: 14,
        ),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(16),
          borderSide: BorderSide.none,
        ),
        hintStyle: GoogleFonts.notoSansKr(color: studioTextMut),
      ),
      elevatedButtonTheme: ElevatedButtonThemeData(
        style: ElevatedButton.styleFrom(
          backgroundColor: pink,
          foregroundColor: Colors.white,
          elevation: 0,
          padding: const EdgeInsets.symmetric(horizontal: 28, vertical: 14),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(16),
          ),
          textStyle: GoogleFonts.notoSansKr(
            fontSize: 15,
            fontWeight: FontWeight.w700,
          ),
        ),
      ),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: studioCard,
        contentTextStyle: const TextStyle(color: studioText),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
        behavior: SnackBarBehavior.floating,
      ),
    );

    return base.copyWith(
      textTheme: GoogleFonts.notoSansKrTextTheme(base.textTheme),
    );
  }
}
