import 'package:meta/meta.dart';

@immutable
class HeadPoseFrame {
  const HeadPoseFrame({
    required this.timestampMicros,
    required this.yawDegrees,
    required this.pitchDegrees,
    required this.rollDegrees,
    required this.confidence,
  });

  final int timestampMicros;
  final double yawDegrees;
  final double pitchDegrees;
  final double rollDegrees;
  final double confidence;

  factory HeadPoseFrame.fromMap(Map<Object?, Object?> map) {
    return HeadPoseFrame(
      timestampMicros: (map['timestampMicros'] as num?)?.toInt() ?? 0,
      yawDegrees: (map['yawDegrees'] as num?)?.toDouble() ?? 0,
      pitchDegrees: (map['pitchDegrees'] as num?)?.toDouble() ?? 0,
      rollDegrees: (map['rollDegrees'] as num?)?.toDouble() ?? 0,
      confidence: (map['confidence'] as num?)?.toDouble() ?? 0,
    );
  }
}
