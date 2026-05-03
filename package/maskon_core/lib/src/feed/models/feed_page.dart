import 'package:meta/meta.dart';

import 'video_post.dart';

@immutable
class FeedPage {
  const FeedPage({
    required this.posts,
    required this.nextCursor,
    required this.hasMore,
  });

  final List<VideoPost> posts;
  final String? nextCursor;
  final bool hasMore;

  static const FeedPage empty = FeedPage(
    posts: <VideoPost>[],
    nextCursor: null,
    hasMore: false,
  );
}
