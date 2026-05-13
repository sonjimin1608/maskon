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
  Set<String> _followingIds = {};
  String _currentUserId = '';
  bool _isLoading = false;
  bool _isRefreshing = false;
  int _postMutationVersion = 0;
  StreamSubscription? _feedSubscription;
  StreamSubscription? _followingSubscription;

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
      final postsFuture = _dbService.getFeedPostsPaginated(limit: 50);
      Set<String>? latestFollowingIds;

      if (userId.isNotEmpty) {
        try {
          latestFollowingIds = (await _dbService.getFollowing(userId).first)
              .toSet();
        } catch (error) {
          debugPrint('Following refresh filter error: $error');
          latestFollowingIds = <String>{};
        }
      }

      final posts = await postsFuture;
      if (userId != _currentUserId) {
        return;
      }

      _allPosts = posts;
      if (latestFollowingIds != null) {
        _followingIds = latestFollowingIds;
      }
      _applyFeedFilter();
    } finally {
      _isLoading = false;
      _isRefreshing = false;
      notifyListeners();
    }
  }

  Future<void> toggleLike(String postId, String userId) async {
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

    await _dbService.toggleLike(postId, userId);
  }

  Future<void> deletePost(PostModel post, String userId) async {
    await _dbService.deletePost(post.postId, userId);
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

    _followingIds = {..._followingIds}..remove(userId);
    _applyFeedFilter();
    notifyListeners();
    unawaited(refresh(currentUserId: _currentUserId, showLoading: false));
  }

  void _setCurrentUser(String? userId) {
    if (userId == null || userId == _currentUserId) {
      return;
    }

    _currentUserId = userId;
    _followingIds = {};
    _followingSubscription?.cancel();

    if (_currentUserId.isEmpty) {
      _applyFeedFilter();
      return;
    }

    _followingSubscription = _dbService
        .getFollowing(_currentUserId)
        .listen(
          (ids) {
            _followingIds = ids.toSet();
            _applyFeedFilter();
            notifyListeners();
          },
          onError: (error) {
            debugPrint('Following feed filter error: $error');
            _followingIds = {};
            _applyFeedFilter();
            notifyListeners();
          },
        );
  }

  void _applyFeedFilter() {
    if (_currentUserId.isEmpty) {
      _posts = [];
      return;
    }

    final visibleUserIds = {_currentUserId, ..._followingIds};
    _posts = _allPosts
        .where((post) => visibleUserIds.contains(post.userId))
        .toList();
  }

  @override
  void dispose() {
    _feedSubscription?.cancel();
    _followingSubscription?.cancel();
    super.dispose();
  }
}
