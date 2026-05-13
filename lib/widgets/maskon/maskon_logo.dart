import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import '../../config/theme.dart';

/// MaskOn wordmark — pink "Mask", dark "On", cyan dot.
class MaskOnLogo extends StatelessWidget {
  const MaskOnLogo({super.key, this.fontSize = 26});

  final double fontSize;

  @override
  Widget build(BuildContext context) {
    final dotSize = fontSize * 0.2;
    return Row(
      crossAxisAlignment: CrossAxisAlignment.baseline,
      textBaseline: TextBaseline.alphabetic,
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          'Mask',
          style: GoogleFonts.spaceGrotesk(
            color: AppTheme.pink,
            fontSize: fontSize,
            fontWeight: FontWeight.w700,
            letterSpacing: -0.8,
            height: 1,
          ),
        ),
        Text(
          'On',
          style: GoogleFonts.spaceGrotesk(
            color: AppTheme.textOnLight,
            fontSize: fontSize,
            fontWeight: FontWeight.w700,
            letterSpacing: -0.8,
            height: 1,
          ),
        ),
        const SizedBox(width: 5),
        Container(
          width: dotSize,
          height: dotSize,
          margin: EdgeInsets.only(bottom: fontSize * 0.18),
          decoration: BoxDecoration(
            shape: BoxShape.circle,
            color: AppTheme.cyan,
            boxShadow: const [
              BoxShadow(
                color: AppTheme.glowCyan,
                blurRadius: 6,
                spreadRadius: 1,
              ),
            ],
          ),
        ),
      ],
    );
  }
}
