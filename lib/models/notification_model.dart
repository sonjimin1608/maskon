import 'package:cloud_firestore/cloud_firestore.dart';

enum NotificationType { like, comment, follow }

class NotificationModel {
  final String notificationId;
  final NotificationType type;
  final String fromUserId;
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
    required this.fromUserId,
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

  factory NotificationModel.fromFirestore(DocumentSnapshot doc) {
    final data = doc.data() as Map<String, dynamic>;
    return NotificationModel(
      notificationId: data['notificationId'] ?? doc.id,
      type: NotificationType.values.firstWhere(
        (e) => e.name == data['type'],
        orElse: () => NotificationType.like,
      ),
      fromUserId: data['fromUserId'] ?? '',
      fromUsername: data['fromUsername'] ?? '',
      fromUserProfileUrl: data['fromUserProfileUrl'] ?? '',
      postId: data['postId'],
      postImageUrl: data['postImageUrl'],
      commentText: data['commentText'],
      read: data['read'] ?? false,
      createdAt: (data['createdAt'] as Timestamp?)?.toDate() ?? DateTime.now(),
    );
  }

  Map<String, dynamic> toFirestore() {
    return {
      'notificationId': notificationId,
      'type': type.name,
      'fromUserId': fromUserId,
      'fromUsername': fromUsername,
      'fromUserProfileUrl': fromUserProfileUrl,
      'postId': postId,
      'postImageUrl': postImageUrl,
      'commentText': commentText,
      'read': read,
      'createdAt': Timestamp.fromDate(createdAt),
    };
  }
}
