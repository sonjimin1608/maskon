import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:uuid/uuid.dart';

import '../models/comment_model.dart';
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

  Future<void> deletePost(String postId, String userId) async {
    await _client
        .from('posts')
        .delete()
        .eq('post_id', postId)
        .eq('user_id', userId);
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

  Future<bool> toggleLike(String postId, String userId) async {
    final row = await _client
        .from('posts')
        .select('likes')
        .eq('post_id', postId)
        .maybeSingle();

    if (row == null) {
      return false;
    }

    final likes = List<String>.from(row['likes'] ?? const []);
    final isLiked = likes.contains(userId);

    if (isLiked) {
      likes.remove(userId);
    } else {
      likes.add(userId);
    }

    await _client.from('posts').update({'likes': likes}).eq('post_id', postId);

    return !isLiked;
  }

  Future<void> addComment(String postId, CommentModel comment) async {
    await _client.from('comments').insert({
      ...comment.toRow(),
      'post_id': postId,
    });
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

  Future<bool> followUser(String currentUserId, String targetUserId) async {
    if (currentUserId == targetUserId) {
      return false;
    }

    final followed = await _runFollowMutation(
      rpcName: 'follow_user',
      currentUserId: currentUserId,
      targetUserId: targetUserId,
      fallback: () => _followUserDirect(currentUserId, targetUserId),
    );

    if (followed) {
      try {
        await _createFollowNotification(currentUserId, targetUserId);
      } catch (_) {
        // Follow itself succeeded; notification delivery can be retried later.
      }
    }

    return followed;
  }

  Future<bool> unfollowUser(String currentUserId, String targetUserId) async {
    if (currentUserId == targetUserId) {
      return false;
    }

    return _runFollowMutation(
      rpcName: 'unfollow_user',
      currentUserId: currentUserId,
      targetUserId: targetUserId,
      fallback: () => _unfollowUserDirect(currentUserId, targetUserId),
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

  Future<bool> isFollowing(String currentUserId, String targetUserId) async {
    final row = await _client
        .from('follows')
        .select('follower_id')
        .eq('follower_id', currentUserId)
        .eq('following_id', targetUserId)
        .maybeSingle();

    return row != null;
  }

  bool _isMissingIdentityProfileSchema(PostgrestException error) {
    final message = error.message.toLowerCase();
    return error.code == 'PGRST204' ||
        error.code == 'PGRST205' ||
        message.contains('mask_identity_profiles') ||
        message.contains('author_identity_id') ||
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

  Future<List<UserModel>> getFollowerUsers(
    String userId, {
    int limit = 50,
  }) async {
    final rows = await _client
        .from('follows')
        .select('follower_id')
        .eq('following_id', userId)
        .order('created_at', ascending: false)
        .limit(limit);

    final userIds = rows
        .map((row) => row['follower_id'].toString())
        .toList(growable: false);

    return _getUsersByIds(userIds);
  }

  Future<List<UserModel>> getFollowingUsers(
    String userId, {
    int limit = 50,
  }) async {
    final rows = await _client
        .from('follows')
        .select('following_id')
        .eq('follower_id', userId)
        .order('created_at', ascending: false)
        .limit(limit);

    final userIds = rows
        .map((row) => row['following_id'].toString())
        .toList(growable: false);

    return _getUsersByIds(userIds);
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
    String targetUserId,
  ) async {
    final actor = await getUser(currentUserId);
    if (actor == null) {
      return;
    }

    await addNotification(
      targetUserId,
      NotificationModel(
        notificationId: _uuid.v4(),
        type: NotificationType.follow,
        fromUserId: currentUserId,
        fromUsername: actor.username,
        fromUserProfileUrl: actor.profileImageUrl,
        createdAt: DateTime.now().toUtc(),
      ),
    );
  }

  Stream<List<NotificationModel>> getNotifications(String userId) {
    return _client
        .from('notifications')
        .stream(primaryKey: ['notification_id'])
        .eq('user_id', userId)
        .order('created_at', ascending: false)
        .limit(50)
        .map(
          (rows) => rows.map((row) => NotificationModel.fromRow(row)).toList(),
        );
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
