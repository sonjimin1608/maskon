import 'package:meta/meta.dart';

import '../api/mask_generation_api.dart';
import '../validators/mesh_validator.dart';

@immutable
class MeshAsset {
  const MeshAsset({
    required this.glbBytes,
    required this.polygonCount,
    required this.uvAtlasResolution,
  });

  final List<int> glbBytes;
  final int polygonCount;
  final int uvAtlasResolution;
}

abstract class Hunyuan3dGateway {
  Future<MeshAsset> convert(MultiViewSheet sheet);
}

class Stage2Mesh {
  Stage2Mesh({
    required Hunyuan3dGateway gateway,
    required MeshValidator validator,
    int maxAttempts = 3,
  })  : _gateway = gateway,
        _validator = validator,
        _maxAttempts = maxAttempts;

  final Hunyuan3dGateway _gateway;
  final MeshValidator _validator;
  final int _maxAttempts;

  Future<MeshAsset> run(MultiViewSheet sheet) async {
    Object? lastError;
    for (var attempt = 1; attempt <= _maxAttempts; attempt++) {
      final mesh = await _gateway.convert(sheet);
      if (_validator.isAcceptable(mesh)) {
        return mesh;
      }
      lastError = StateError('mesh defect rejected on attempt $attempt');
    }
    throw StateError('Stage2Mesh exhausted retries. Last error: $lastError');
  }
}
