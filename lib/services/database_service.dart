import 'package:supabase_flutter/supabase_flutter.dart';

import '../models/comment_model.dart';
import '../models/notification_model.dart';
import '../models/post_model.dart';
import '../models/user_model.dart';

class DatabaseService {
  final SupabaseClient _client = Supabase.instance.client;

  Future<void> createPost(PostModel post) async {
    await _client.from('posts').insert(post.toRow());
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

  Stream<List<PostModel>> getUserPosts(String userId) {
    return _client
        .from('posts')
        .stream(primaryKey: ['post_id'])
        .eq('user_id', userId)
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

  Future<void> followUser(String currentUserId, String targetUserId) async {
    await _client.from('follows').upsert({
      'follower_id': currentUserId,
      'following_id': targetUserId,
    }, onConflict: 'follower_id,following_id');
  }

  Future<void> unfollowUser(String currentUserId, String targetUserId) async {
    await _client
        .from('follows')
        .delete()
        .eq('follower_id', currentUserId)
        .eq('following_id', targetUserId);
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
