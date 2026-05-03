import 'package:meta/meta.dart';

import '../models/generated_mask.dart';
import '../models/mask_generation_request.dart';
import '../uniqueness/collision_detector.dart';
import 'stage3_rigging.dart';

@immutable
class PackagedMask {
  const PackagedMask({
    required this.asset,
    required this.embedding,
    required this.collisionScore,
  });

  final GeneratedMask asset;
  final List<double> embedding;
  final double collisionScore;
}

abstract class EmbeddingGateway {
  Future<List<double>> embed(RiggedMaskAsset asset);
}

abstract class MaskAssetUploader {
  Future<({String glbAssetPath, String blendshapeManifestPath})> upload(
    RiggedMaskAsset asset,
  );
}

class Stage4Packaging {
  Stage4Packaging({
    required EmbeddingGateway embedding,
    required CollisionDetector collisionDetector,
    required MaskAssetUploader uploader,
  })  : _embedding = embedding,
        _collisionDetector = collisionDetector,
        _uploader = uploader;

  final EmbeddingGateway _embedding;
  final CollisionDetector _collisionDetector;
  final MaskAssetUploader _uploader;

  Future<PackagedMask> run({
    required MaskGenerationRequest request,
    required RiggedMaskAsset asset,
    required Map<String, Object> parametricFingerprint,
    required String generationSeed,
    required String maskId,
  }) async {
    final embedding = await _embedding.embed(asset);
    final score = await _collisionDetector.score(embedding);
    final paths = await _uploader.upload(asset);
    final mask = GeneratedMask(
      maskId: maskId,
      ownerUserId: request.ownerUserId,
      archetype: request.archetype,
      glbAssetPath: paths.glbAssetPath,
      blendshapeManifestPath: paths.blendshapeManifestPath,
      generationSeed: generationSeed,
      createdAt: DateTime.now().toUtc(),
      parametricFingerprint: parametricFingerprint,
      embeddingVector: embedding,
    );
    return PackagedMask(
      asset: mask,
      embedding: embedding,
      collisionScore: score,
    );
  }
}
