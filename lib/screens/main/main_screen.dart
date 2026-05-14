import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../config/theme.dart';
import '../../providers/auth_provider.dart';
import '../../providers/feed_provider.dart';
import '../../widgets/maskon/maskon_bottom_nav.dart';
import '../feed/feed_screen.dart';
import '../profile/profile_screen.dart';
import '../search/search_screen.dart';
import '../shorts/shorts_screen.dart';
import '../studio/mask_studio_screen.dart';

class MainScreen extends StatefulWidget {
  const MainScreen({super.key});

  @override
  State<MainScreen> createState() => _MainScreenState();
}

class _MainScreenState extends State<MainScreen> {
  int _currentIndex = 0;
  int _lastFeedIndex = 0;
  final _searchKey = GlobalKey<SearchScreenState>();
  final _profileKey = GlobalKey<ProfileScreenState>();

  late final List<Widget> _screens;

  @override
  void initState() {
    super.initState();
    final userId = context.read<AuthProvider>().currentUserId ?? '';

    _screens = [
      const FeedScreen(),
      SearchScreen(key: _searchKey),
      const SizedBox.shrink(), // index 2 = create (takeover)
      const ShortsScreen(),
      ProfileScreen(key: _profileKey, userId: userId),
    ];

    context.read<FeedProvider>().startListening(currentUserId: userId);
  }

  void _onTabTapped(int index) {
    if (index == 2) {
      Navigator.of(context).push(
        PageRouteBuilder<void>(
          pageBuilder: (context, animation, secondaryAnimation) =>
              const MaskStudioScreen(),
          transitionsBuilder: (context, animation, secondaryAnimation, child) {
            return SlideTransition(
              position:
                  Tween<Offset>(
                    begin: const Offset(0, 1),
                    end: Offset.zero,
                  ).animate(
                    CurvedAnimation(
                      parent: animation,
                      curve: Curves.easeOutCubic,
                    ),
                  ),
              child: child,
            );
          },
          transitionDuration: const Duration(milliseconds: 300),
        ),
      );
    } else {
      final shouldRefresh = index != _currentIndex;
      setState(() {
        _currentIndex = index;
        _lastFeedIndex = index;
      });
      if (shouldRefresh) {
        _refreshSelectedTab(index);
      }
    }
  }

  void _refreshSelectedTab(int index) {
    switch (index) {
      case 0:
        final userId = context.read<AuthProvider>().currentUserId ?? '';
        unawaited(
          context.read<FeedProvider>().refresh(
            currentUserId: userId,
            showLoading: false,
          ),
        );
        return;
      case 1:
        final state = _searchKey.currentState;
        if (state != null) {
          unawaited(state.refresh(showLoading: false));
        }
        return;
      case 4:
        final state = _profileKey.currentState;
        if (state != null) {
          unawaited(state.refresh(showLoading: false));
        }
        return;
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppTheme.shell,
      extendBody: true,
      body: IndexedStack(
        index: _currentIndex == 2 ? _lastFeedIndex : _currentIndex,
        children: _screens,
      ),
      bottomNavigationBar: MaskOnBottomNav(
        activeIndex: _currentIndex,
        onTap: _onTabTapped,
      ),
    );
  }
}
