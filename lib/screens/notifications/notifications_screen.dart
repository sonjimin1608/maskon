import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../config/theme.dart';
import '../../models/notification_model.dart';
import '../../providers/auth_provider.dart';
import '../../services/database_service.dart';
import '../../services/korean_time.dart';
import '../../widgets/user_avatar.dart';
import '../profile/identity_profile_screen.dart';
import '../profile/profile_screen.dart';

class NotificationsScreen extends StatelessWidget {
  const NotificationsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final uid = context.read<AuthProvider>().currentUserId ?? '';
    final identityId = context.watch<AuthProvider>().activeIdentityId;
    final dbService = DatabaseService();

    return Scaffold(
      appBar: AppBar(
        title: const Text(
          '알림',
          style: TextStyle(fontSize: 22, fontWeight: FontWeight.w700),
        ),
      ),
      body: StreamBuilder<List<NotificationModel>>(
        stream: dbService.getNotifications(uid, identityId: identityId),
        builder: (context, snapshot) {
          if (snapshot.connectionState == ConnectionState.waiting) {
            return const Center(
              child: CircularProgressIndicator(color: AppTheme.primaryPurple),
            );
          }
          final notifications = snapshot.data ?? [];
          _markVisibleNotificationsRead(dbService, uid, notifications);
          if (notifications.isEmpty) {
            return Center(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  ShaderMask(
                    shaderCallback: (b) =>
                        AppTheme.storyGradient.createShader(b),
                    child: const Icon(
                      Icons.notifications_none,
                      size: 80,
                      color: Colors.white,
                    ),
                  ),
                  const SizedBox(height: 16),
                  const Text(
                    '알림이 없습니다',
                    style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600),
                  ),
                  const SizedBox(height: 8),
                  Text(
                    '활동이 있으면 여기에 표시됩니다',
                    style: TextStyle(color: AppTheme.darkTextSecondary),
                  ),
                ],
              ),
            );
          }
          return ListView.builder(
            itemCount: notifications.length,
            itemBuilder: (context, i) {
              final n = notifications[i];
              return Container(
                color: n.read
                    ? Colors.transparent
                    : AppTheme.primaryPurple.withValues(alpha: 0.05),
                child: ListTile(
                  leading: UserAvatar(
                    imageUrl: n.fromUserProfileUrl,
                    radius: 22,
                    onTap: () => _openProfile(context, dbService, uid, n),
                  ),
                  title: RichText(
                    text: TextSpan(
                      style: DefaultTextStyle.of(
                        context,
                      ).style.copyWith(fontSize: 14),
                      children: [
                        TextSpan(
                          text: _actorName(n),
                          style: const TextStyle(fontWeight: FontWeight.w600),
                        ),
                        TextSpan(
                          text: n.type == NotificationType.follow
                              ? '님이 팔로우했습니다.'
                              : n.message,
                        ),
                      ],
                    ),
                  ),
                  subtitle: Text(
                    formatKoreanTimeAgo(n.createdAt),
                    style: TextStyle(
                      fontSize: 12,
                      color: AppTheme.darkTextTertiary,
                    ),
                  ),
                  trailing: _buildTrailing(
                    context,
                    dbService,
                    uid,
                    identityId,
                    n,
                  ),
                  onTap: () => _markRead(dbService, uid, n),
                ),
              );
            },
          );
        },
      ),
    );
  }

  Widget _buildTrailing(
    BuildContext context,
    DatabaseService dbService,
    String uid,
    String? identityId,
    NotificationModel n,
  ) {
    final iconButton = IconButton(
      tooltip: '프로필 보기',
      onPressed: () => _openProfile(context, dbService, uid, n),
      icon: _buildIcon(n.type),
      padding: EdgeInsets.zero,
      constraints: const BoxConstraints.tightFor(width: 36, height: 36),
    );
    if (n.type != NotificationType.follow) return iconButton;
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        iconButton,
        const SizedBox(width: 8),
        _FollowBackButton(
          key: ValueKey('follow-back-${n.notificationId}-${n.fromUserId}'),
          dbService: dbService,
          currentUserId: uid,
          currentIdentityId: identityId,
          targetUserId: n.fromUserId,
          targetIdentityId: n.fromIdentityId,
        ),
      ],
    );
  }

  void _openProfile(
    BuildContext context,
    DatabaseService dbService,
    String uid,
    NotificationModel n,
  ) {
    _markRead(dbService, uid, n);
    Navigator.push(
      context,
      MaterialPageRoute(
        builder: (_) => n.fromIdentityId != null && n.fromIdentityId!.isNotEmpty
            ? IdentityProfileScreen(
                identityId: n.fromIdentityId!,
                ownerUserId: n.fromUserId,
                fallbackHandle: _actorName(n),
              )
            : ProfileScreen(userId: n.fromUserId),
      ),
    );
  }

  void _markRead(DatabaseService dbService, String uid, NotificationModel n) {
    if (uid.isNotEmpty && !n.read) {
      dbService.markNotificationRead(uid, n.notificationId);
    }
  }

  void _markVisibleNotificationsRead(
    DatabaseService dbService,
    String uid,
    List<NotificationModel> notifications,
  ) {
    if (uid.isEmpty) {
      return;
    }
    for (final notification in notifications) {
      if (!notification.read) {
        unawaited(
          dbService.markNotificationRead(uid, notification.notificationId),
        );
      }
    }
  }

  String _actorName(NotificationModel n) {
    final username = n.fromIdentityHandle.trim().isNotEmpty
        ? n.fromIdentityHandle.trim()
        : n.fromUsername.trim();
    return username.isNotEmpty ? username : n.fromUserId;
  }

  Widget _buildIcon(NotificationType type) {
    switch (type) {
      case NotificationType.like:
        return const Icon(Icons.favorite, color: AppTheme.heartRed, size: 18);
      case NotificationType.comment:
        return const Icon(
          Icons.chat_bubble,
          color: AppTheme.primaryPurple,
          size: 18,
        );
      case NotificationType.follow:
        return const Icon(
          Icons.person_add,
          color: AppTheme.accentOrange,
          size: 18,
        );
    }
  }
}

