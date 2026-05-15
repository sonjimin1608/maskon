import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:uuid/uuid.dart';

import '../models/comment_model.dart';
import '../models/follow_list_profile_model.dart';
import '../models/notification_model.dart';
import '../models/post_model.dart';
import '../models/user_model.dart';

class DatabaseService {
  DatabaseService({SupabaseClient? client})
    : _client = client ?? Supabase.instance.client;

  final SupabaseClient _client;
  final Uuid _uuid = const Uuid();

  Future<void> createPost(PostModel post) async {
    try {
      await _client.from('posts').insert(post.toRow());
    } on PostgrestException catch (error) {
      if (!post.hasAuthorIdentityFields || !_isMissingPostAuthorColumn(error)) {
        rethrow;
      }
      await _client
          .from('posts')
          .insert(post.toRow(includeAuthorIdentity: false));
    }
  }

  bool _isMissingPostAuthorColumn(PostgrestException error) {
    final message = error.message.toLowerCase();
    return message.contains('author_identity_id') ||
        message.contains('author_handle');
  }

  Stream<List<PostModel>> getFeedPosts({int limit = 20}) {
    return _client
        .from('posts')
        .stream(primaryKey: ['post_id'])
        .order('created_at', ascending: false)
        .limit(limit)
        .map((rows) => rows.map((row) => PostModel.fromRow(row)).toList());
  }

  Future<List<PostModel>> getFeedPostsPaginated({int limit = 20}) async {
    final rows = await _client
        .from('posts')
        .select()
        .order('created_at', ascending: false)
        .limit(limit);

    return rows
        .map((row) => PostModel.fromRow(Map<String, dynamic>.from(row)))
        .toList();
  }

  Future<UserModel?> getUser(String userId) async {
    final row = await _client
        .from('profiles')
        .select()
        .eq('id', userId)
        .maybeSingle();

    if (row == null) {
      return null;
    }

    return UserModel.fromRow(Map<String, dynamic>.from(row));
  }

  Future<MaskIdentityModel?> getMaskIdentityProfile(String identityId) async {
    if (identityId.isEmpty) {
      return null;
    }
    try {
      final row = await _client
          .from('mask_identity_profiles')
          .select()
          .eq('identity_id', identityId)
          .maybeSingle();
      if (row == null) {
        return null;
      }
      return MaskIdentityModel.fromRow(Map<String, dynamic>.from(row));
    } on PostgrestException catch (error) {
      if (_isMissingIdentityProfileSchema(error)) {
        return null;
      }
      rethrow;
    }
  }

  Stream<List<PostModel>> getUserPosts(String userId) {
    return _client
        .from('posts')
        .stream(primaryKey: ['post_id'])
        .eq('user_id', userId)
        .order('created_at', ascending: false)
        .map((rows) => rows.map((row) => PostModel.fromRow(row)).toList());
  }

  Stream<List<PostModel>> getIdentityPosts(String identityId) {
    return _client
        .from('posts')
        .stream(primaryKey: ['post_id'])
        .eq('author_identity_id', identityId)
        .order('created_at', ascending: false)
        .map((rows) => rows.map((row) => PostModel.fromRow(row)).toList());
  }

  Future<List<PostModel>> getUserPostsOnce(
    String userId, {
    int limit = 60,
  }) async {
    final rows = await _client
        .from('posts')
        .select()
        .eq('user_id', userId)
        .order('created_at', ascending: false)
        .limit(limit);

    return rows
        .map((row) => PostModel.fromRow(Map<String, dynamic>.from(row)))
        .toList();
  }

  Future<List<PostModel>> getIdentityPostsOnce(
    String identityId, {
    int limit = 60,
  }) async {
    if (identityId.isEmpty) {
      return const [];
    }
    final rows = await _client
        .from('posts')
        .select()
        .eq('author_identity_id', identityId)
        .order('created_at', ascending: false)
        .limit(limit);

    return rows
        .map((row) => PostModel.fromRow(Map<String, dynamic>.from(row)))
        .toList();
  }

