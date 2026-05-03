abstract class CollisionDetector {
  Future<double> score(List<double> embedding);
  Future<bool> isCollision(List<double> embedding);
}

class StubCollisionDetector implements CollisionDetector {
  const StubCollisionDetector({this.threshold = 0.92});

  final double threshold;

  @override
  Future<double> score(List<double> embedding) async => 0;

  @override
  Future<bool> isCollision(List<double> embedding) async => false;
}
