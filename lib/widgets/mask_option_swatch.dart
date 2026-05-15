import 'package:flutter/material.dart';

List<Color>? maskOptionSwatchColors(String optionId) {
  const colors = <String, List<Color>>{
    'creamBeige': [Color(0xFFF6E8D0), Color(0xFFCFAE84)],
    'peachPink': [Color(0xFFFFC1A8), Color(0xFFFF7AAE)],
    'strawberryPink': [Color(0xFFFF8DB3), Color(0xFFE52E6B)],
    'lavenderPurple': [Color(0xFFD7BCFF), Color(0xFF8F5CFF)],
    'sodaBlue': [Color(0xFFB8F1FF), Color(0xFF49A9FF)],
    'mintGreen': [Color(0xFFB9FFE2), Color(0xFF2ED4A7)],
    'lemonYellow': [Color(0xFFFFF5A5), Color(0xFFFFD43B)],
    'orangeCoral': [Color(0xFFFFB36B), Color(0xFFFF6262)],
    'cherryRed': [Color(0xFFFF647C), Color(0xFFB20D35)],
    'blackWhite': [Color(0xFF101010), Color(0xFFFFFFFF)],
    'blackPurple': [Color(0xFF111111), Color(0xFF8B5CFF)],
    'blackMint': [Color(0xFF111111), Color(0xFF54E6C1)],
    'darkBrownBlueGray': [Color(0xFF4A2C22), Color(0xFF71879A)],
    'white': [Color(0xFFFFE8D4), Color(0xFFE7B891)],
    'asian': [Color(0xFFEBC7A0), Color(0xFFC89568)],
    'black': [Color(0xFF704329), Color(0xFF2F1B13)],
    'latino': [Color(0xFFC9894E), Color(0xFF86512C)],
    'darkBrownEyes': [Color(0xFF4B2A18), Color(0xFF1B0F08)],
    'softBrownEyes': [Color(0xFF8B5A34), Color(0xFF4B2C17)],
    'hazelEyes': [Color(0xFF9A6A2F), Color(0xFF4E7A45)],
    'amberEyes': [Color(0xFFC98226), Color(0xFF7A3F13)],
    'blueGrayEyes': [Color(0xFF8FAEC8), Color(0xFF536B83)],
    'greenEyes': [Color(0xFF7DBA76), Color(0xFF245E3A)],
    'violetEyes': [Color(0xFFB69AE8), Color(0xFF6D4CB5)],
  };
  return colors[optionId];
}

class MaskOptionSwatch extends StatelessWidget {
  const MaskOptionSwatch({super.key, required this.colors, this.size = 18});

  final List<Color> colors;
  final double size;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        gradient: LinearGradient(colors: colors),
        border: Border.all(color: Colors.white.withValues(alpha: 0.55)),
      ),
    );
  }
}