  Future<PostModel?> getPost(String postId) async {
    final row = await _client
        .from('posts')
        .select()
        .eq('post_id', postId)
        .maybeSingle();

    if (row == null) {
      return null;
    }

    return PostModel.fromRow(Map<String, dynamic>.from(row));
  }

  Future<bool> deletePost(String postId, String userId) async {
    final rows = await _client
        .from('posts')
        .delete()
        .eq('post_id', postId)
        .eq('user_id', userId)
        .select('post_id');
    return rows.isNotEmpty;
  }

  Future<void> reportPost({
    required String postId,
    required String reporterId,
    String reason = 'inappropriate',
  }) async {
    try {
      await _client.from('post_reports').insert({
        'post_id': postId,
        'reporter_id': reporterId,
        'reason': reason,
      });
    } on PostgrestException catch (error) {
      if (error.code == '23505') {
        return;
      }
      rethrow;
    }
  }

  Future<bool> toggleLike(
    String postId,
    String userId, {
    String? actorIdentityId,
  }) async {
    final row = await _client
        .from('posts')
        .select('likes,user_id,author_identity_id,image_url,post_thumbnail_url')
        .eq('post_id', postId)
        .maybeSingle();

    if (row == null) {
      return false;
    }

    final postRow = Map<String, dynamic>.from(row);
    final likes = List<String>.from(postRow['likes'] ?? const []);
    final isLiked = likes.contains(userId);

    if (isLiked) {
      likes.remove(userId);
    } else {
      likes.add(userId);
    }

    await _client.from('posts').update({'likes': likes}).eq('post_id', postId);

    final liked = !isLiked;
    if (liked) {
      try {
        await _createPostNotificationFromRow(
          postRow,
          type: NotificationType.like,
          actorUserId: userId,
          actorIdentityId: actorIdentityId,
          postId: postId,
        );
      } catch (_) {
        // Like itself succeeded; notification delivery can be retried later.
      }
    }

    return liked;
  }

  Future<void> addComment(
    String postId,
    CommentModel comment, {
    PostModel? post,
  }) async {
    await _client.from('comments').insert({
      ...comment.toRow(),
      'post_id': postId,
    });

    try {
      final targetPost = post ?? await getPost(postId);
      if (targetPost == null) {
        return;
      }
      await _createPostNotification(
        type: NotificationType.comment,
        recipientUserId: targetPost.userId,
        recipientIdentityId: targetPost.authorIdentityId,
        actorUserId: comment.userId,
        actorIdentityId: comment.authorIdentityId,
        actorHandle: comment.authorHandle.isNotEmpty
            ? comment.authorHandle
            : comment.username,
        actorProfileUrl: comment.userProfileUrl,
        postId: targetPost.postId,
        postImageUrl: _notificationPostImageUrl(
          targetPost.thumbnailUrl,
          targetPost.imageUrl,
        ),
        commentText: comment.text,
      );
    } catch (_) {
      // Comment itself succeeded; notification delivery can be retried later.
    }
  }

  Stream<List<CommentModel>> getComments(String postId) {
    return _client
        .from('comments')
        .stream(primaryKey: ['comment_id'])
        .eq('post_id', postId)
        .order('created_at', ascending: true)
        .map((rows) => rows.map((row) => CommentModel.fromRow(row)).toList());
  }

  Future<void> deleteComment(String postId, String commentId) async {
    await _client
        .from('comments')
        .delete()
        .eq('post_id', postId)
        .eq('comment_id', commentId);
  }

  Future<bool> followUser(
    String currentUserId,
    String targetUserId, {
    String? followerIdentityId,
    String? targetIdentityId,
  }) async {
    if (currentUserId == targetUserId) {
      return false;
    }

    final identityId = _normalizeIdentityId(targetIdentityId);
    final followed = identityId == null
        ? await _runFollowMutation(
            rpcName: 'follow_user',
            currentUserId: currentUserId,
            targetUserId: targetUserId,
            fallback: () => _followUserDirect(currentUserId, targetUserId),
          )
        : await _runIdentityFollowMutation(
            rpcName: 'follow_identity',
            currentUserId: currentUserId,
            followerIdentityId: followerIdentityId,
            targetUserId: targetUserId,
            targetIdentityId: identityId,
            fallback: () => _followIdentityDirect(
              currentUserId,
              targetUserId,
              identityId,
              followerIdentityId: followerIdentityId,
            ),
          );

    if (followed) {
      try {
        await _createFollowNotification(
          currentUserId,
          targetUserId,
          followerIdentityId: followerIdentityId,
          targetIdentityId: identityId,
        );
      } catch (_) {
        // Follow itself succeeded; notification delivery can be retried later.
      }
    }

    return followed;
  }

