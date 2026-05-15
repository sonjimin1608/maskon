import '../services/supabase_serialization.dart';

class CommentModel {
  final String commentId;
  final String userId;
  final String? authorIdentityId;
  final String authorHandle;
  final String username;
  final String userProfileUrl;
  final String text;
  final List<String> likes;
  final DateTime createdAt;

  const CommentModel({
    required this.commentId,
    required this.userId,
    this.authorIdentityId,
    this.authorHandle = '',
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
      authorIdentityId: _emptyToNull(
        parseSupabaseString(
          row['author_identity_id'] ?? row['authorIdentityId'],
        ),
      ),
      authorHandle: _normalizeHandle(
        parseSupabaseString(row['author_handle'] ?? row['authorHandle']),
      ),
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
      if (authorIdentityId != null && authorIdentityId!.isNotEmpty)
        'author_identity_id': authorIdentityId,
      if (authorHandle.isNotEmpty)
        'author_handle': _normalizeHandle(authorHandle),
      'username': username,
      'user_profile_url': userProfileUrl,
      'text': text,
      'likes': likes,
      'created_at': createdAt.toIso8601String(),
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
