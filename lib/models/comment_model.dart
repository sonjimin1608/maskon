import 'package:cloud_firestore/cloud_firestore.dart';

class CommentModel {
  final String commentId;
  final String userId;
  final String username;
  final String userProfileUrl;
  final String text;
  final List<String> likes;
  final DateTime createdAt;

  const CommentModel({
    required this.commentId,
    required this.userId,
    required this.username,
    this.userProfileUrl = '',
    required this.text,
    this.likes = const [],
    required this.createdAt,
  });

  factory CommentModel.fromFirestore(DocumentSnapshot doc) {
    final data = doc.data() as Map<String, dynamic>;
    return CommentModel(
      commentId: data['commentId'] ?? doc.id,
      userId: data['userId'] ?? '',
      username: data['username'] ?? '',
      userProfileUrl: data['userProfileUrl'] ?? '',
      text: data['text'] ?? '',
      likes: List<String>.from(data['likes'] ?? []),
      createdAt: (data['createdAt'] as Timestamp?)?.toDate() ?? DateTime.now(),
    );
  }

  Map<String, dynamic> toFirestore() {
    return {
      'commentId': commentId,
      'userId': userId,
      'username': username,
      'userProfileUrl': userProfileUrl,
      'text': text,
      'likes': likes,
      'createdAt': Timestamp.fromDate(createdAt),
    };
  }
}
