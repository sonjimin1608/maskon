import 'package:meta/meta.dart';

@immutable
class MaskonEnv {
  const MaskonEnv({
    required this.nanoBananaApiKey,
    required this.gptImageApiKey,
    required this.geminiApiKey,
    required this.seedreamApiKey,
    required this.hunyuan3dEndpoint,
    required this.embeddingEndpoint,
    required this.maskAssetCdnBaseUrl,
    required this.supabaseUrl,
    required this.supabaseAnonKey,
    required this.tripoApiKey,
  });

  final String nanoBananaApiKey;
  final String gptImageApiKey;
  final String geminiApiKey;
  final String seedreamApiKey;
  final String hunyuan3dEndpoint;
  final String embeddingEndpoint;
  // Cloudflare R2 public bucket base URL (signed URL은 서버에서 발급, 다운로드 host 만 클라이언트가 인지).
  final String maskAssetCdnBaseUrl;
  final String supabaseUrl;
  final String supabaseAnonKey;
  final String tripoApiKey;

  static const MaskonEnv empty = MaskonEnv(
    nanoBananaApiKey: '',
    gptImageApiKey: '',
    geminiApiKey: '',
    seedreamApiKey: '',
    hunyuan3dEndpoint: '',
    embeddingEndpoint: '',
    maskAssetCdnBaseUrl: '',
    supabaseUrl: '',
    supabaseAnonKey: '',
    tripoApiKey: '',
  );
}
