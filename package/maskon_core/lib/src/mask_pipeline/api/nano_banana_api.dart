import '../../env/maskon_env.dart';
import 'mask_generation_api.dart';

class NanoBananaApi implements MaskGenerationApi {
  NanoBananaApi(this.env);

  final MaskonEnv env;

  @override
  String get providerId => 'nano_banana_2';

  @override
  Future<MultiViewSheet> generateMultiViewGrid({
    required String prompt,
    required Map<String, Object> parametricVariation,
    required String archetypeId,
  }) {
    throw UnimplementedError(
      'NanoBananaApi.generateMultiViewGrid is not implemented yet.',
    );
  }
}
