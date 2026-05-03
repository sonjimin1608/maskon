import '../stages/stage3_rigging.dart';

abstract class RiggingValidator {
  bool isNatural(RiggedMaskAsset asset);
}

class StubRiggingValidator implements RiggingValidator {
  const StubRiggingValidator();

  @override
  bool isNatural(RiggedMaskAsset asset) => asset.blendshapeCount > 0;
}
