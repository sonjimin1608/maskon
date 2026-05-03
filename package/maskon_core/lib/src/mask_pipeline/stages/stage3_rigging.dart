import 'package:meta/meta.dart';

import '../validators/rigging_validator.dart';
import 'stage2_mesh.dart';

@immutable
class RiggedMaskAsset {
  const RiggedMaskAsset({
    required this.mesh,
    required this.blendshapeManifestBytes,
    required this.blendshapeCount,
  });

  final MeshAsset mesh;
  final List<int> blendshapeManifestBytes;
  final int blendshapeCount;
}

abstract class BlendshapeRiggingGateway {
  Future<RiggedMaskAsset> rig(MeshAsset mesh);
}

class Stage3Rigging {
  Stage3Rigging({
    required BlendshapeRiggingGateway gateway,
    required RiggingValidator validator,
    int maxAttempts = 2,
  })  : _gateway = gateway,
        _validator = validator,
        _maxAttempts = maxAttempts;

  final BlendshapeRiggingGateway _gateway;
  final RiggingValidator _validator;
  final int _maxAttempts;

  Future<RiggedMaskAsset> run(MeshAsset mesh) async {
    Object? lastError;
    for (var attempt = 1; attempt <= _maxAttempts; attempt++) {
      final rigged = await _gateway.rig(mesh);
      if (_validator.isNatural(rigged)) {
        return rigged;
      }
      lastError = StateError('rigging quality rejected on attempt $attempt');
    }
    throw StateError(
      'Stage3Rigging exhausted retries. Last error: $lastError',
    );
  }
}