  Future<bool> unfollowUser(
    String currentUserId,
    String targetUserId, {
    String? followerIdentityId,
    String? targetIdentityId,
  }) async {
    if (currentUserId == targetUserId) {
      return false;
    }

    final identityId = _normalizeIdentityId(targetIdentityId);
    return identityId == null
        ? _runFollowMutation(
            rpcName: 'unfollow_user',
            currentUserId: currentUserId,
            targetUserId: targetUserId,
            fallback: () => _unfollowUserDirect(currentUserId, targetUserId),
          )
        : _runIdentityFollowMutation(
            rpcName: 'unfollow_identity',
            currentUserId: currentUserId,
            followerIdentityId: followerIdentityId,
            targetUserId: targetUserId,
            targetIdentityId: identityId,
            fallback: () => _unfollowIdentityDirect(
              currentUserId,
              targetUserId,
              identityId,
              followerIdentityId: followerIdentityId,
            ),
          );
  }

  Future<bool> _runFollowMutation({
    required String rpcName,
    required String currentUserId,
    required String targetUserId,
    required Future<bool> Function() fallback,
  }) async {
    try {
      final result = await _client.rpc(
        rpcName,
        params: {
          'current_user_id': currentUserId,
          'target_user_id': targetUserId,
        },
      );

      return result == true;
    } on PostgrestException {
      return fallback();
    }
  }

  Future<bool> _runIdentityFollowMutation({
    required String rpcName,
    required String currentUserId,
    String? followerIdentityId,
    required String targetUserId,
    required String targetIdentityId,
    required Future<bool> Function() fallback,
  }) async {
    try {
      final result = await _client.rpc(
        rpcName,
        params: {
          'current_user_id': currentUserId,
          'follower_identity_id': _normalizeIdentityId(followerIdentityId),
          'target_user_id': targetUserId,
          'target_identity_id': targetIdentityId,
        },
      );

      return result == true;
    } on PostgrestException {
      return fallback();
    }
  }

  Future<bool> _followUserDirect(
    String currentUserId,
    String targetUserId,
  ) async {
    final wasFollowing = await isFollowing(currentUserId, targetUserId);
    await _client.from('follows').upsert({
      'follower_id': currentUserId,
      'following_id': targetUserId,
    }, onConflict: 'follower_id,following_id');

    return !wasFollowing;
  }

  Future<bool> _unfollowUserDirect(
    String currentUserId,
    String targetUserId,
  ) async {
    final wasFollowing = await isFollowing(currentUserId, targetUserId);
    await _client
        .from('follows')
        .delete()
        .eq('follower_id', currentUserId)
        .eq('following_id', targetUserId);

    return wasFollowing;
  }

  Future<bool> _followIdentityDirect(
    String currentUserId,
    String targetUserId,
    String targetIdentityId, {
    String? followerIdentityId,
  }) async {
    final normalizedFollowerIdentityId = _normalizeIdentityId(
      followerIdentityId,
    );
    if (normalizedFollowerIdentityId == null) {
      return false;
    }
    final wasFollowing = await isFollowing(
      currentUserId,
      targetUserId,
      followerIdentityId: normalizedFollowerIdentityId,
      targetIdentityId: targetIdentityId,
    );
    await _client.from('identity_follows').upsert({
      'follower_id': currentUserId,
      'follower_identity_id': normalizedFollowerIdentityId,
      'following_owner_user_id': targetUserId,
      'following_identity_id': targetIdentityId,
    }, onConflict: 'follower_identity_id,following_identity_id');
    await _client
        .from('follows')
        .delete()
        .eq('follower_id', currentUserId)
        .eq('following_id', targetUserId);

    return !wasFollowing;
  }

