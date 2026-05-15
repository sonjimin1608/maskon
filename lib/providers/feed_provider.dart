import 'dart:async';
import 'package:flutter/material.dart';
import '../models/post_model.dart';
import '../services/database_service.dart';
import '../services/storage_service.dart';

class FeedProvider extends ChangeNotifier {
  final DatabaseService _dbService = DatabaseService();
  final StorageService _storageService = StorageService();

  List<PostModel> _allPosts = [];
  List<PostModel> _posts = [];
  String _currentUserId = '';
  bool _isLoading = false;
  bool _isRefreshing = false;
  int _postMutationVersion = 0;
  StreamSubscription? _feedSubscription;

  List<PostModel> get posts => _posts;
  bool get isLoading => _isLoading;
  bool get isRefreshing => _isRefreshing;
  int get postMutationVersion => _postMutationVersion;

  void startListening({String? currentUserId}) {
    _setCurrentUser(currentUserId);
    _isLoading = _posts.isEmpty;
    notifyListeners();

    _feedSubscription?.cancel();
    _feedSubscription = _dbService
        .getFeedPosts(limit: 50)
        .listen(
          (posts) {
            _allPosts = posts;
            _applyFeedFilter();
            _isLoading = false;
            notifyListeners();
          },
          onError: (error) {
            debugPrint('Feed error: $error');
            _isLoading = false;
            notifyListeners();
          },
        );

    unawaited(
      refresh(currentUserId: currentUserId, showLoading: _posts.isEmpty),
    );
  }

  Future<void> refresh({
    String? currentUserId,
    bool showLoading = false,
  }) async {
    _setCurrentUser(currentUserId);
    final userId = _currentUserId;
    if (showLoading) {
      _isLoading = true;
    }
    _isRefreshing = true;
    notifyListeners();

    try {
      final posts = await _dbService.getFeedPostsPaginated(limit: 50);
      if (userId != _currentUserId) {
        return;
      }

      _allPosts = posts;
      _applyFeedFilter();
    } finally {
      _isLoading = false;
      _isRefreshing = false;
      notifyListeners();
    }
  }

  Future<void> toggleLike(
    String postId,
    String userId, {
    String? actorIdentityId,
  }) async {
    // Optimistic update
    final index = _posts.indexWhere((p) => p.postId == postId);
    if (index != -1) {
      final post = _posts[index];
      final isCurrentlyLiked = post.isLikedBy(userId);
      final newLikes = List<String>.from(post.likes);

      if (isCurrentlyLiked) {
        newLikes.remove(userId);
      } else {
        newLikes.add(userId);
      }

      _posts[index] = post.copyWith(
        likes: newLikes,
        likeCount: isCurrentlyLiked ? post.likeCount - 1 : post.likeCount + 1,
      );
      final rawIndex = _allPosts.indexWhere((p) => p.postId == postId);
      if (rawIndex != -1) {
        _allPosts[rawIndex] = _posts[index];
      }
      notifyListeners();
    }

    await _dbService.toggleLike(
      postId,
      userId,
      actorIdentityId: actorIdentityId,
    );
  }

  Future<void> deletePost(PostModel post, String userId) async {
    final deleted = await _dbService.deletePost(post.postId, userId);
    if (!deleted) {
      throw StateError('Post delete did not remove a row.');
    }
    _allPosts = _allPosts.where((p) => p.postId != post.postId).toList();
    _posts = _posts.where((p) => p.postId != post.postId).toList();
    _postMutationVersion += 1;
    notifyListeners();
    unawaited(_storageService.deleteImage(post.imageUrl));
    if (post.thumbnailUrl.isNotEmpty) {
      unawaited(_storageService.deleteImage(post.thumbnailUrl));
    }
    unawaited(refresh(currentUserId: userId, showLoading: false));
  }

  Future<void> reportPost(PostModel post, String reporterId) async {
    await _dbService.reportPost(postId: post.postId, reporterId: reporterId);
  }

  void excludeUnfollowedUser(String userId) {
    if (userId.isEmpty || userId == _currentUserId) {
      return;
    }

    unawaited(refresh(currentUserId: _currentUserId, showLoading: false));
  }

  void _setCurrentUser(String? userId) {
    if (userId == null || userId == _currentUserId) {
      return;
    }

    _currentUserId = userId;
    _applyFeedFilter();
  }

  void _applyFeedFilter() {
    _posts = List<PostModel>.from(_allPosts);
  }

  @override
  void dispose() {
    _feedSubscription?.cancel();
    super.dispose();
  }
}
