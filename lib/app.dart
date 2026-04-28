import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'config/theme.dart';
import 'providers/auth_provider.dart';
import 'providers/feed_provider.dart';
import 'screens/auth/login_screen.dart';
import 'screens/auth/splash_screen.dart';
import 'screens/main/main_screen.dart';

class MaskOnApp extends StatelessWidget {
  const MaskOnApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MultiProvider(
      providers: [
        ChangeNotifierProvider(create: (_) => AuthProvider()),
        ChangeNotifierProvider(create: (_) => FeedProvider()),
      ],
      child: MaterialApp(
        debugShowCheckedModeBanner: false,
        title: 'MaskOn',
        theme: AppTheme.lightTheme,
        darkTheme: AppTheme.darkTheme,
        themeMode: ThemeMode.dark,
        home: Consumer<AuthProvider>(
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
