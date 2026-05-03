import 'dart:async';

import '../shared/ids.dart';
import 'models/generated_mask.dart';
import 'models/mask_generation_progress.dart';
import 'models/mask_generation_request.dart';
import 'stages/stage1_multiview.dart';
import 'stages/stage2_mesh.dart';
import 'stages/stage3_rigging.dart';
import 'stages/stage4_packaging.dart';
import 'uniqueness/collision_detector.dart';
import 'uniqueness/parametric_variation.dart';

class MaskGenerationPipeline {
  MaskGenerationPipeline({
    required Stage1Multiview stage1,
    required Stage2Mesh stage2,
    required Stage3Rigging stage3,
    required Stage4Packaging stage4,
    required ParametricVariationStrategy parametricStrategy,
    required CollisionDetector collisionDetector,
    int maxCollisionRetries = 3,
  })  : _stage1 = stage1,
        _stage2 = stage2,
        _stage3 = stage3,
        _stage4 = stage4,
        _parametricStrategy = parametricStrategy,
        _collisionDetector = collisionDetector,
        _maxCollisionRetries = maxCollisionRetries;

  final Stage1Multiview _stage1;
  final Stage2Mesh _stage2;
  final Stage3Rigging _stage3;
  final Stage4Packaging _stage4;
  final ParametricVariationStrategy _parametricStrategy;
  final CollisionDetector _collisionDetector;
  final int _maxCollisionRetries;

  Stream<MaskGenerationProgress> generate(MaskGenerationRequest request) {
    final controller = StreamController<MaskGenerationProgress>();
    unawaited(_run(request, controller));
    return controller.stream;
  }

  Future<void> _run(
    MaskGenerationRequest request,
    StreamController<MaskGenerationProgress> sink,
  ) async {
    final maskId = Ids.newMaskId();
    var attempt = 0;
    try {
      sink.add(const MaskGenerationProgress(
        stage: MaskGenerationStage.queued,
        attemptCount: 0,
        message: '마스크 생성 준비 중',
      ));

      while (true) {
        attempt += 1;
        final seed = Ids.newSeed();
        final variation = _parametricStrategy.sample(
          archetype: request.archetype,
          userOverrides: request.parametricOverrides,
          seed: seed,
        );

        sink.add(MaskGenerationProgress(
          stage: MaskGenerationStage.stage1Multiview,
          attemptCount: attempt,
          message: '8 view 생성 중',
        ));
        final sheet = await _stage1.run(
          request: request,
          parametricVariation: variation,
        );

        sink.add(MaskGenerationProgress(
          stage: MaskGenerationStage.stage2Mesh,
          attemptCount: attempt,
          message: '3D mesh 변환 중',
        ));
        final mesh = await _stage2.run(sheet);

        sink.add(MaskGenerationProgress(
          stage: MaskGenerationStage.stage3Rigging,
          attemptCount: attempt,
          message: 'ARKit 52 blendshape rigging 중',
        ));
        final rigged = await _stage3.run(mesh);

        sink.add(MaskGenerationProgress(
          stage: MaskGenerationStage.stage4Packaging,
          attemptCount: attempt,
          message: '자산 패키징 + collision check',
        ));
        final packaged = await _stage4.run(
          request: request,
          asset: rigged,
          parametricFingerprint: variation,
          generationSeed: seed,
          maskId: maskId,
        );

        if (await _collisionDetector.isCollision(packaged.embedding) &&
            attempt < _maxCollisionRetries) {
          sink.add(MaskGenerationProgress(
            stage: MaskGenerationStage.collisionRetry,
            attemptCount: attempt,
            message: 'collision 감지 — 재시도',
          ));
          continue;
        }

        sink.add(_completed(packaged.asset, attempt));
        await sink.close();
        return;
      }
    } catch (e, st) {
      sink.add(MaskGenerationProgress(
        stage: MaskGenerationStage.failed,
        attemptCount: attempt,
        message: '마스크 생성 실패',
        failureReason: '$e\n$st',
      ));
      await sink.close();
    }
  }

  MaskGenerationProgress _completed(GeneratedMask mask, int attempt) {
    return MaskGenerationProgress(
      stage: MaskGenerationStage.completed,
      attemptCount: attempt,
      message: '마스크 생성 완료: ${mask.maskId}',
    );
  }
}
