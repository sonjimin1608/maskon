import 'package:flutter/material.dart';

class MaskDebugAxis {
  const MaskDebugAxis({
    required this.name,
    required this.color,
    required this.startX,
    required this.startY,
    required this.endX,
    required this.endY,
  });

  final String name;
  final Color color;
  final double startX;
  final double startY;
  final double endX;
  final double endY;

  factory MaskDebugAxis.fromMap(Map<dynamic, dynamic> map) {
    return MaskDebugAxis(
      name: map['name'] as String? ?? '',
      color: Color((map['color'] as num?)?.toInt() ?? 0xFFFFFFFF),
      startX: (map['x1'] as num?)?.toDouble() ?? 0.0,
      startY: (map['y1'] as num?)?.toDouble() ?? 0.0,
      endX: (map['x2'] as num?)?.toDouble() ?? 0.0,
      endY: (map['y2'] as num?)?.toDouble() ?? 0.0,
    );
  }
}

class MaskDebugAnchor {
  const MaskDebugAnchor({required this.name, required this.x, required this.y});

  final String name;
  final double x;
  final double y;

  factory MaskDebugAnchor.fromMap(Map<dynamic, dynamic> map) {
    return MaskDebugAnchor(
      name: map['name'] as String? ?? '',
      x: (map['x'] as num?)?.toDouble() ?? 0.0,
      y: (map['y'] as num?)?.toDouble() ?? 0.0,
    );
  }
}

class MaskDebugOutlinePoint {
  const MaskDebugOutlinePoint({
    required this.name,
    required this.x,
    required this.y,
  });

  final String name;
  final double x;
  final double y;

  factory MaskDebugOutlinePoint.fromMap(Map<dynamic, dynamic> map) {
    return MaskDebugOutlinePoint(
      name: map['name'] as String? ?? '',
      x: (map['x'] as num?)?.toDouble() ?? 0.0,
      y: (map['y'] as num?)?.toDouble() ?? 0.0,
    );
  }
}

class MaskDebugScaleMetrics {
  const MaskDebugScaleMetrics({
    required this.anchorScale,
    required this.outlineScale,
    required this.uniformScale,
    required this.finalScale,
    required this.scaleX,
    required this.scaleY,
    required this.scaleZ,
    required this.widthCorrectionRatio,
    required this.heightCorrectionRatio,
    required this.edgeScales,
  });

  final double anchorScale;
  final double? outlineScale;
  final double uniformScale;
  final double finalScale;
  final double scaleX;
  final double scaleY;
  final double scaleZ;
  final double widthCorrectionRatio;
  final double heightCorrectionRatio;
  final MaskDebugEdgeScales? edgeScales;

  factory MaskDebugScaleMetrics.fromMap(Map<dynamic, dynamic> map) {
    final edgeScalesMap = map['edgeScales'] as Map<dynamic, dynamic>?;
    return MaskDebugScaleMetrics(
      anchorScale: (map['anchorScale'] as num?)?.toDouble() ?? 0.0,
      outlineScale: (map['outlineScale'] as num?)?.toDouble(),
      uniformScale:
          (map['uniformScale'] as num?)?.toDouble() ??
          (map['finalScale'] as num?)?.toDouble() ??
          0.0,
      finalScale: (map['finalScale'] as num?)?.toDouble() ?? 0.0,
      scaleX:
          (map['scaleX'] as num?)?.toDouble() ??
          (map['finalScale'] as num?)?.toDouble() ??
          0.0,
      scaleY:
          (map['scaleY'] as num?)?.toDouble() ??
          (map['finalScale'] as num?)?.toDouble() ??
          0.0,
      scaleZ:
          (map['scaleZ'] as num?)?.toDouble() ??
          (map['finalScale'] as num?)?.toDouble() ??
          0.0,
      widthCorrectionRatio:
          (map['widthCorrectionRatio'] as num?)?.toDouble() ?? 1.0,
      heightCorrectionRatio:
          (map['heightCorrectionRatio'] as num?)?.toDouble() ?? 1.0,
      edgeScales: edgeScalesMap == null || edgeScalesMap.isEmpty
          ? null
          : MaskDebugEdgeScales.fromMap(edgeScalesMap),
    );
  }
}

class MaskDebugEdgeScales {
  const MaskDebugEdgeScales({
    required this.left,
    required this.right,
    required this.top,
    required this.bottom,
  });

  final double left;
  final double right;
  final double top;
  final double bottom;

  factory MaskDebugEdgeScales.fromMap(Map<dynamic, dynamic> map) {
    return MaskDebugEdgeScales(
      left: (map['left'] as num?)?.toDouble() ?? 0.0,
      right: (map['right'] as num?)?.toDouble() ?? 0.0,
      top: (map['top'] as num?)?.toDouble() ?? 0.0,
      bottom: (map['bottom'] as num?)?.toDouble() ?? 0.0,
    );
  }
}

class MaskDebugSnapshot {
  const MaskDebugSnapshot({
    required this.viewMode,
    required this.presetView,
    required this.backfaceCulling,
    required this.primitiveVisibility,
    required this.axes,
    required this.anchors,
    required this.outlinePoints,
    required this.scaleMetrics,
  });

  final String viewMode;
  final String presetView;
  final bool backfaceCulling;
  final List<bool> primitiveVisibility;
  final List<MaskDebugAxis> axes;
  final List<MaskDebugAnchor> anchors;
  final List<MaskDebugOutlinePoint> outlinePoints;
  final MaskDebugScaleMetrics? scaleMetrics;

  factory MaskDebugSnapshot.fromEvent(dynamic event) {
    final map = event as Map<dynamic, dynamic>;
    final axes = (map['axes'] as List<dynamic>? ?? const [])
        .map((entry) => MaskDebugAxis.fromMap(entry as Map<dynamic, dynamic>))
        .toList(growable: false);
    final anchors = (map['anchors'] as List<dynamic>? ?? const [])
        .map((entry) => MaskDebugAnchor.fromMap(entry as Map<dynamic, dynamic>))
        .toList(growable: false);
    final outlinePoints = (map['outlinePoints'] as List<dynamic>? ?? const [])
        .map(
          (entry) =>
              MaskDebugOutlinePoint.fromMap(entry as Map<dynamic, dynamic>),
        )
        .toList(growable: false);
    final primitiveVisibility =
        (map['primitiveVisibility'] as List<dynamic>? ?? const [])
            .map((entry) => entry as bool? ?? true)
            .toList(growable: false);
    final scaleMetricsMap = map['scaleMetrics'] as Map<dynamic, dynamic>?;

    return MaskDebugSnapshot(
      viewMode: map['viewMode'] as String? ?? 'fitted',
      presetView: map['presetView'] as String? ?? 'positiveZ',
      backfaceCulling: map['backfaceCulling'] as bool? ?? true,
      primitiveVisibility: primitiveVisibility,
      axes: axes,
      anchors: anchors,
      outlinePoints: outlinePoints,
      scaleMetrics: scaleMetricsMap == null || scaleMetricsMap.isEmpty
          ? null
          : MaskDebugScaleMetrics.fromMap(scaleMetricsMap),
    );
  }
}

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
