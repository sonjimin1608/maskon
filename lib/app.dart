import 'package:flutter/material.dart';
import 'package:maskon_core/maskon_core.dart';
import 'package:provider/provider.dart';

import 'config/theme.dart';
import 'providers/auth_provider.dart';
import 'providers/feed_provider.dart';
import 'screens/auth/login_screen.dart';
import 'screens/auth/required_mask_creation_screen.dart';
import 'screens/auth/splash_screen.dart';
import 'screens/main/main_screen.dart';

const bool _kSkipAuth = false;

class MaskOnApp extends StatelessWidget {
  const MaskOnApp({super.key, required this.env});

  final MaskonEnv env;

  @override
  Widget build(BuildContext context) {
    return MultiProvider(
      providers: [
        Provider<MaskonEnv>.value(value: env),
        ChangeNotifierProvider(create: (_) => AuthProvider()),
        ChangeNotifierProvider(create: (_) => FeedProvider()),
        Provider<IdentityRepository>(
          create: (_) => InMemoryIdentityRepository(),
        ),
        Provider<FeedRepository>(create: (_) => InMemoryFeedRepository()),
        ChangeNotifierProvider<IdentityController>(
          create: (ctx) =>
              IdentityController(repository: ctx.read<IdentityRepository>()),
        ),
        ChangeNotifierProvider<FeedController>(
          create: (ctx) =>
              FeedController(repository: ctx.read<FeedRepository>()),
        ),
      ],
      child: MaterialApp(
        debugShowCheckedModeBanner: false,
        title: 'MaskOn',
        theme: AppTheme.lightTheme,
        darkTheme: AppTheme.darkTheme,
        themeMode: ThemeMode.light,
        home: _kSkipAuth
            ? const MainScreen()
            : Consumer<AuthProvider>(
                builder: (context, authProvider, _) {
                  if (authProvider.isLoading) {
                    return const SplashScreen();
                  }

                  if (authProvider.isAuthenticated) {
                    if (!authProvider.hasActiveMask) {
                      return const RequiredMaskCreationScreen();
                    }
                    return const MainScreen();
                  }

                  return const LoginScreen();
                },
              ),
      ),
    );
  }
}