  Future<bool> _unfollowIdentityDirect(
    String currentUserId,
    String targetUserId,
    String targetIdentityId, {
    String? followerIdentityId,
  }) async {
    final normalizedFollowerIdentityId = _normalizeIdentityId(
      followerIdentityId,
    );
    if (normalizedFollowerIdentityId == null) {
      return false;
    }
    final wasFollowing = await isFollowing(
      currentUserId,
      targetUserId,
      followerIdentityId: normalizedFollowerIdentityId,
      targetIdentityId: targetIdentityId,
    );
    await _client
        .from('identity_follows')
        .delete()
        .eq('follower_id', currentUserId)
        .eq('follower_identity_id', normalizedFollowerIdentityId)
        .eq('following_owner_user_id', targetUserId)
        .eq('following_identity_id', targetIdentityId);

    return wasFollowing;
  }

  Future<bool> isFollowing(
    String currentUserId,
    String targetUserId, {
    String? followerIdentityId,
    String? targetIdentityId,
  }) async {
    final identityId = _normalizeIdentityId(targetIdentityId);
    if (identityId != null) {
      final normalizedFollowerIdentityId = _normalizeIdentityId(
        followerIdentityId,
      );
      if (normalizedFollowerIdentityId == null) {
        return false;
      }
      final row = await (() async {
        try {
          return await _client
              .from('identity_follows')
              .select('follower_id')
              .eq('follower_id', currentUserId)
              .eq('follower_identity_id', normalizedFollowerIdentityId)
              .eq('following_owner_user_id', targetUserId)
              .eq('following_identity_id', identityId)
              .maybeSingle();
        } on PostgrestException catch (error) {
          if (_isMissingIdentityFollowSchema(error)) {
            return null;
          }
          rethrow;
        }
      })();

      return row != null;
    }

    final row = await _client
        .from('follows')
        .select('follower_id')
        .eq('follower_id', currentUserId)
        .eq('following_id', targetUserId)
        .maybeSingle();

    return row != null;
  }

  Future<bool> isFollowingAnyIdentity(
    String currentUserId,
    String targetUserId,
    String targetIdentityId,
  ) async {
    final identityId = _normalizeIdentityId(targetIdentityId);
    if (identityId == null) {
      return false;
    }

    final row = await (() async {
      try {
        return await _client
            .from('identity_follows')
            .select('follower_id')
            .eq('follower_id', currentUserId)
            .eq('following_owner_user_id', targetUserId)
            .eq('following_identity_id', identityId)
            .maybeSingle();
      } on PostgrestException catch (error) {
        if (_isMissingIdentityFollowSchema(error)) {
          return null;
        }
        rethrow;
      }
    })();

    return row != null;
  }

  String? _normalizeIdentityId(String? identityId) {
    final normalized = identityId?.trim();
    if (normalized == null || normalized.isEmpty) {
      return null;
    }
    return normalized;
  }

  String _rowString(Object? value) {
    return value?.toString().trim() ?? '';
  }

  String? _rowStringOrNull(Object? value) {
    final normalized = _rowString(value);
    return normalized.isEmpty ? null : normalized;
  }

  String _notificationPostImageUrl(String thumbnailUrl, String imageUrl) {
    return thumbnailUrl.isNotEmpty ? thumbnailUrl : imageUrl;
  }

  bool _isMissingIdentityProfileSchema(PostgrestException error) {
    final message = error.message.toLowerCase();
    return error.code == 'PGRST204' ||
        error.code == 'PGRST205' ||
        message.contains('mask_identity_profiles') ||
        message.contains('author_identity_id') ||
        message.contains('schema cache');
  }

  bool _isMissingIdentityFollowSchema(PostgrestException error) {
    final message = error.message.toLowerCase();
    return error.code == 'PGRST204' ||
        error.code == 'PGRST205' ||
        message.contains('identity_follows') ||
        message.contains('follower_identity_id') ||
        message.contains('follow_identity') ||
        message.contains('unfollow_identity') ||
        message.contains('schema cache');
  }

