import '../stages/stage2_mesh.dart';

abstract class MeshValidator {
  bool isAcceptable(MeshAsset mesh);
}

class StubMeshValidator implements MeshValidator {
  const StubMeshValidator();

  @override
  bool isAcceptable(MeshAsset mesh) => mesh.polygonCount > 0;
}
