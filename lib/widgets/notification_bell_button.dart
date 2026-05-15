import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../config/theme.dart';
import '../models/notification_model.dart';
import '../providers/auth_provider.dart';
import '../screens/notifications/notifications_screen.dart';
import '../services/database_service.dart';

class NotificationBellRefreshSignal {
  NotificationBellRefreshSignal._();

  static final notifier = ValueNotifier<int>(0);

  static void refresh() {
    notifier.value += 1;
  }
}

class NotificationBellButton extends StatefulWidget {
  const NotificationBellButton({super.key});

  @override
  State<NotificationBellButton> createState() => _NotificationBellButtonState();
}

class _NotificationBellButtonState extends State<NotificationBellButton> {
  final _dbService = DatabaseService();
  bool? _refreshedHasUnread;
  int _refreshToken = 0;

  @override
  void initState() {
    super.initState();
    NotificationBellRefreshSignal.notifier.addListener(_handleRefreshSignal);
  }

  @override
  void dispose() {
    NotificationBellRefreshSignal.notifier.removeListener(_handleRefreshSignal);
    super.dispose();
  }

  void _handleRefreshSignal() {
    unawaited(_refreshUnreadState());
  }

  Future<void> _refreshUnreadState() async {
    if (!mounted) {
      return;
    }
    final auth = context.read<AuthProvider>();
    final uid = auth.currentUserId ?? '';
    final identityId = auth.activeIdentityId;
    final token = ++_refreshToken;
    if (uid.isEmpty) {
      setState(() => _refreshedHasUnread = false);
      return;
    }

    try {
      final notifications = await _dbService.getNotificationsOnce(
        uid,
        identityId: identityId,
      );
      if (!mounted || token != _refreshToken) {
        return;
      }
      setState(
        () => _refreshedHasUnread = notifications.any(
          (notification) => !notification.read,
        ),
      );
    } catch (_) {
      // Keep the realtime stream state if the manual refresh fails.
    }
  }

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthProvider>();
    final uid = auth.currentUserId ?? '';
    final identityId = auth.activeIdentityId;

    return StreamBuilder<List<NotificationModel>>(
      stream: uid.isEmpty
          ? null
          : _dbService.getNotifications(uid, identityId: identityId),
      builder: (context, snapshot) {
        final streamedHasUnread = snapshot.data?.any(
          (notification) => !notification.read,
        );
        final hasUnread = _refreshedHasUnread ?? streamedHasUnread ?? false;
        return Stack(
          clipBehavior: Clip.none,
          children: [
            IconButton(
              tooltip: '알림',
              onPressed: () async {
                await Navigator.of(context).push(
                  MaterialPageRoute(
                    builder: (_) => const NotificationsScreen(),
                  ),
                );
                unawaited(_refreshUnreadState());
              },
              style: IconButton.styleFrom(
                backgroundColor: AppTheme.surface,
                side: const BorderSide(color: AppTheme.surfaceEdge),
                fixedSize: const Size(38, 38),
              ),
              icon: const Icon(
                Icons.notifications_none_rounded,
                size: 20,
                color: AppTheme.textOnLight,
              ),
            ),
            if (hasUnread)
              Positioned(
                top: 7,
                right: 7,
                child: Container(
                  width: 7,
                  height: 7,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    color: AppTheme.pink,
                    border: Border.all(color: AppTheme.shell, width: 1.5),
                  ),
                ),
              ),
          ],
        );
      },
    );
  }
}