  Stream<List<String>> getFollowers(String userId) {
    return _client
        .from('follows')
        .stream(primaryKey: ['follower_id', 'following_id'])
        .eq('following_id', userId)
        .map(
          (rows) => rows.map((row) => row['follower_id'].toString()).toList(),
        );
  }

  Stream<List<String>> getFollowing(String userId) {
    return _client
        .from('follows')
        .stream(primaryKey: ['follower_id', 'following_id'])
        .eq('follower_id', userId)
        .map(
          (rows) => rows.map((row) => row['following_id'].toString()).toList(),
        );
  }

  Future<List<FollowListProfileModel>> getFollowerUsers(
    String userId, {
    String? identityId,
    int limit = 50,
  }) async {
    final normalizedIdentityId = _normalizeIdentityId(identityId);
    if (normalizedIdentityId != null) {
      return _getIdentityFollowerUsers(normalizedIdentityId, limit: limit);
    }

    final rows = await _client
        .from('follows')
        .select('follower_id')
        .eq('following_id', userId)
        .order('created_at', ascending: false)
        .limit(limit);

    final userIds = rows
        .map((row) => row['follower_id'].toString())
        .toList(growable: false);

    return _getFollowProfilesByUserIds(userIds);
  }

  Future<List<FollowListProfileModel>> getFollowingUsers(
    String userId, {
    String? identityId,
    int limit = 50,
  }) async {
    final normalizedIdentityId = _normalizeIdentityId(identityId);
    if (normalizedIdentityId != null) {
      return _getIdentityFollowingUsers(normalizedIdentityId, limit: limit);
    }

    final rows = await _client
        .from('follows')
        .select('following_id')
        .eq('follower_id', userId)
        .order('created_at', ascending: false)
        .limit(limit);

    final userIds = rows
        .map((row) => row['following_id'].toString())
        .toList(growable: false);

    final entries = <_FollowListEntry>[
      for (final user in await _getFollowProfilesByUserIds(userIds))
        _FollowListEntry(
          profile: user,
          createdAt: _createdAtForTarget(rows, 'following_id', user.userId),
        ),
    ];

    try {
      final identityRows = await _client
          .from('identity_follows')
          .select('following_identity_id, following_owner_user_id, created_at')
          .eq('follower_id', userId)
          .order('created_at', ascending: false)
          .limit(limit);
      final identityIds = identityRows
          .map((row) => row['following_identity_id'].toString())
          .toList(growable: false);
      final ownerIdsByIdentityId = {
        for (final row in identityRows)
          row['following_identity_id'].toString():
              row['following_owner_user_id'].toString(),
      };
      final identities = await _getFollowProfilesByIdentityIds(
        identityIds,
        ownerIdsByIdentityId: ownerIdsByIdentityId,
      );

      entries.addAll([
        for (final identity in identities)
          _FollowListEntry(
            profile: identity,
            createdAt: _createdAtForTarget(
              identityRows,
              'following_identity_id',
              identity.identityId ?? '',
            ),
          ),
      ]);
    } on PostgrestException catch (error) {
      if (!_isMissingIdentityFollowSchema(error)) {
        rethrow;
      }
    }

    entries.sort((a, b) => b.createdAt.compareTo(a.createdAt));
    return entries.take(limit).map((entry) => entry.profile).toList();
  }

  Future<List<FollowListProfileModel>> _getIdentityFollowingUsers(
    String identityId, {
    required int limit,
  }) async {
    try {
      final rows = await _client
          .from('identity_follows')
          .select('following_identity_id, following_owner_user_id, created_at')
          .eq('follower_identity_id', identityId)
          .order('created_at', ascending: false)
          .limit(limit);
      final identityIds = rows
          .map((row) => row['following_identity_id'].toString())
          .toList(growable: false);
      final ownerIdsByIdentityId = {
        for (final row in rows)
          row['following_identity_id'].toString():
              row['following_owner_user_id'].toString(),
      };
      return _getFollowProfilesByIdentityIds(
        identityIds,
        ownerIdsByIdentityId: ownerIdsByIdentityId,
      );
    } on PostgrestException catch (error) {
      if (_isMissingIdentityFollowSchema(error)) {
        return const [];
      }
      rethrow;
    }
  }

