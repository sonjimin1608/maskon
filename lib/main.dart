import 'package:flutter/material.dart';
import 'package:flutter_dotenv/flutter_dotenv.dart';
import 'package:maskon_core/maskon_core.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:timeago/timeago.dart' as timeago;

import 'app.dart';

void main() async {
  WidgetsFlutterBinding.ensureInitialized();

  await dotenv.load(fileName: '.env');
  final env = _buildMaskonEnv();
  final configError = _validateSupabaseConfig(env);

  if (configError != null) {
    runApp(MaskOnConfigErrorApp(message: configError));
    return;
  }

  await Supabase.initialize(url: env.supabaseUrl, anonKey: env.supabaseAnonKey);

  timeago.setLocaleMessages('ko', timeago.KoMessages());

  runApp(MaskOnApp(env: env));
}

MaskonEnv _buildMaskonEnv() {
  String read(String key) => dotenv.maybeGet(key) ?? '';
  return MaskonEnv(
    nanoBananaApiKey: read('NANO_BANANA_API_KEY'),
    gptImageApiKey: read('GPT_IMAGE_API_KEY'),
    geminiApiKey: read('GEMINI_API_KEY'),
    seedreamApiKey: read('SEEDREAM_API_KEY'),
    hunyuan3dEndpoint: read('HUNYUAN3D_ENDPOINT'),
    embeddingEndpoint: read('EMBEDDING_ENDPOINT'),
    maskAssetCdnBaseUrl: read('MASK_ASSET_CDN_BASE_URL'),
    supabaseUrl: read('SUPABASE_URL'),
    supabaseAnonKey: read('SUPABASE_ANON_KEY'),
    tripoApiKey: read('TRIPO_API_KEY'),
  );
}

String? _validateSupabaseConfig(MaskonEnv env) {
  final supabaseUrl = env.supabaseUrl.trim();
  final supabaseAnonKey = env.supabaseAnonKey.trim();

  if (supabaseUrl.isEmpty || supabaseAnonKey.isEmpty) {
    return '.env에 SUPABASE_URL과 SUPABASE_ANON_KEY를 설정해주세요.';
  }

  final uri = Uri.tryParse(supabaseUrl);
  if (uri == null || uri.host.isEmpty || !uri.hasScheme) {
    return 'SUPABASE_URL 형식이 올바르지 않습니다. Supabase 프로젝트 URL을 입력해주세요.';
  }

  if (uri.host == 'example.supabase.co' ||
      supabaseAnonKey == 'replace-with-your-supabase-anon-key') {
    return '.env의 Supabase 예시 값을 실제 프로젝트 값으로 교체해주세요.';
  }

  return null;
}

class MaskOnConfigErrorApp extends StatelessWidget {
  const MaskOnConfigErrorApp({super.key, required this.message});

  final String message;

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      debugShowCheckedModeBanner: false,
      home: Scaffold(
        backgroundColor: Colors.black,
        body: SafeArea(
          child: Center(
            child: Padding(
              padding: const EdgeInsets.all(32),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Icon(
                    Icons.cloud_off_outlined,
                    color: Colors.redAccent,
                    size: 56,
                  ),
                  const SizedBox(height: 20),
                  const Text(
                    'Supabase 설정 필요',
                    style: TextStyle(
                      color: Colors.white,
                      fontSize: 24,
                      fontWeight: FontWeight.w700,
                    ),
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 12),
                  Text(
                    message,
                    style: const TextStyle(
                      color: Color(0xFFB8B8B8),
                      fontSize: 15,
                      height: 1.5,
                    ),
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 20),
                  const Text(
                    'C:\\Users\\jamie\\workspace\\maskon\\.env',
                    style: TextStyle(color: Color(0xFF8A8A8A), fontSize: 12),
                    textAlign: TextAlign.center,
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
