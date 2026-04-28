import 'dart:async';
import 'package:flutter/material.dart';
import '../models/user_model.dart';
import '../models/post_model.dart';
import '../services/database_service.dart';

class UserProvider extends ChangeNotifier {
  final DatabaseService _dbService = DatabaseService();

  UserModel? _profileUser;
  List<PostModel> _userPosts = [];
  bool _isFollowing = false;
  bool _isLoading = false;

  StreamSubscription? _postsSubscription;
  StreamSubscription? _userSubscription;

  UserModel? get profileUser => _profileUser;
  List<PostModel> get userPosts => _userPosts;
  bool get isFollowing => _isFollowing;
  bool get isLoading => _isLoading;

  Future<void> loadUserProfile(String userId, String currentUserId) async {
    _isLoading = true;
    notifyListeners();

    // Listen to user data
    _userSubscription?.cancel();
    _userSubscription = _dbService.getUserStream(userId).listen((user) {
      _profileUser = user;
      notifyListeners();
    });

    // Listen to user posts
    _postsSubscription?.cancel();
    _postsSubscription = _dbService.getUserPosts(userId).listen((posts) {
      _userPosts = posts;
      _isLoading = false;
      notifyListeners();
    });

    // Check follow status
    if (userId != currentUserId) {
      _isFollowing = await _dbService.isFollowing(currentUserId, userId);
      notifyListeners();
    }
  }

  Future<void> toggleFollow(String currentUserId, String targetUserId) async {
    if (_isFollowing) {
      await _dbService.unfollowUser(currentUserId, targetUserId);
      _isFollowing = false;
    } else {
      await _dbService.followUser(currentUserId, targetUserId);
      _isFollowing = true;
    }
    notifyListeners();
  }

  @override
  void dispose() {
    _postsSubscription?.cancel();
    _userSubscription?.cancel();
    super.dispose();
  }
}
