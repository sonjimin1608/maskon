import 'package:flutter/material.dart';
import 'native_face_mesh.dart';

class FaceMeshPainter extends CustomPainter {
  final List<NativeFaceMesh> faces;
  final Size absoluteImageSize;
  final bool isFrontCamera;

  FaceMeshPainter({
    required this.faces,
    required this.absoluteImageSize,
    required this.isFrontCamera,
  });

  @override
  void paint(Canvas canvas, Size size) {
    if (faces.isEmpty) return;

    final Paint linePaint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.0
      ..color = Colors.greenAccent.withOpacity(0.5);

    final Paint dotPaint = Paint()
      ..style = PaintingStyle.fill
      ..color = Colors.greenAccent;

    for (final face in faces) {
      // 1. 선 그리기 (Triangles)
      for (final triangle in face.triangles) {
        final p1 = triangle.p1;
        final p2 = triangle.p2;
        final p3 = triangle.p3;

        final mappedP1 = Offset(_translateX(p1.x.toDouble(), size), _translateY(p1.y.toDouble(), size));
        final mappedP2 = Offset(_translateX(p2.x.toDouble(), size), _translateY(p2.y.toDouble(), size));
        final mappedP3 = Offset(_translateX(p3.x.toDouble(), size), _translateY(p3.y.toDouble(), size));

        final path = Path()
          ..moveTo(mappedP1.dx, mappedP1.dy)
          ..lineTo(mappedP2.dx, mappedP2.dy)
          ..lineTo(mappedP3.dx, mappedP3.dy)
          ..close();
        canvas.drawPath(path, linePaint);
      }

      // 2. 점 그리기 (Points)
      for (final point in face.points) {
        final double mappedX = _translateX(point.x.toDouble(), size);
        final double mappedY = _translateY(point.y.toDouble(), size);
        // 점 크기를 기존 1.5에서 절반인 0.75로 줄임
        canvas.drawCircle(Offset(mappedX, mappedY), 0.75, dotPaint);
      }
    }
  }

  double _translateX(double x, Size size) {
    double scaledX = x * (size.width / absoluteImageSize.width);
    if (isFrontCamera) {
      return size.width - scaledX;
    }
    return scaledX;
  }

  double _translateY(double y, Size size) {
    return y * (size.height / absoluteImageSize.height);
  }

  @override
  bool shouldRepaint(FaceMeshPainter oldDelegate) {
    return oldDelegate.faces != faces ||
           oldDelegate.absoluteImageSize != absoluteImageSize ||
           oldDelegate.isFrontCamera != isFrontCamera;
  }
}
