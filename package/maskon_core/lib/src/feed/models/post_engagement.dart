import 'package:meta/meta.dart';

@immutable
class PostEngagement {
  const PostEngagement({
    this.likeCount = 0,
    this.commentCount = 0,
    this.viewCount = 0,
    this.likedByCurrentUser = false,
  });

  final int likeCount;
  final int commentCount;
  final int viewCount;
  final bool likedByCurrentUser;

  PostEngagement copyWith({
    int? likeCount,
    int? commentCount,
    int? viewCount,
    bool? likedByCurrentUser,
  }) {
    return PostEngagement(
      likeCount: likeCount ?? this.likeCount,
      commentCount: commentCount ?? this.commentCount,
      viewCount: viewCount ?? this.viewCount,
      likedByCurrentUser: likedByCurrentUser ?? this.likedByCurrentUser,
    );
  }
}
