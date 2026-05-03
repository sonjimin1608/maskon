import 'mask_generation_api.dart';

class MaskGenerationApiRouter {
  MaskGenerationApiRouter({
    required MaskGenerationApi defaultApi,
    List<MaskGenerationApi> fallbacks = const <MaskGenerationApi>[],
  })  : _default = defaultApi,
        _fallbacks = List<MaskGenerationApi>.unmodifiable(fallbacks);

  final MaskGenerationApi _default;
  final List<MaskGenerationApi> _fallbacks;

  Iterable<MaskGenerationApi> get orderedProviders sync* {
    yield _default;
    yield* _fallbacks;
  }

  Future<MultiViewSheet> generateWithFallback({
    required String prompt,
    required Map<String, Object> parametricVariation,
    required String archetypeId,
    void Function(String providerId, Object error)? onProviderFailure,
  }) async {
    Object? lastError;
    for (final api in orderedProviders) {
      try {
        return await api.generateMultiViewGrid(
          prompt: prompt,
          parametricVariation: parametricVariation,
          archetypeId: archetypeId,
        );
      } catch (e) {
        lastError = e;
        onProviderFailure?.call(api.providerId, e);
      }
    }
    throw StateError(
      'All mask generation providers failed. Last error: $lastError',
    );
  }
}
