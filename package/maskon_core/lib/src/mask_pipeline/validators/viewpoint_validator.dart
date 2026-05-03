import '../api/mask_generation_api.dart';

enum ViewpointValidation {
  ok,
  chiralityFlipRecoverable,
  angleRetry,
}

abstract class ViewpointValidator {
  ViewpointValidation validate(MultiViewSheet sheet);
}

class StubViewpointValidator implements ViewpointValidator {
  const StubViewpointValidator();

  @override
  ViewpointValidation validate(MultiViewSheet sheet) =>
      ViewpointValidation.ok;
}
