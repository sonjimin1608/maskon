import '../services/supabase_serialization.dart';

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

  factory CommentModel.fromRow(Map<String, dynamic> row) {
    return CommentModel(
      commentId: parseSupabaseString(row['comment_id'] ?? row['commentId']),
      userId: parseSupabaseString(row['user_id'] ?? row['userId']),
      username: parseSupabaseString(row['username']),
      userProfileUrl: parseSupabaseString(
        row['user_profile_url'] ?? row['userProfileUrl'],
      ),
      text: parseSupabaseString(row['text']),
      likes: parseSupabaseStringList(row['likes']),
      createdAt: parseSupabaseDateTime(row['created_at'] ?? row['createdAt']),
    );
  }

  Map<String, dynamic> toRow() {
    return {
      'comment_id': commentId,
      'user_id': userId,
      'username': username,
      'user_profile_url': userProfileUrl,
      'text': text,
      'likes': likes,
      'created_at': createdAt.toIso8601String(),
    };
  }
}
