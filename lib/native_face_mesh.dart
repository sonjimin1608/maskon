class NativeFacePoint {
  final double x, y, z;
  NativeFacePoint(this.x, this.y, this.z);
}

class NativeFaceTriangle {
  final NativeFacePoint p1, p2, p3;
  NativeFaceTriangle(this.p1, this.p2, this.p3);
}

class NativeFaceMesh {
  final List<NativeFacePoint> points;
  final List<NativeFaceTriangle> triangles;
  NativeFaceMesh(this.points, this.triangles);
}
