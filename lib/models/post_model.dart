import '../services/supabase_serialization.dart';

enum PostMediaType {
  image,
  video;

  static PostMediaType fromValue(String value, {String? fallbackUrl}) {
    final normalized = value.trim().toLowerCase();
    if (normalized == 'video') {
      return PostMediaType.video;
    }
    if (normalized == 'image') {
      return PostMediaType.image;
    }
    return inferFromUrl(fallbackUrl ?? '');
  }

  static PostMediaType inferFromUrl(String url) {
    final path = Uri.tryParse(url)?.path.toLowerCase() ?? url.toLowerCase();
    if (path.endsWith('.mp4') ||
        path.endsWith('.mov') ||
        path.endsWith('.m4v') ||
        path.endsWith('.webm')) {
      return PostMediaType.video;
    }
    return PostMediaType.image;
  }

  String get rowValue => name;
}

class PostModel {
  final String postId;
  final String userId;
  final String username;
  final String userProfileUrl;
  final String imageUrl;
  final String thumbnailUrl;
  final PostMediaType mediaType;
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
    this.thumbnailUrl = '',
    this.mediaType = PostMediaType.image,
    this.caption = '',
    this.likes = const [],
    this.likeCount = 0,
    this.commentCount = 0,
    required this.createdAt,
    this.location,
  });

  bool isLikedBy(String uid) => likes.contains(uid);
  bool get isVideo => mediaType == PostMediaType.video;

  factory PostModel.fromRow(Map<String, dynamic> row) {
    final likes = parseSupabaseStringList(row['likes']);
    final imageUrl = parseSupabaseString(row['image_url'] ?? row['imageUrl']);
    return PostModel(
      postId: parseSupabaseString(row['post_id'] ?? row['postId']),
      userId: parseSupabaseString(row['user_id'] ?? row['userId']),
      username: parseSupabaseString(row['username']),
      userProfileUrl: parseSupabaseString(
        row['user_profile_url'] ?? row['userProfileUrl'],
      ),
      imageUrl: imageUrl,
      thumbnailUrl: parseSupabaseString(
        row['post_thumbnail_url'] ??
            row['thumbnail_url'] ??
            row['thumbnailUrl'],
      ),
      mediaType: PostMediaType.fromValue(
        parseSupabaseString(row['media_type'] ?? row['mediaType']),
        fallbackUrl: imageUrl,
      ),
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
      'post_thumbnail_url': thumbnailUrl,
      'media_type': mediaType.rowValue,
      'caption': caption,
      'likes': likes,
      'like_count': likeCount,
      'comment_count': commentCount,
      'created_at': createdAt.toUtc().toIso8601String(),
      'location': location,
    };
  }

  PostModel copyWith({
    String? postId,
    String? userId,
    String? username,
    String? userProfileUrl,
    String? imageUrl,
    String? thumbnailUrl,
    PostMediaType? mediaType,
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
      thumbnailUrl: thumbnailUrl ?? this.thumbnailUrl,
      mediaType: mediaType ?? this.mediaType,
      caption: caption ?? this.caption,
      likes: likes ?? this.likes,
      likeCount: likeCount ?? this.likeCount,
      commentCount: commentCount ?? this.commentCount,
      createdAt: createdAt ?? this.createdAt,
      location: location ?? this.location,
    );
  }
}
