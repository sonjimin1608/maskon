import 'package:flutter/material.dart';
import 'package:maskon_mask_core/maskon_mask_core.dart';

class MaskDebugOverlayPainter extends CustomPainter {
  const MaskDebugOverlayPainter({required this.snapshot});

  final MaskDebugSnapshot snapshot;

  @override
  void paint(Canvas canvas, Size size) {
    final axisPaint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2.0
      ..strokeCap = StrokeCap.round;
    final anchorPaint = Paint()
      ..style = PaintingStyle.fill
      ..color = const Color(0xFFFFE082);

    for (final axis in snapshot.axes) {
      axisPaint.color = axis.color;
      final start = Offset(axis.startX * size.width, axis.startY * size.height);
      final end = Offset(axis.endX * size.width, axis.endY * size.height);
      canvas.drawLine(start, end, axisPaint);
      canvas.drawCircle(end, 4.0, Paint()..color = axis.color);
    }

    for (final anchor in snapshot.anchors) {
      final offset = Offset(anchor.x * size.width, anchor.y * size.height);
      canvas.drawCircle(offset, 2.75, anchorPaint);

      final textPainter = TextPainter(
        text: TextSpan(
          text: anchor.name,
          style: const TextStyle(
            color: Colors.white,
            fontSize: 8,
            fontWeight: FontWeight.w600,
            shadows: [Shadow(blurRadius: 2, color: Colors.black)],
          ),
        ),
        textDirection: TextDirection.ltr,
      )..layout(maxWidth: size.width * 0.22);

      textPainter.paint(canvas, offset + const Offset(4, -8));
    }
  }

  @override
  bool shouldRepaint(covariant MaskDebugOverlayPainter oldDelegate) {
    return oldDelegate.snapshot != snapshot;
  }
}
