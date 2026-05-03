import '../../env/maskon_env.dart';
import 'mask_generation_api.dart';

class GptImageApi implements MaskGenerationApi {
  GptImageApi(this.env);

  final MaskonEnv env;

  @override
  String get providerId => 'gpt_image_1_5';

  @override
  Future<MultiViewSheet> generateMultiViewGrid({
    required String prompt,
    required Map<String, Object> parametricVariation,
    required String archetypeId,
  }) {
    throw UnimplementedError(
      'GptImageApi.generateMultiViewGrid is not implemented yet.',
    );
  }
}
