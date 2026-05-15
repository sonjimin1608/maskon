import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../config/theme.dart';
import '../models/notification_model.dart';
import '../providers/auth_provider.dart';
import '../screens/notifications/notifications_screen.dart';
import '../services/database_service.dart';

class NotificationBellButton extends StatelessWidget {
  const NotificationBellButton({super.key});

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthProvider>();
    final uid = auth.currentUserId ?? '';
    final identityId = auth.activeIdentityId;

    return StreamBuilder<List<NotificationModel>>(
      stream: uid.isEmpty
          ? null
          : DatabaseService().getNotifications(uid, identityId: identityId),
      builder: (context, snapshot) {
        final hasUnread =
            snapshot.data?.any((notification) => !notification.read) ?? false;
        return Stack(
          clipBehavior: Clip.none,
          children: [
            IconButton(
              tooltip: '알림',
              onPressed: () {
                Navigator.of(context).push(
                  MaterialPageRoute(
                    builder: (_) => const NotificationsScreen(),
                  ),
                );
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
