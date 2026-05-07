import '../services/supabase_serialization.dart';

class PostModel {
  final String postId;
  final String userId;
  final String username;
  final String userProfileUrl;
  final String imageUrl;
  final String caption;
  final List<String> likes;
  final int likeCount;
  final int commentCount;
  final DateTime createdAt;
  final String? location;

  const PostModel({
    required this.postId,
    required this.userId,
    required this.username,
    this.userProfileUrl = '',
    required this.imageUrl,
    this.caption = '',
    this.likes = const [],
    this.likeCount = 0,
    this.commentCount = 0,
    required this.createdAt,
    this.location,
  });

  bool isLikedBy(String uid) => likes.contains(uid);

  factory PostModel.fromRow(Map<String, dynamic> row) {
    final likes = parseSupabaseStringList(row['likes']);
    return PostModel(
      postId: parseSupabaseString(row['post_id'] ?? row['postId']),
      userId: parseSupabaseString(row['user_id'] ?? row['userId']),
      username: parseSupabaseString(row['username']),
      userProfileUrl: parseSupabaseString(
        row['user_profile_url'] ?? row['userProfileUrl'],
      ),
      imageUrl: parseSupabaseString(row['image_url'] ?? row['imageUrl']),
      caption: parseSupabaseString(row['caption']),
      likes: likes,
      likeCount: parseSupabaseInt(
        row['like_count'] ?? row['likeCount'],
        fallback: likes.length,
      ),
      commentCount: parseSupabaseInt(
        row['comment_count'] ?? row['commentCount'],
      ),
      createdAt: parseSupabaseDateTime(row['created_at'] ?? row['createdAt']),
      location: row['location']?.toString(),
    );
  }

  Map<String, dynamic> toRow() {
    return {
      'post_id': postId,
      'user_id': userId,
      'username': username,
      'user_profile_url': userProfileUrl,
      'image_url': imageUrl,
      'caption': caption,
      'likes': likes,
      'like_count': likeCount,
      'comment_count': commentCount,
      'created_at': createdAt.toIso8601String(),
      'location': location,
    };
  }

  PostModel copyWith({
    String? postId,
    String? userId,
    String? username,
    String? userProfileUrl,
    String? imageUrl,
    String? caption,
    List<String>? likes,
    int? likeCount,
    int? commentCount,
    DateTime? createdAt,
    String? location,
  }) {
    return PostModel(
      postId: postId ?? this.postId,
      userId: userId ?? this.userId,
      username: username ?? this.username,
      userProfileUrl: userProfileUrl ?? this.userProfileUrl,
      imageUrl: imageUrl ?? this.imageUrl,
      caption: caption ?? this.caption,
      likes: likes ?? this.likes,
      likeCount: likeCount ?? this.likeCount,
      commentCount: commentCount ?? this.commentCount,
      createdAt: createdAt ?? this.createdAt,
      location: location ?? this.location,
    );
  }
}
