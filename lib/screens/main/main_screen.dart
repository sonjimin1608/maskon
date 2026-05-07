import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../providers/auth_provider.dart';
import '../../providers/feed_provider.dart';
import '../../config/theme.dart';
import '../camera/mask_try_on_screen.dart';
import '../debug/filament_test_screen.dart';
import '../feed/feed_screen.dart';
import '../search/search_screen.dart';
import '../create_post/create_post_screen.dart';
import '../notifications/notifications_screen.dart';
import '../profile/profile_screen.dart';

class MainScreen extends StatefulWidget {
  const MainScreen({super.key});

  @override
  State<MainScreen> createState() => _MainScreenState();
}

class _MainScreenState extends State<MainScreen> {
  int _currentIndex = 0;

  late final List<Widget> _screens;

  @override
  void initState() {
    super.initState();
    final authProvider = context.read<AuthProvider>();
    final userId = authProvider.currentUserId ?? '';

    _screens = [
      const FeedScreen(),
      const SearchScreen(),
      const SizedBox(), // Placeholder for camera/create - handled differently
      const NotificationsScreen(),
      ProfileScreen(userId: userId),
    ];

    // Start listening to feed
    context.read<FeedProvider>().startListening();
  }

  void _onTabTapped(int index) {
    if (index == 2) {
      // Camera/Create post - navigate to create post screen
      Navigator.of(context).push(
        PageRouteBuilder(
          pageBuilder: (context, animation, secondaryAnimation) =>
              const CreatePostScreen(),
          transitionsBuilder: (context, animation, secondaryAnimation, child) {
            return SlideTransition(
              position: Tween<Offset>(
                begin: const Offset(0, 1),
                end: Offset.zero,
              ).animate(CurvedAnimation(
                parent: animation,
                curve: Curves.easeOutCubic,
              )),
              child: child,
            );
          },
          transitionDuration: const Duration(milliseconds: 300),
        ),
      );
    } else {
      setState(() => _currentIndex = index);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      floatingActionButton: kDebugMode
          ? Row(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                FloatingActionButton.small(
                  heroTag: 'debug-mask-try-on',
                  backgroundColor: Colors.teal,
                  tooltip: 'AR mask try-on',
                  onPressed: () => Navigator.of(context).push(
                    MaterialPageRoute<void>(
                      builder: (_) => const MaskTryOnScreen(),
                    ),
                  ),
                  child: const Icon(Icons.face_retouching_natural),
                ),
                const SizedBox(width: 10),
                FloatingActionButton.small(
                  heroTag: 'debug-filament-spike',
                  backgroundColor: Colors.deepPurple,
                  tooltip: 'Filament §2.2 spike',
                  onPressed: () => Navigator.of(context).push(
                    MaterialPageRoute<void>(
                      builder: (_) => const FilamentTestScreen(),
                    ),
                  ),
                  child: const Icon(Icons.view_in_ar),
                ),
              ],
            )
          : null,
      floatingActionButtonLocation: FloatingActionButtonLocation.startFloat,
      body: IndexedStack(
        index: _currentIndex,
        children: _screens,
      ),
      bottomNavigationBar: Container(
        decoration: BoxDecoration(
          border: Border(
            top: BorderSide(
              color: Theme.of(context).dividerTheme.color ?? AppTheme.darkDivider,
              width: 0.5,
            ),
          ),
        ),
        child: BottomNavigationBar(
          currentIndex: _currentIndex,
          onTap: _onTabTapped,
          items: [
            BottomNavigationBarItem(
              icon: Icon(
                _currentIndex == 0 ? Icons.home : Icons.home_outlined,
                size: 28,
              ),
              label: '홈',
            ),
            BottomNavigationBarItem(
              icon: Icon(
                _currentIndex == 1 ? Icons.search : Icons.search_outlined,
                size: 28,
              ),
              label: '검색',
            ),
            BottomNavigationBarItem(
              icon: Container(
                padding: const EdgeInsets.all(6),
                decoration: BoxDecoration(
                  gradient: AppTheme.storyGradient,
                  borderRadius: BorderRadius.circular(8),
                ),
                child: const Icon(
                  Icons.add,
                  size: 22,
                  color: Colors.white,
                ),
              ),
              label: '만들기',
            ),
            BottomNavigationBarItem(
              icon: Icon(
                _currentIndex == 3
                    ? Icons.favorite
                    : Icons.favorite_border,
                size: 28,
              ),
              label: '알림',
            ),
            BottomNavigationBarItem(
              icon: Icon(
                _currentIndex == 4 ? Icons.person : Icons.person_outline,
                size: 28,
              ),
              label: '프로필',
            ),
          ],
        ),
      ),
    );
  }
}
