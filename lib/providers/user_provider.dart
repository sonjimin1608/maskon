import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../models/post_model.dart';
import '../models/user_model.dart';
import '../services/database_service.dart';

enum FollowListType { followers, following }

class UserProvider extends ChangeNotifier {
  final DatabaseService _dbService = DatabaseService();

  UserModel? _profileUser;
  MaskIdentityModel? _profileIdentity;
  List<PostModel> _userPosts = [];
  List<UserModel> _followerUsers = [];
  List<UserModel> _followingUsers = [];
  Set<String> _currentFollowingIds = {};
  Set<String> _followListBusyUserIds = {};
  bool _isFollowing = false;
  bool _isFollowBusy = false;
  bool _isFollowListLoading = false;
  bool _isLoading = false;
  bool _isRefreshing = false;
  String? _loadedUserId;
  String? _loadedIdentityId;
  String? _currentUserId;
  int _loadToken = 0;

  StreamSubscription? _postsSubscription;
  StreamSubscription? _userSubscription;

  ValueChanged<String>? onUnfollowed;

  UserModel? get profileUser => _profileUser;
  MaskIdentityModel? get profileIdentity => _profileIdentity;
  List<PostModel> get userPosts => _userPosts;
  List<UserModel> get followerUsers => _followerUsers;
  List<UserModel> get followingUsers => _followingUsers;
  bool get isFollowing => _isFollowing;
  bool get isFollowBusy => _isFollowBusy;
  bool get isFollowListLoading => _isFollowListLoading;
  bool get isLoading => _isLoading;
  bool get isRefreshing => _isRefreshing;

  bool isFollowListUserBusy(String userId) {
    return _followListBusyUserIds.contains(userId);
  }

  bool isFollowingFromCurrentUser(String userId) {
    return _currentFollowingIds.contains(userId);
  }

  Future<void> loadUserProfile(
    String userId,
    String currentUserId, {
    String? identityId,
  }) async {
    final token = ++_loadToken;
    _loadedUserId = userId;
    _loadedIdentityId = _normalizeIdentityId(identityId);
    _currentUserId = currentUserId;
    _isLoading = true;
    notifyListeners();

    _userSubscription?.cancel();
    _userSubscription = _dbService
        .getUserStream(userId)
        .listen(
          (user) {
            if (token != _loadToken) {
              return;
            }
            _profileUser = user;
            notifyListeners();
          },
          onError: (_) {
            if (token != _loadToken) {
              return;
            }
            _isLoading = false;
            notifyListeners();
          },
        );

    _postsSubscription?.cancel();
    final loadedIdentityId = _loadedIdentityId;
    final postsStream = loadedIdentityId == null
        ? _dbService.getUserPosts(userId)
        : _dbService.getIdentityPosts(loadedIdentityId);
    _postsSubscription = postsStream.listen(
      (posts) {
        if (token != _loadToken) {
          return;
        }
        _userPosts = posts;
        _isLoading = false;
        notifyListeners();
      },
      onError: (_) {
        if (token != _loadToken) {
          return;
        }
        _isLoading = false;
        notifyListeners();
      },
    );

    await refresh(showLoading: false);
    if (token == _loadToken) {
      _isLoading = false;
      notifyListeners();
    }
  }

  Future<void> refresh({bool showLoading = true}) async {
    final userId = _loadedUserId;
    if (userId == null || userId.isEmpty) {
      return;
    }
    final identityId = _loadedIdentityId;

    _isRefreshing = true;
    if (showLoading && _profileUser == null) {
      _isLoading = true;
    }
    notifyListeners();

    try {
      final currentUserId = _currentUserId;
      final results = await Future.wait<Object?>([
        _dbService.getUser(userId),
        if (identityId != null) _dbService.getMaskIdentityProfile(identityId),
        identityId == null
            ? _dbService.getUserPostsOnce(userId)
            : _dbService.getIdentityPostsOnce(identityId),
        if (currentUserId != null &&
            currentUserId.isNotEmpty &&
            currentUserId != userId)
          _dbService.isFollowing(currentUserId, userId),
      ]);

      _profileUser = results[0] as UserModel?;
      if (identityId != null) {
        _profileIdentity = results[1] as MaskIdentityModel?;
        _userPosts = results[2] as List<PostModel>;
        _isFollowing = results.length > 3 ? results[3] as bool : false;
      } else {
        _profileIdentity = null;
        _userPosts = results[1] as List<PostModel>;
        _isFollowing = results.length > 2 ? results[2] as bool : false;
      }
    } finally {
      _isLoading = false;
      _isRefreshing = false;
      notifyListeners();
    }
  }

