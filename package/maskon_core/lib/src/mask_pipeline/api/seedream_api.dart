import '../../env/maskon_env.dart';
import 'mask_generation_api.dart';

class SeedreamApi implements MaskGenerationApi {
  SeedreamApi(this.env);

  final MaskonEnv env;

  @override
  String get providerId => 'seedream_4_5';

  @override
  Future<MultiViewSheet> generateMultiViewGrid({
    required String prompt,
    required Map<String, Object> parametricVariation,
    required String archetypeId,
  }) {
    throw UnimplementedError(
      'SeedreamApi.generateMultiViewGrid is not implemented yet.',
    );
  }
}
