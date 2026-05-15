import 'package:flutter/material.dart';

/// MaskOn wordmark.
class MaskOnLogo extends StatelessWidget {
  const MaskOnLogo({super.key, this.fontSize = 26});

  static const _assetPath = 'assets/logo/maskon_logo_wordmark.png';

  final double fontSize;

  @override
  Widget build(BuildContext context) {
    return Image.asset(
      _assetPath,
      height: fontSize * 1.15,
      fit: BoxFit.contain,
      filterQuality: FilterQuality.high,
      semanticLabel: 'MaskOn',
    );
  }
}