class _FollowBackButton extends StatefulWidget {
  const _FollowBackButton({
    super.key,
    required this.dbService,
    required this.currentUserId,
    required this.currentIdentityId,
    required this.targetUserId,
    required this.targetIdentityId,
  });

  final DatabaseService dbService;
  final String currentUserId;
  final String? currentIdentityId;
  final String targetUserId;
  final String? targetIdentityId;

  @override
  State<_FollowBackButton> createState() => _FollowBackButtonState();
}

class _FollowBackButtonState extends State<_FollowBackButton> {
  late Future<bool> _isFollowingFuture;
  bool _busy = false;

  bool get _canFollow =>
      widget.currentUserId.isNotEmpty &&
      widget.targetUserId.isNotEmpty &&
      widget.currentUserId != widget.targetUserId;

  @override
  void initState() {
    super.initState();
    _isFollowingFuture = _loadFollowing();
  }

  Future<bool> _loadFollowing() {
    if (!_canFollow) return Future.value(true);
    return widget.dbService.isFollowing(
      widget.currentUserId,
      widget.targetUserId,
      followerIdentityId: widget.currentIdentityId,
      targetIdentityId: widget.targetIdentityId,
    );
  }

  Future<void> _followBack() async {
    if (!_canFollow || _busy) return;
    setState(() => _busy = true);
    try {
      await widget.dbService.followUser(
        widget.currentUserId,
        widget.targetUserId,
        followerIdentityId: widget.currentIdentityId,
        targetIdentityId: widget.targetIdentityId,
      );
      if (mounted) setState(() => _isFollowingFuture = Future.value(true));
    } catch (e) {
      try {
        final isFollowing = await _hasPersistedFollowAfterError();
        if (isFollowing) {
          if (mounted) setState(() => _isFollowingFuture = Future.value(true));
          return;
        }
      } catch (_) {
        // Keep the original follow error for the user-facing message.
      }
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text('맞팔로우하지 못했습니다: $e')));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<bool> _hasPersistedFollowAfterError() async {
    if (await _loadFollowing()) {
      return true;
    }

    final targetIdentityId = widget.targetIdentityId?.trim();
    if (targetIdentityId != null && targetIdentityId.isNotEmpty) {
      final followsIdentity = await widget.dbService.isFollowingAnyIdentity(
        widget.currentUserId,
        widget.targetUserId,
        targetIdentityId,
      );
      if (followsIdentity) {
        return true;
      }

      return widget.dbService.isFollowing(
        widget.currentUserId,
        widget.targetUserId,
      );
    }

    return false;
  }

  @override
  Widget build(BuildContext context) {
    if (!_canFollow) return const SizedBox.shrink();
    return FutureBuilder<bool>(
      future: _isFollowingFuture,
      builder: (context, snapshot) {
        final isFollowing = snapshot.data == true;
        final loading =
            snapshot.connectionState != ConnectionState.done || _busy;
        if (isFollowing) {
          return SizedBox(
            width: 82,
            height: 34,
            child: OutlinedButton(
              onPressed: null,
              style: OutlinedButton.styleFrom(
                padding: EdgeInsets.zero,
                side: BorderSide(
                  color: AppTheme.primaryPurple.withValues(alpha: 0.35),
                ),
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(18),
                ),
              ),
              child: const Text('팔로잉'),
            ),
          );
        }
        return SizedBox(
          width: 92,
          height: 34,
          child: DecoratedBox(
            decoration: BoxDecoration(
              gradient: AppTheme.storyGradient,
              borderRadius: BorderRadius.circular(18),
            ),
            child: ElevatedButton(
              onPressed: loading ? null : _followBack,
              style: ElevatedButton.styleFrom(
                backgroundColor: Colors.transparent,
                disabledBackgroundColor: Colors.transparent,
                shadowColor: Colors.transparent,
                elevation: 0,
                padding: EdgeInsets.zero,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(18),
                ),
              ),
              child: loading
                  ? const SizedBox(
                      width: 16,
                      height: 16,
                      child: CircularProgressIndicator(
                        strokeWidth: 2,
                        color: Colors.white,
                      ),
                    )
                  : const Text(
                      '맞팔로우',
                      style: TextStyle(
                        color: Colors.white,
                        fontSize: 13,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
            ),
          ),
        );
      },
    );
  }
}