  Future<List<FollowListProfileModel>> _getIdentityFollowerUsers(
    String identityId, {
    required int limit,
  }) async {
    try {
      final rows = await _client
          .from('identity_follows')
          .select('follower_id')
          .eq('following_identity_id', identityId)
          .order('created_at', ascending: false)
          .limit(limit);

      final userIds = rows
          .map((row) => row['follower_id'].toString())
          .toList(growable: false);

      return _getFollowProfilesByUserIds(userIds);
    } on PostgrestException catch (error) {
      if (_isMissingIdentityFollowSchema(error)) {
        return const [];
      }
      rethrow;
    }
  }

  Future<({int followers, int following})> getFollowCounts(
    String userId, {
    String? identityId,
  }) async {
    final normalizedIdentityId = _normalizeIdentityId(identityId);
    if (normalizedIdentityId == null) {
      final user = await getUser(userId);
      return (followers: user?.followers ?? 0, following: user?.following ?? 0);
    }

    try {
      final results = await Future.wait<int>([
        _countRows(
          table: 'identity_follows',
          column: 'following_identity_id',
          value: normalizedIdentityId,
        ),
        _countRows(
          table: 'identity_follows',
          column: 'follower_identity_id',
          value: normalizedIdentityId,
        ),
      ]);
      return (followers: results[0], following: results[1]);
    } on PostgrestException catch (error) {
      if (_isMissingIdentityFollowSchema(error)) {
        return (followers: 0, following: 0);
      }
      rethrow;
    }
  }

  Future<int> _countRows({
    required String table,
    required String column,
    required String value,
  }) async {
    final rows = await _client.from(table).select(column).eq(column, value);
    return rows.length;
  }

  Future<List<UserModel>> _getUsersByIds(List<String> userIds) async {
    if (userIds.isEmpty) {
      return [];
    }

    final rows = await _client
        .from('profiles')
        .select()
        .inFilter('id', userIds);

    final usersById = <String, UserModel>{};
    for (final row in rows) {
      final user = UserModel.fromRow(Map<String, dynamic>.from(row));
      usersById[user.uid] = user;
    }

    return [
      for (final userId in userIds)
        if (usersById[userId] != null) usersById[userId]!,
    ];
  }

  Future<List<FollowListProfileModel>> _getFollowProfilesByUserIds(
    List<String> userIds,
  ) async {
    final users = await _getUsersByIds(userIds);
    return users.map(FollowListProfileModel.fromUser).toList();
  }

  Future<List<FollowListProfileModel>> _getFollowProfilesByIdentityIds(
    List<String> identityIds, {
    required Map<String, String> ownerIdsByIdentityId,
  }) async {
    if (identityIds.isEmpty) {
      return [];
    }

    final rows = await _client
        .from('mask_identity_profiles')
        .select()
        .inFilter('identity_id', identityIds);

    final identitiesById = <String, MaskIdentityModel>{};
    for (final row in rows) {
      final identity = MaskIdentityModel.fromRow(
        Map<String, dynamic>.from(row),
      );
      identitiesById[identity.id] = identity;
    }

    return [
      for (final identityId in identityIds)
        if (identitiesById[identityId] != null &&
            ownerIdsByIdentityId[identityId] != null)
          FollowListProfileModel.fromIdentity(
            identitiesById[identityId]!,
            ownerUserId: ownerIdsByIdentityId[identityId]!,
          ),
    ];
  }

  Future<List<UserModel>> searchUsers(String query) async {
    final normalized = query.trim().toLowerCase();
    if (normalized.isEmpty) {
      return [];
    }

    final rows = await _client
        .from('profiles')
        .select()
        .ilike('username', '$normalized%')
        .order('username')
        .limit(20);

    return rows
        .map((row) => UserModel.fromRow(Map<String, dynamic>.from(row)))
        .toList();
  }

