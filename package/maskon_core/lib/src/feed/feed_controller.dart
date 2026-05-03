import 'package:flutter/foundation.dart';

import 'feed_repository.dart';
import 'models/feed_page.dart';
import 'models/feed_query.dart';
import 'models/video_post.dart';

class FeedController extends ChangeNotifier {
  FeedController({required FeedRepository repository})
      : _repository = repository;

  final FeedRepository _repository;

  FeedQuery _query = const FeedQuery();
  final List<VideoPost> _posts = <VideoPost>[];
  String? _nextCursor;
  bool _hasMore = true;
  bool _isLoading = false;
  Object? _lastError;

  FeedQuery get query => _query;
  List<VideoPost> get posts => List.unmodifiable(_posts);
  bool get isLoading => _isLoading;
  bool get hasMore => _hasMore;
  Object? get lastError => _lastError;

  Future<void> setQuery(FeedQuery query) async {
    _query = query;
    _posts.clear();
    _nextCursor = null;
    _hasMore = true;
    notifyListeners();
    await loadMore();
  }

  Future<void> loadMore() async {
    if (_isLoading || !_hasMore) return;
    _isLoading = true;
    _lastError = null;
    notifyListeners();
    try {
      final page = await _repository.fetchPage(
        _query.copyWith(cursor: _nextCursor),
      );
      _posts.addAll(page.posts);
      _nextCursor = page.nextCursor;
      _hasMore = page.hasMore;
    } catch (e) {
      _lastError = e;
    } finally {
      _isLoading = false;
      notifyListeners();
    }
  }

  Future<void> refresh() async {
    _posts.clear();
    _nextCursor = null;
    _hasMore = true;
    notifyListeners();
    await loadMore();
  }

  Future<void> toggleLike({
    required String postId,
    required String identityId,
  }) async {
    final updated = await _repository.toggleLike(
      postId: postId,
      identityId: identityId,
    );
    final index = _posts.indexWhere((p) => p.postId == postId);
    if (index >= 0) {
      _posts[index] = updated;
      notifyListeners();
    }
  }

  Future<VideoPost> publish(VideoPost post) async {
    final created = await _repository.publish(post);
    _posts.insert(0, created);
    notifyListeners();
    return created;
  }
}

extension FeedPageDebug on FeedPage {
  String describe() => 'FeedPage(posts=${posts.length}, hasMore=$hasMore)';
}
