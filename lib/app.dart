import 'package:flutter/material.dart';
import 'package:maskon_core/maskon_core.dart';
import 'package:provider/provider.dart';
import 'config/theme.dart';
import 'providers/auth_provider.dart';
import 'providers/feed_provider.dart';
import 'screens/auth/login_screen.dart';
import 'screens/auth/splash_screen.dart';
import 'screens/main/main_screen.dart';

// TEMP BYPASS — 회원가입/로그인 화면 버그로 인해 임시로 인증 게이트를 건너뜀.
// 버그 수정 후 `false` 로 되돌리면 원상 복구됨. (todolist.md §X.X 참조)
const bool _kSkipAuth = true;

class MaskOnApp extends StatelessWidget {
  const MaskOnApp({super.key, required this.env});

  final MaskonEnv env;

  @override
  Widget build(BuildContext context) {
    return MultiProvider(
      providers: [
        Provider<MaskonEnv>.value(value: env),

        // ── 기존 Firebase 기반 (§8.2~§8.3 마이그레이션까지 잔존) ────────────
        ChangeNotifierProvider(create: (_) => AuthProvider()),
        ChangeNotifierProvider(create: (_) => FeedProvider()),

        // ── 신규 maskon_core 기반 (§1.4 와이어링) ─────────────────────────
        // Repository 는 §8.2 Supabase 구현 전까지 InMemory* stub 사용.
        // 화면 측 사용처 교체는 §8.5 SNS Feed 재작성 시점에 진행.
        Provider<IdentityRepository>(
          create: (_) => InMemoryIdentityRepository(),
        ),
        Provider<FeedRepository>(
          create: (_) => InMemoryFeedRepository(),
        ),
        ChangeNotifierProvider<IdentityController>(
          create: (ctx) => IdentityController(
            repository: ctx.read<IdentityRepository>(),
          ),
        ),
        ChangeNotifierProvider<FeedController>(
          create: (ctx) => FeedController(
            repository: ctx.read<FeedRepository>(),
          ),
        ),

        // MaskGenerationPipeline 은 §2~§3 Spike 에서 stages 실제 구현 후 와이어링.
        // 지금 placeholder 등록 시 stages constructor 가 비어 있어 의미가 없음.
      ],
      child: MaterialApp(
        debugShowCheckedModeBanner: false,
        title: 'MaskOn',
        theme: AppTheme.lightTheme,
        darkTheme: AppTheme.darkTheme,
        themeMode: ThemeMode.dark,
        home: _kSkipAuth
            ? const MainScreen()
            : Consumer<AuthProvider>(
                builder: (context, authProvider, _) {
                  // Show splash while checking auth
                  if (authProvider.isLoading) {
                    return const SplashScreen();
                  }
                  // Show main screen if authenticated
                  if (authProvider.isAuthenticated) {
                    return const MainScreen();
                  }
                  // Show login screen
                  return const LoginScreen();
                },
              ),
      ),
    );
  }
}
