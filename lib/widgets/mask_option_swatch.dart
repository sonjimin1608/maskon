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
    'warmPeach': [Color(0xFFFFD2B7), Color(0xFFF2A07A)],
    'porcelainIvory': [Color(0xFFFFF2E4), Color(0xFFE8C8AA)],
    'deepCocoa': [Color(0xFF704329), Color(0xFF2F1B13)],
    'softBeige': [Color(0xFFEBC7A0), Color(0xFFC89568)],
    'roseBeige': [Color(0xFFF0C0B8), Color(0xFFD88D84)],
    'honeyGold': [Color(0xFFE2AF69), Color(0xFFB97833)],
    'oliveBeige': [Color(0xFFD0B17A), Color(0xFF8F7846)],
    'sunTan': [Color(0xFFC9894E), Color(0xFF86512C)],
    'caramelBrown': [Color(0xFFB16D3E), Color(0xFF6E3F24)],
    'lavenderPorcelain': [Color(0xFFE7D8FF), Color(0xFFBBA1E7)],
    'pearlGray': [Color(0xFFE5E0D8), Color(0xFFAAA39C)],
    'mintPorcelain': [Color(0xFFD9F5E8), Color(0xFFA7D6C2)],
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
