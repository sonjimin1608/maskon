import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'package:timeago/timeago.dart' as timeago;
import '../../config/theme.dart';
import '../../models/notification_model.dart';
import '../../providers/auth_provider.dart';
import '../../services/database_service.dart';
import '../../widgets/user_avatar.dart';
import '../profile/profile_screen.dart';

class NotificationsScreen extends StatelessWidget {
  const NotificationsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final uid = context.read<AuthProvider>().currentUserId ?? '';
    final dbService = DatabaseService();

    return Scaffold(
      appBar: AppBar(title: const Text('알림', style: TextStyle(fontSize: 22, fontWeight: FontWeight.w700))),
      body: StreamBuilder<List<NotificationModel>>(
        stream: dbService.getNotifications(uid),
        builder: (context, snapshot) {
          if (snapshot.connectionState == ConnectionState.waiting) {
            return const Center(child: CircularProgressIndicator(color: AppTheme.primaryPurple));
          }
          final notifications = snapshot.data ?? [];
          if (notifications.isEmpty) {
            return Center(child: Column(mainAxisSize: MainAxisSize.min, children: [
              ShaderMask(shaderCallback: (b) => AppTheme.storyGradient.createShader(b),
                child: const Icon(Icons.notifications_none, size: 80, color: Colors.white)),
              const SizedBox(height: 16),
              const Text('알림이 없습니다', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
              const SizedBox(height: 8),
              Text('활동이 있으면 여기에 표시됩니다', style: TextStyle(color: AppTheme.darkTextSecondary)),
            ]));
          }
          return ListView.builder(
            itemCount: notifications.length,
            itemBuilder: (context, i) {
              final n = notifications[i];
              return Container(
                color: n.read ? Colors.transparent : AppTheme.primaryPurple.withValues(alpha: 0.05),
                child: ListTile(
                  leading: GestureDetector(
                    onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => ProfileScreen(userId: n.fromUserId))),
                    child: UserAvatar(imageUrl: n.fromUserProfileUrl, radius: 22),
                  ),
                  title: RichText(text: TextSpan(style: DefaultTextStyle.of(context).style.copyWith(fontSize: 14), children: [
                    TextSpan(text: n.fromUsername, style: const TextStyle(fontWeight: FontWeight.w600)),
                    TextSpan(text: n.message),
                  ])),
                  subtitle: Text(timeago.format(n.createdAt, locale: 'ko'),
                    style: TextStyle(fontSize: 12, color: AppTheme.darkTextTertiary)),
                  trailing: _buildIcon(n.type),
                  onTap: () {
                    if (!n.read) dbService.markNotificationRead(uid, n.notificationId);
                  },
                ),
              );
            },
          );
        },
      ),
    );
  }

  Widget _buildIcon(NotificationType type) {
    switch (type) {
      case NotificationType.like:
        return const Icon(Icons.favorite, color: AppTheme.heartRed, size: 18);
      case NotificationType.comment:
        return const Icon(Icons.chat_bubble, color: AppTheme.primaryPurple, size: 18);
      case NotificationType.follow:
        return const Icon(Icons.person_add, color: AppTheme.accentOrange, size: 18);
    }
  }
}
