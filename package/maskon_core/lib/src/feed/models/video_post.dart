import 'package:meta/meta.dart';

import 'post_engagement.dart';

@immutable
class VideoPost {
  const VideoPost({
    required this.postId,
    required this.authorIdentityId,
    required this.authorHandle,
    required this.maskAssetId,
    required this.videoUrl,
    required this.thumbnailUrl,
    required this.duration,
    required this.caption,
    required this.createdAt,
    required this.engagement,
    this.archetypeFamily,
  });

  final String postId;
  final String authorIdentityId;
  final String authorHandle;
  final String maskAssetId;
  final String videoUrl;
  final String thumbnailUrl;
  final Duration duration;
  final String caption;
  final DateTime createdAt;
  final PostEngagement engagement;
  final String? archetypeFamily;

  VideoPost copyWith({
    PostEngagement? engagement,
  }) {
    return VideoPost(
      postId: postId,
      authorIdentityId: authorIdentityId,
      authorHandle: authorHandle,
      maskAssetId: maskAssetId,
      videoUrl: videoUrl,
      thumbnailUrl: thumbnailUrl,
      duration: duration,
      caption: caption,
      createdAt: createdAt,
      engagement: engagement ?? this.engagement,
      archetypeFamily: archetypeFamily,
    );
  }
}
