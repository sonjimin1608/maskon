import 'feed_repository.dart';
import 'models/comment.dart';
import 'models/feed_page.dart';
import 'models/feed_query.dart';
import 'models/video_post.dart';

/// 메모리 기반 [FeedRepository] 구현. Phase 0 §1.4 (DI 와이어링) 시점에
/// Supabase 구현이 아직 없는 상태에서 [FeedController] 가 동작하도록 한다.
///
/// §8.2 (`SupabaseFeedRepository` 등장) 시점에 이 클래스 + barrel export 는 삭제한다.
class InMemoryFeedRepository implements FeedRepository {
  InMemoryFeedRepository({
    List<VideoPost>? seedPosts,
    Map<String, List<Comment>>? seedComments,
  })  : _posts = <VideoPost>[...?seedPosts],
        _comments = <String, List<Comment>>{
          for (final entry in (seedComments ?? const <String, List<Comment>>{})
              .entries)
            entry.key: <Comment>[...entry.value],
        },
        _viewCounts = <String, int>{};

  final List<VideoPost> _posts;
  final Map<String, List<Comment>> _comments;
  final Map<String, int> _viewCounts;

  @override
  Future<FeedPage> fetchPage(FeedQuery query) async {
    final filtered = _posts
        .where((p) =>
            query.archetypeFamily == null ||
            p.archetypeFamily == query.archetypeFamily)
        .toList()
      ..sort((a, b) => b.createdAt.compareTo(a.createdAt));

    final start = _decodeCursor(query.cursor);
    final end = (start + query.pageSize).clamp(0, filtered.length);
    final slice = filtered.sublist(start, end);
    final hasMore = end < filtered.length;

    return FeedPage(
      posts: slice,
      nextCursor: hasMore ? end.toString() : null,
      hasMore: hasMore,
    );
  }

  @override
  Future<VideoPost> publish(VideoPost post) async {
    _posts.insert(0, post);
    return post;
  }

  @override
  Future<void> recordView(String postId) async {
    _viewCounts[postId] = (_viewCounts[postId] ?? 0) + 1;
    _replacePost(postId, (post) {
      return post.copyWith(
        engagement: post.engagement.copyWith(
          viewCount: _viewCounts[postId],
        ),
      );
    });
  }

  @override
  Future<VideoPost> toggleLike({
    required String postId,
    required String identityId,
  }) async {
    final updated = _replacePost(postId, (post) {
      final liked = !post.engagement.likedByCurrentUser;
      return post.copyWith(
        engagement: post.engagement.copyWith(
          likedByCurrentUser: liked,
          likeCount: post.engagement.likeCount + (liked ? 1 : -1),
        ),
      );
    });
    if (updated == null) {
      throw StateError('Post not found: $postId');
    }
    return updated;
  }

  @override
  Future<List<Comment>> listComments(String postId) async {
    return List<Comment>.unmodifiable(_comments[postId] ?? const <Comment>[]);
  }

  @override
  Future<Comment> postComment(Comment comment) async {
    final list = _comments.putIfAbsent(comment.postId, () => <Comment>[]);
    list.add(comment);
    _replacePost(comment.postId, (post) {
      return post.copyWith(
        engagement: post.engagement.copyWith(
          commentCount: post.engagement.commentCount + 1,
        ),
      );
    });
    return comment;
  }

  VideoPost? _replacePost(String postId, VideoPost Function(VideoPost) f) {
    final index = _posts.indexWhere((p) => p.postId == postId);
    if (index < 0) return null;
    final updated = f(_posts[index]);
    _posts[index] = updated;
    return updated;
  }

  int _decodeCursor(String? cursor) {
    if (cursor == null) return 0;
    return int.tryParse(cursor) ?? 0;
  }
}
