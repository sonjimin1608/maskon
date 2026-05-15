import '../services/supabase_serialization.dart';

enum NotificationType { like, comment, follow }

class NotificationModel {
  final String notificationId;
  final NotificationType type;
  final String? userIdentityId;
  final String fromUserId;
  final String? fromIdentityId;
  final String fromIdentityHandle;
  final String fromUsername;
  final String fromUserProfileUrl;
  final String? postId;
  final String? postImageUrl;
  final String? commentText;
  final bool read;
  final DateTime createdAt;

  const NotificationModel({
    required this.notificationId,
    required this.type,
    this.userIdentityId,
    required this.fromUserId,
    this.fromIdentityId,
    this.fromIdentityHandle = '',
    required this.fromUsername,
    this.fromUserProfileUrl = '',
    this.postId,
    this.postImageUrl,
    this.commentText,
    this.read = false,
    required this.createdAt,
  });

  String get message {
    switch (type) {
      case NotificationType.like:
        return '님이 회원님의 게시물을 좋아합니다.';
      case NotificationType.comment:
        return '님이 댓글을 남겼습니다: ${commentText ?? ""}';
      case NotificationType.follow:
        return '님이 회원님을 팔로우하기 시작했습니다.';
    }
  }

  factory NotificationModel.fromRow(Map<String, dynamic> row) {
    return NotificationModel(
      notificationId: parseSupabaseString(
        row['notification_id'] ?? row['notificationId'],
      ),
      type: NotificationType.values.firstWhere(
        (value) => value.name == parseSupabaseString(row['type']),
        orElse: () => NotificationType.like,
      ),
      userIdentityId: _emptyToNull(
        parseSupabaseString(row['user_identity_id'] ?? row['userIdentityId']),
      ),
      fromUserId: parseSupabaseString(row['from_user_id'] ?? row['fromUserId']),
      fromIdentityId: _emptyToNull(
        parseSupabaseString(row['from_identity_id'] ?? row['fromIdentityId']),
      ),
      fromIdentityHandle: _normalizeHandle(
        parseSupabaseString(
          row['from_identity_handle'] ?? row['fromIdentityHandle'],
        ),
      ),
      fromUsername: parseSupabaseString(
        row['from_username'] ?? row['fromUsername'],
      ),
      fromUserProfileUrl: parseSupabaseString(
        row['from_user_profile_url'] ?? row['fromUserProfileUrl'],
      ),
      postId: row['post_id']?.toString() ?? row['postId']?.toString(),
      postImageUrl:
          row['post_image_url']?.toString() ?? row['postImageUrl']?.toString(),
      commentText:
          row['comment_text']?.toString() ?? row['commentText']?.toString(),
      read: parseSupabaseBool(row['read']),
      createdAt: parseSupabaseDateTime(row['created_at'] ?? row['createdAt']),
    );
  }

  Map<String, dynamic> toRow() {
    return {
      'notification_id': notificationId,
      'type': type.name,
      if (userIdentityId != null && userIdentityId!.isNotEmpty)
        'user_identity_id': userIdentityId,
      'from_user_id': fromUserId,
      if (fromIdentityId != null && fromIdentityId!.isNotEmpty)
        'from_identity_id': fromIdentityId,
      if (fromIdentityHandle.isNotEmpty)
        'from_identity_handle': _normalizeHandle(fromIdentityHandle),
      'from_username': fromUsername,
      'from_user_profile_url': fromUserProfileUrl,
      'post_id': postId,
      'post_image_url': postImageUrl,
      'comment_text': commentText,
      'read': read,
      'created_at': createdAt.toUtc().toIso8601String(),
    };
  }
}

String _normalizeHandle(String value) {
  final trimmed = value.trim();
  if (trimmed.isEmpty) {
    return '';
  }
  return trimmed.startsWith('@') ? trimmed : '@$trimmed';
}

String? _emptyToNull(String value) {
  final trimmed = value.trim();
  return trimmed.isEmpty ? null : trimmed;
}
