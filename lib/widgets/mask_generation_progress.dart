import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import '../config/theme.dart';

const Duration maskGenerationExpectedDuration = Duration(seconds: 90);

int estimatedMaskGenerationProgressPercent(
  Duration elapsed, {
  Duration expectedDuration = maskGenerationExpectedDuration,
}) {
  if (elapsed <= Duration.zero || expectedDuration <= Duration.zero) {
    return 0;
  }
  final percent =
      elapsed.inMilliseconds * 100 ~/ expectedDuration.inMilliseconds;
  return percent.clamp(0, 99).toInt();
}

class MaskGenerationProgress extends StatelessWidget {
  const MaskGenerationProgress({
    super.key,
    required this.percent,
    this.color = AppTheme.pink,
    this.textColor = AppTheme.textOnCard,
  });

  final int percent;
  final Color color;
  final Color textColor;

  @override
  Widget build(BuildContext context) {
    final clampedPercent = percent.clamp(0, 100).toInt();
    return Semantics(
      label: 'mask generation progress',
      value: '$clampedPercent%',
      child: Row(
        children: [
          Expanded(
            child: ClipRRect(
              borderRadius: BorderRadius.circular(999),
              child: LinearProgressIndicator(
                value: clampedPercent / 100,
                minHeight: 7,
                backgroundColor: color.withValues(alpha: 0.14),
                valueColor: AlwaysStoppedAnimation<Color>(color),
              ),
            ),
          ),
          const SizedBox(width: 10),
          SizedBox(
            width: 42,
            child: Text(
              '$clampedPercent%',
              textAlign: TextAlign.right,
              style: GoogleFonts.spaceGrotesk(
                color: textColor,
                fontSize: 13,
                fontWeight: FontWeight.w800,
              ),
            ),
          ),
        ],
      ),
    );
  }
}