  Future<List<FollowListProfileModel>> searchProfiles(String query) async {
    final normalized = query.trim().toLowerCase();
    if (normalized.isEmpty) {
      return [];
    }

    final results = <FollowListProfileModel>[];
    final seenKeys = <String>{};

    try {
      final identityRows = await _client
          .from('mask_identity_profiles')
          .select()
          .ilike('handle', '$normalized%')
          .order('handle')
          .limit(20);
      for (final row in identityRows) {
        final identity = MaskIdentityModel.fromRow(
          Map<String, dynamic>.from(row),
        );
        if (identity.ownerUserId.isEmpty) {
          continue;
        }
        final profile = FollowListProfileModel.fromIdentity(
          identity,
          ownerUserId: identity.ownerUserId,
        );
        if (seenKeys.add(profile.targetKey)) {
          results.add(profile);
        }
      }
    } on PostgrestException catch (error) {
      if (!_isMissingIdentityProfileSchema(error)) {
        rethrow;
      }
    }

    final userRows = await _client
        .from('profiles')
        .select()
        .ilike('username', '$normalized%')
        .order('username')
        .limit(20);
    for (final row in userRows) {
      final user = UserModel.fromRow(Map<String, dynamic>.from(row));
      final profile = FollowListProfileModel.fromUser(user);
      if (seenKeys.add(profile.targetKey)) {
        results.add(profile);
      }
    }

    return results.take(20).toList();
  }

  Future<List<PostModel>> getExplorePosts({int limit = 30}) async {
    final rows = await _client
        .from('posts')
        .select()
        .order('like_count', ascending: false)
        .limit(limit);

    return rows
        .map((row) => PostModel.fromRow(Map<String, dynamic>.from(row)))
        .toList();
  }

  Future<void> addNotification(
    String toUserId,
    NotificationModel notification,
  ) async {
    await _client.from('notifications').insert({
      ...notification.toRow(),
      'user_id': toUserId,
    });
  }

  Future<void> _createFollowNotification(
    String currentUserId,
    String targetUserId, {
    String? followerIdentityId,
    String? targetIdentityId,
  }) async {
    final actor = await getUser(currentUserId);
    if (actor == null) {
      return;
    }
    final actorIdentityId = _normalizeIdentityId(followerIdentityId);
    final targetNotificationIdentityId = _normalizeIdentityId(targetIdentityId);
    final actorIdentity = actorIdentityId == null
        ? null
        : await getMaskIdentityProfile(actorIdentityId);
    final actorHandle = actorIdentity?.displayHandle ?? actor.activeHandle;

    await addNotification(
      targetUserId,
      NotificationModel(
        notificationId: _uuid.v4(),
        type: NotificationType.follow,
        userIdentityId: targetNotificationIdentityId,
        fromUserId: currentUserId,
        fromIdentityId: actorIdentityId,
        fromIdentityHandle: actorHandle,
        fromUsername: actorHandle,
        fromUserProfileUrl:
            actorIdentity?.profileImageUrl ?? actor.profileImageUrl,
        createdAt: DateTime.now().toUtc(),
      ),
    );
  }

  Future<void> _createPostNotificationFromRow(
    Map<String, dynamic> postRow, {
    required NotificationType type,
    required String actorUserId,
    String? actorIdentityId,
    required String postId,
  }) {
    return _createPostNotification(
      type: type,
      recipientUserId: _rowString(postRow['user_id']),
      recipientIdentityId: _rowStringOrNull(postRow['author_identity_id']),
      actorUserId: actorUserId,
      actorIdentityId: actorIdentityId,
      postId: postId,
      postImageUrl: _notificationPostImageUrl(
        _rowString(postRow['post_thumbnail_url']),
        _rowString(postRow['image_url']),
      ),
    );
  }

