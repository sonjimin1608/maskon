import 'dart:async';
import 'package:flutter/material.dart';
import '../models/post_model.dart';
import '../services/database_service.dart';

class FeedProvider extends ChangeNotifier {
  final DatabaseService _dbService = DatabaseService();

  List<PostModel> _posts = [];
  bool _isLoading = false;
  StreamSubscription? _feedSubscription;

  List<PostModel> get posts => _posts;
  bool get isLoading => _isLoading;

  void startListening() {
    _isLoading = true;
    notifyListeners();

    _feedSubscription?.cancel();
    _feedSubscription = _dbService.getFeedPosts(limit: 50).listen(
      (posts) {
        _posts = posts;
        _isLoading = false;
        notifyListeners();
      },
      onError: (error) {
        debugPrint('Feed error: $error');
        _isLoading = false;
        notifyListeners();
      },
    );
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
      notifyListeners();
    }

    await _dbService.toggleLike(postId, userId);
  }

  @override
  void dispose() {
    _feedSubscription?.cancel();
    super.dispose();
  }
}
