import 'package:meta/meta.dart';

enum MaskGenerationStage {
  queued,
  stage1Multiview,
  stage2Mesh,
  stage3Rigging,
  stage4Packaging,
  collisionRetry,
  completed,
  failed,
}

@immutable
class MaskGenerationProgress {
  const MaskGenerationProgress({
    required this.stage,
    required this.attemptCount,
    required this.message,
    this.failureReason,
  });

  final MaskGenerationStage stage;
  final int attemptCount;
  final String message;
  final String? failureReason;

  bool get isTerminal =>
      stage == MaskGenerationStage.completed ||
      stage == MaskGenerationStage.failed;
}
