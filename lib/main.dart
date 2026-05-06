import 'package:flutter/material.dart';
import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_app_check/firebase_app_check.dart';
import 'package:flutter_dotenv/flutter_dotenv.dart';
import 'package:maskon_core/maskon_core.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:timeago/timeago.dart' as timeago;
import 'firebase_options.dart';
import 'app.dart';

void main() async {
  WidgetsFlutterBinding.ensureInitialized();

  await dotenv.load(fileName: '.env');
  final env = _buildMaskonEnv();

  await Supabase.initialize(
    url: env.supabaseUrl,
    anonKey: env.supabaseAnonKey,
  );

  // Firebase 초기화는 §1.4 / §8.2 마이그레이션 완료 시 제거 예정.
  await Firebase.initializeApp(
    options: DefaultFirebaseOptions.currentPlatform,
  );
  await FirebaseAppCheck.instance.activate(
    androidProvider: AndroidProvider.debug,
    appleProvider: AppleProvider.debug,
  );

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