  Future<void> toggleFollow(String currentUserId, String targetUserId) async {
    if (_isFollowBusy || currentUserId == targetUserId) {
      return;
    }

    final wasFollowing = _isFollowing;
    final previousUser = _profileUser;
    final nextFollowers = math.max(
      0,
      (previousUser?.followers ?? 0) + (wasFollowing ? -1 : 1),
    );

    _isFollowBusy = true;
    _isFollowing = !wasFollowing;
    _profileUser = previousUser?.copyWith(followers: nextFollowers);
    notifyListeners();

    try {
      if (wasFollowing) {
        await _dbService.unfollowUser(currentUserId, targetUserId);
        onUnfollowed?.call(targetUserId);
      } else {
        await _dbService.followUser(currentUserId, targetUserId);
      }

      unawaited(refresh(showLoading: false));
    } catch (_) {
      _isFollowing = wasFollowing;
      _profileUser = previousUser;
      rethrow;
    } finally {
      _isFollowBusy = false;
      notifyListeners();
    }
  }

  Future<void> loadFollowList(FollowListType type) async {
    final userId = _loadedUserId;
    if (userId == null || userId.isEmpty) {
      return;
    }

    _isFollowListLoading = true;
    notifyListeners();

    try {
      final users = type == FollowListType.followers
          ? await _dbService.getFollowerUsers(userId)
          : await _dbService.getFollowingUsers(userId);
      final currentUserId = _currentUserId;
      if (currentUserId != null && currentUserId.isNotEmpty) {
        _currentFollowingIds =
            (await _dbService.getFollowing(currentUserId).first).toSet();
      }

      if (type == FollowListType.followers) {
        _followerUsers = users;
      } else {
        _followingUsers = users;
      }
    } finally {
      _isFollowListLoading = false;
      notifyListeners();
    }
  }

  Future<void> unfollowFromList(
    String currentUserId,
    String targetUserId,
  ) async {
    if (currentUserId.isEmpty ||
        currentUserId == targetUserId ||
        _followListBusyUserIds.contains(targetUserId)) {
      return;
    }

    _followListBusyUserIds = {..._followListBusyUserIds, targetUserId};
    notifyListeners();

    try {
      await _dbService.unfollowUser(currentUserId, targetUserId);
      onUnfollowed?.call(targetUserId);
      _followingUsers = _followingUsers
          .where((user) => user.uid != targetUserId)
          .toList(growable: false);

      if (_loadedUserId == currentUserId) {
        _profileUser = _profileUser?.copyWith(
          following: math.max(0, (_profileUser?.following ?? 0) - 1),
        );
      }

      if (targetUserId == _loadedUserId) {
        _isFollowing = false;
        _profileUser = _profileUser?.copyWith(
          followers: math.max(0, (_profileUser?.followers ?? 0) - 1),
        );
      }
    } finally {
      _followListBusyUserIds = {..._followListBusyUserIds}
        ..remove(targetUserId);
      notifyListeners();
    }
  }

  Future<void> toggleFollowFromList(
    String currentUserId,
    String targetUserId,
  ) async {
    if (currentUserId.isEmpty ||
        currentUserId == targetUserId ||
        _followListBusyUserIds.contains(targetUserId)) {
      return;
    }

    final wasFollowing = _currentFollowingIds.contains(targetUserId);
    final previousFollowingIds = _currentFollowingIds;
    final previousFollowingUsers = _followingUsers;
    final previousProfileUser = _profileUser;

    _followListBusyUserIds = {..._followListBusyUserIds, targetUserId};
    _currentFollowingIds = {..._currentFollowingIds};
    if (wasFollowing) {
      _currentFollowingIds.remove(targetUserId);
      if (_loadedUserId == currentUserId) {
        _followingUsers = _followingUsers
            .where((user) => user.uid != targetUserId)
            .toList(growable: false);
      }
    } else {
      _currentFollowingIds.add(targetUserId);
    }

    if (_loadedUserId == currentUserId) {
      _profileUser = _profileUser?.copyWith(
        following: math.max(
          0,
          (_profileUser?.following ?? 0) + (wasFollowing ? -1 : 1),
        ),
      );
    }
    notifyListeners();

    try {
      if (wasFollowing) {
        await _dbService.unfollowUser(currentUserId, targetUserId);
        onUnfollowed?.call(targetUserId);
      } else {
        await _dbService.followUser(currentUserId, targetUserId);
      }
    } catch (_) {
      _currentFollowingIds = previousFollowingIds;
      _followingUsers = previousFollowingUsers;
      _profileUser = previousProfileUser;
      rethrow;
    } finally {
      _followListBusyUserIds = {..._followListBusyUserIds}
        ..remove(targetUserId);
      notifyListeners();
    }
  }

  @override
  void dispose() {
    _postsSubscription?.cancel();
    _userSubscription?.cancel();
    super.dispose();
  }

  String? _normalizeIdentityId(String? identityId) {
    final normalized = identityId?.trim();
    if (normalized == null || normalized.isEmpty) {
      return null;
    }
    return normalized;
  }
}
