import 'package:meta/meta.dart';

@immutable
class FaceBlendshapeFrame {
  const FaceBlendshapeFrame({
    required this.timestampMicros,
    required this.weights,
  });

  final int timestampMicros;
  final List<double> weights;

  static const int expectedWeightCount = 52;

  factory FaceBlendshapeFrame.fromMap(Map<Object?, Object?> map) {
    final weightsRaw = map['weights'];
    final weights = weightsRaw is List
        ? weightsRaw
            .whereType<num>()
            .map<double>((n) => n.toDouble())
            .toList(growable: false)
        : const <double>[];
    return FaceBlendshapeFrame(
      timestampMicros: (map['timestampMicros'] as num?)?.toInt() ?? 0,
      weights: weights,
    );
  }
}
