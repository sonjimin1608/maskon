import 'package:meta/meta.dart';

import 'mask_archetype.dart';

@immutable
class GeneratedMask {
  const GeneratedMask({
    required this.maskId,
    required this.ownerUserId,
    required this.archetype,
    required this.glbAssetPath,
    required this.blendshapeManifestPath,
    required this.generationSeed,
    required this.createdAt,
    required this.parametricFingerprint,
    required this.embeddingVector,
  });

  final String maskId;
  final String ownerUserId;
  final MaskArchetype archetype;
  final String glbAssetPath;
  final String blendshapeManifestPath;
  final String generationSeed;
  final DateTime createdAt;
  final Map<String, Object> parametricFingerprint;
  final List<double> embeddingVector;
}