  Future<void> _createPostNotification({
    required NotificationType type,
    required String recipientUserId,
    String? recipientIdentityId,
    required String actorUserId,
    String? actorIdentityId,
    String? actorHandle,
    String? actorProfileUrl,
    required String postId,
    required String postImageUrl,
    String? commentText,
  }) async {
    if (recipientUserId.isEmpty ||
        actorUserId.isEmpty ||
        recipientUserId == actorUserId) {
      return;
    }

    final actor = actorHandle == null ? await getUser(actorUserId) : null;
    if (actorHandle == null && actor == null) {
      return;
    }
    final normalizedActorIdentityId = _normalizeIdentityId(actorIdentityId);
    final actorIdentity = await _optionalMaskIdentityProfile(
      normalizedActorIdentityId,
    );
    final displayHandle =
        actorIdentity?.displayHandle ??
        actorHandle?.trim() ??
        actor?.activeHandle ??
        actorUserId;
    final displayProfileUrl =
        actorIdentity?.profileImageUrl ??
        actorProfileUrl?.trim() ??
        actor?.profileImageUrl ??
        '';

    await addNotification(
      recipientUserId,
      NotificationModel(
        notificationId: _uuid.v4(),
        type: type,
        userIdentityId: _normalizeIdentityId(recipientIdentityId),
        fromUserId: actorUserId,
        fromIdentityId: actorIdentity?.id,
        fromIdentityHandle: displayHandle,
        fromUsername: displayHandle,
        fromUserProfileUrl: displayProfileUrl,
        postId: postId,
        postImageUrl: postImageUrl,
        commentText: commentText,
        createdAt: DateTime.now().toUtc(),
      ),
    );
  }

  Future<MaskIdentityModel?> _optionalMaskIdentityProfile(
    String? identityId,
  ) async {
    if (identityId == null) {
      return null;
    }
    try {
      return await getMaskIdentityProfile(identityId);
    } catch (_) {
      return null;
    }
  }

  Stream<List<NotificationModel>> getNotifications(
    String userId, {
    String? identityId,
  }) {
    final normalizedIdentityId = _normalizeIdentityId(identityId);
    return _client
        .from('notifications')
        .stream(primaryKey: ['notification_id'])
        .eq('user_id', userId)
        .order('created_at', ascending: false)
        .limit(50)
        .map(
          (rows) => _notificationRowsForIdentity(
            rows,
            normalizedIdentityId,
          ).map((row) => NotificationModel.fromRow(row)).toList(),
        );
  }

  Future<List<NotificationModel>> getNotificationsOnce(
    String userId, {
    String? identityId,
  }) async {
    final normalizedIdentityId = _normalizeIdentityId(identityId);
    final rows = await _client
        .from('notifications')
        .select()
        .eq('user_id', userId)
        .order('created_at', ascending: false)
        .limit(50);
    return _notificationRowsForIdentity(
      rows,
      normalizedIdentityId,
    ).map((row) => NotificationModel.fromRow(row)).toList();
  }

  Iterable<Map<String, dynamic>> _notificationRowsForIdentity(
    Iterable<dynamic> rows,
    String? normalizedIdentityId,
  ) {
    return rows
        .whereType<Map>()
        .where(
          (row) =>
              normalizedIdentityId == null ||
              row['user_identity_id'] == null ||
              row['user_identity_id']?.toString() == normalizedIdentityId,
        )
        .map((row) => Map<String, dynamic>.from(row));
  }

  Future<void> markNotificationRead(
    String userId,
    String notificationId,
  ) async {
    await _client
        .from('notifications')
        .update({'read': true})
        .eq('user_id', userId)
        .eq('notification_id', notificationId);
  }

  Future<void> markAllNotificationsRead(String userId) async {
    await _client
        .from('notifications')
        .update({'read': true})
        .eq('user_id', userId)
        .eq('read', false);
  }

  Stream<UserModel?> getUserStream(String userId) {
    return _client
        .from('profiles')
        .stream(primaryKey: ['id'])
        .eq('id', userId)
        .map((rows) {
          if (rows.isEmpty) {
            return null;
          }

          return UserModel.fromRow(rows.first);
        });
  }
}

DateTime _createdAtForTarget(
  Iterable<dynamic> rows,
  String targetColumn,
  String targetId,
) {
  for (final row in rows) {
    if (row is Map && row[targetColumn]?.toString() == targetId) {
      return DateTime.tryParse(row['created_at']?.toString() ?? '') ??
          DateTime.fromMillisecondsSinceEpoch(0, isUtc: true);
    }
  }
  return DateTime.fromMillisecondsSinceEpoch(0, isUtc: true);
}

class _FollowListEntry {
  const _FollowListEntry({required this.profile, required this.createdAt});

  final FollowListProfileModel profile;
  final DateTime createdAt;
}
