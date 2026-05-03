import 'package:meta/meta.dart';

@immutable
class MaskonEnv {
  const MaskonEnv({
    required this.nanoBananaApiKey,
    required this.gptImageApiKey,
    required this.seedreamApiKey,
    required this.hunyuan3dEndpoint,
    required this.embeddingEndpoint,
    required this.maskAssetCdnBaseUrl,
  });

  final String nanoBananaApiKey;
  final String gptImageApiKey;
  final String seedreamApiKey;
  final String hunyuan3dEndpoint;
  final String embeddingEndpoint;
  final String maskAssetCdnBaseUrl;

  static const MaskonEnv empty = MaskonEnv(
    nanoBananaApiKey: '',
    gptImageApiKey: '',
    seedreamApiKey: '',
    hunyuan3dEndpoint: '',
    embeddingEndpoint: '',
    maskAssetCdnBaseUrl: '',
  );
}
