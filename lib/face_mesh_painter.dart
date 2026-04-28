import 'package:flutter/material.dart';
import 'package:maskon_mask_core/maskon_mask_core.dart';

class FaceMeshPainter extends CustomPainter {
  final List<NativeFaceMesh> faces;
  final Size analysisImageSize;
  final bool isFrontCamera;

  FaceMeshPainter({
    required this.faces,
    required this.analysisImageSize,
    required this.isFrontCamera,
  });

  @override
  void paint(Canvas canvas, Size size) {
    if (faces.isEmpty) return;

    final Paint linePaint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 0.6
      ..color = Colors.greenAccent.withValues(alpha: 0.5);

    final Paint dotPaint = Paint()
      ..style = PaintingStyle.fill
      ..color = Colors.greenAccent;

    final fittedSizes = applyBoxFit(BoxFit.cover, analysisImageSize, size);
    final sourceRect = Alignment.center.inscribe(
      fittedSizes.source,
      Offset.zero & analysisImageSize,
    );
    final destinationRect = Alignment.center.inscribe(
      fittedSizes.destination,
      Offset.zero & size,
    );

    for (final face in faces) {
      for (final triangle in face.triangles) {
        final p1 = triangle.p1;
        final p2 = triangle.p2;
        final p3 = triangle.p3;

        final mappedP1 = Offset(
          _translateX(p1.x, sourceRect, destinationRect),
          _translateY(p1.y, sourceRect, destinationRect),
        );
        final mappedP2 = Offset(
          _translateX(p2.x, sourceRect, destinationRect),
          _translateY(p2.y, sourceRect, destinationRect),
        );
        final mappedP3 = Offset(
          _translateX(p3.x, sourceRect, destinationRect),
          _translateY(p3.y, sourceRect, destinationRect),
        );

        final path = Path()
          ..moveTo(mappedP1.dx, mappedP1.dy)
          ..lineTo(mappedP2.dx, mappedP2.dy)
          ..lineTo(mappedP3.dx, mappedP3.dy)
          ..close();
        canvas.drawPath(path, linePaint);
      }

      for (final point in face.points) {
        final double mappedX = _translateX(
          point.x,
          sourceRect,
          destinationRect,
        );
        final double mappedY = _translateY(
          point.y,
          sourceRect,
          destinationRect,
        );
        canvas.drawCircle(Offset(mappedX, mappedY), 0.45, dotPaint);
      }
    }
  }

  double _translateX(double x, Rect sourceRect, Rect destinationRect) {
    double sourceX = x;
    if (isFrontCamera) {
      sourceX = analysisImageSize.width - sourceX;
    }

    return destinationRect.left +
        ((sourceX - sourceRect.left) / sourceRect.width) *
            destinationRect.width;
  }

  double _translateY(double y, Rect sourceRect, Rect destinationRect) {
    return destinationRect.top +
        ((y - sourceRect.top) / sourceRect.height) * destinationRect.height;
  }

  @override
  bool shouldRepaint(FaceMeshPainter oldDelegate) {
    return oldDelegate.faces != faces ||
        oldDelegate.analysisImageSize != analysisImageSize ||
        oldDelegate.isFrontCamera != isFrontCamera;
  }
}
