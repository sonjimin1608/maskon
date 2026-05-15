import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../config/theme.dart';
import '../../providers/auth_provider.dart';
import '../../providers/feed_provider.dart';
import '../../widgets/maskon/maskon_bottom_nav.dart';
import '../../widgets/notification_bell_button.dart';
import '../feed/feed_screen.dart';
import '../profile/profile_screen.dart';
import '../search/search_screen.dart';
import '../studio/mask_studio_screen.dart';

class MainScreen extends StatefulWidget {
  const MainScreen({super.key});

  @override
  State<MainScreen> createState() => _MainScreenState();
}

class _MainScreenState extends State<MainScreen> {
  static const int _createTabIndex = 2;
  static const int _profileTabIndex = 3;

  int _currentIndex = 0;
  int _lastFeedIndex = 0;
  final _searchKey = GlobalKey<SearchScreenState>();
  final _profileKey = GlobalKey<ProfileScreenState>();

  @override
  void initState() {
    super.initState();
    final userId = _currentFeedUserId();
    context.read<FeedProvider>().startListening(currentUserId: userId);
  }

  void _onTabTapped(int index) {
    if (index == _createTabIndex) {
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
      final shouldRefresh = index == 0 || index != _currentIndex;
      setState(() {
        _currentIndex = index;
        _lastFeedIndex = index;
      });
      if (shouldRefresh) {
        NotificationBellRefreshSignal.refresh();
        _refreshSelectedTab(index);
      }
    }
  }

  void _refreshSelectedTab(int index) {
    switch (index) {
      case 0:
        final userId = _currentFeedUserId();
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
      case _profileTabIndex:
        final state = _profileKey.currentState;
        if (state != null) {
          unawaited(state.refresh(showLoading: false));
        }
        return;
    }
  }

  String _currentFeedUserId() {
    final auth = context.read<AuthProvider>();
    return auth.user?.uid ?? auth.currentUserId ?? '';
  }

  int _screenIndexForTab(int index) {
    switch (index) {
      case 0:
        return 0;
      case 1:
        return 1;
      case _profileTabIndex:
        return 2;
      case _createTabIndex:
        return _screenIndexForTab(
          _lastFeedIndex == _createTabIndex ? 0 : _lastFeedIndex,
        );
    }
    return 0;
  }

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthProvider>();
    final userId = auth.user?.uid ?? auth.currentUserId ?? '';
    final identityId = auth.activeIdentityId;
    final screens = [
      const FeedScreen(),
      SearchScreen(key: _searchKey),
      ProfileScreen(
        key: _profileKey,
        userId: userId,
        identityId: identityId,
        fallbackHandle: auth.activeHandle,
      ),
    ];

    return Scaffold(
      backgroundColor: AppTheme.shell,
      extendBody: true,
      body: IndexedStack(
        index: _screenIndexForTab(_currentIndex),
        children: screens,
      ),
      bottomNavigationBar: MaskOnBottomNav(
        activeIndex: _currentIndex,
        onTap: _onTabTapped,
      ),
    );
  }
}
