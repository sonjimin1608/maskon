import 'dart:typed_data';

class NativeFacePoint {
  const NativeFacePoint(this.x, this.y, this.z);

  final double x;
  final double y;
  final double z;
}

class NativeFaceTriangle {
  const NativeFaceTriangle(this.p1, this.p2, this.p3);

  final NativeFacePoint p1;
  final NativeFacePoint p2;
  final NativeFacePoint p3;
}

class NativeFaceMesh {
  const NativeFaceMesh(this.points, this.triangles);

  final List<NativeFacePoint> points;
  final List<NativeFaceTriangle> triangles;
}

class NativeFaceMeshEvent {
  const NativeFaceMeshEvent({
    required this.faces,
    required this.imageWidth,
    required this.imageHeight,
    required this.rotation,
    required this.previewWidth,
    required this.previewHeight,
    required this.displayWidth,
    required this.displayHeight,
  });

  final List<NativeFaceMesh> faces;
  final int imageWidth;
  final int imageHeight;
  final int rotation;
  final int previewWidth;
  final int previewHeight;
  final int displayWidth;
  final int displayHeight;

  factory NativeFaceMeshEvent.fromEvent(dynamic event) {
    final map = event as Map<dynamic, dynamic>;
    final pointsArray = map['points'] as Float32List? ?? Float32List(0);
    final triArray = map['triangles'] as Int32List? ?? Int32List(0);

    final points = <NativeFacePoint>[];
    for (var i = 0; i + 2 < pointsArray.length; i += 3) {
      points.add(
        NativeFacePoint(pointsArray[i], pointsArray[i + 1], pointsArray[i + 2]),
      );
    }

    final triangles = <NativeFaceTriangle>[];
    for (var i = 0; i + 2 < triArray.length; i += 3) {
      final idx1 = triArray[i];
      final idx2 = triArray[i + 1];
      final idx3 = triArray[i + 2];
      if (idx1 < points.length &&
          idx2 < points.length &&
          idx3 < points.length) {
        triangles.add(
          NativeFaceTriangle(points[idx1], points[idx2], points[idx3]),
        );
      }
    }

    final faces = points.isEmpty
        ? const <NativeFaceMesh>[]
        : <NativeFaceMesh>[NativeFaceMesh(points, triangles)];

    return NativeFaceMeshEvent(
      faces: faces,
      imageWidth: (map['imageWidth'] as num?)?.toInt() ?? 0,
      imageHeight: (map['imageHeight'] as num?)?.toInt() ?? 0,
      rotation: (map['rotation'] as num?)?.toInt() ?? 0,
      previewWidth: (map['previewWidth'] as num?)?.toInt() ?? 0,
      previewHeight: (map['previewHeight'] as num?)?.toInt() ?? 0,
      displayWidth: (map['displayWidth'] as num?)?.toInt() ?? 0,
      displayHeight: (map['displayHeight'] as num?)?.toInt() ?? 0,
    );
  }
}
