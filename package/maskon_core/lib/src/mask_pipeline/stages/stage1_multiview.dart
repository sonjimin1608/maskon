import '../api/api_router.dart';
import '../api/mask_generation_api.dart';
import '../models/mask_generation_request.dart';
import '../validators/viewpoint_validator.dart';

class Stage1Multiview {
  Stage1Multiview({
    required MaskGenerationApiRouter router,
    required ViewpointValidator validator,
    int maxAttempts = 3,
  })  : _router = router,
        _validator = validator,
        _maxAttempts = maxAttempts;

  final MaskGenerationApiRouter _router;
  final ViewpointValidator _validator;
  final int _maxAttempts;

  Future<MultiViewSheet> run({
    required MaskGenerationRequest request,
    required Map<String, Object> parametricVariation,
  }) async {
    Object? lastError;
    for (var attempt = 1; attempt <= _maxAttempts; attempt++) {
      final sheet = await _router.generateWithFallback(
        prompt: request.userPrompt,
        parametricVariation: parametricVariation,
        archetypeId: request.archetype.id,
      );
      final outcome = _validator.validate(sheet);
      switch (outcome) {
        case ViewpointValidation.ok:
          return sheet;
        case ViewpointValidation.chiralityFlipRecoverable:
          return sheet;
        case ViewpointValidation.angleRetry:
          lastError = StateError('viewpoint angle retry on attempt $attempt');
          continue;
      }
    }
    throw StateError(
      'Stage1Multiview exhausted retries. Last error: $lastError',
    );
  }
}
