import 'package:cloud_firestore/cloud_firestore.dart';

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

  factory PostModel.fromFirestore(DocumentSnapshot doc) {
    final data = doc.data() as Map<String, dynamic>;
    return PostModel(
      postId: data['postId'] ?? doc.id,
      userId: data['userId'] ?? '',
      username: data['username'] ?? '',
      userProfileUrl: data['userProfileUrl'] ?? '',
      imageUrl: data['imageUrl'] ?? '',
      caption: data['caption'] ?? '',
      likes: List<String>.from(data['likes'] ?? []),
      likeCount: data['likeCount'] ?? 0,
      commentCount: data['commentCount'] ?? 0,
      createdAt: (data['createdAt'] as Timestamp?)?.toDate() ?? DateTime.now(),
      location: data['location'],
    );
  }

  Map<String, dynamic> toFirestore() {
    return {
      'postId': postId,
      'userId': userId,
      'username': username,
      'userProfileUrl': userProfileUrl,
      'imageUrl': imageUrl,
      'caption': caption,
      'likes': likes,
      'likeCount': likeCount,
      'commentCount': commentCount,
      'createdAt': Timestamp.fromDate(createdAt),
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
