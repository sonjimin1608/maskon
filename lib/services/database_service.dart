import 'package:cloud_firestore/cloud_firestore.dart';
import '../models/post_model.dart';
import '../models/comment_model.dart';
import '../models/user_model.dart';
import '../models/notification_model.dart';

class DatabaseService {
  final FirebaseFirestore _firestore = FirebaseFirestore.instance;

  // ─── Posts ───

  /// Create a new post
  Future<void> createPost(PostModel post) async {
    await _firestore.collection('posts').doc(post.postId).set(post.toFirestore());

    // Increment user's post count
    await _firestore.collection('users').doc(post.userId).update({
      'postCount': FieldValue.increment(1),
    });
  }

  /// Get feed posts (all posts, ordered by time; in production, filter by following)
  Stream<List<PostModel>> getFeedPosts({int limit = 20}) {
    return _firestore
        .collection('posts')
        .orderBy('createdAt', descending: true)
        .limit(limit)
        .snapshots()
        .map((snapshot) =>
            snapshot.docs.map((doc) => PostModel.fromFirestore(doc)).toList());
  }

  /// Get paginated feed posts
  Future<List<PostModel>> getFeedPostsPaginated({
    int limit = 20,
    DocumentSnapshot? lastDoc,
  }) async {
    Query query = _firestore
        .collection('posts')
        .orderBy('createdAt', descending: true)
        .limit(limit);

    if (lastDoc != null) {
      query = query.startAfterDocument(lastDoc);
    }

    final snapshot = await query.get();
    return snapshot.docs.map((doc) => PostModel.fromFirestore(doc)).toList();
  }

  /// Get posts by a specific user
  Stream<List<PostModel>> getUserPosts(String userId) {
    return _firestore
        .collection('posts')
        .where('userId', isEqualTo: userId)
        .orderBy('createdAt', descending: true)
        .snapshots()
        .map((snapshot) =>
            snapshot.docs.map((doc) => PostModel.fromFirestore(doc)).toList());
  }

  /// Get a single post
  Future<PostModel?> getPost(String postId) async {
    final doc = await _firestore.collection('posts').doc(postId).get();
    if (!doc.exists) return null;
    return PostModel.fromFirestore(doc);
  }

  /// Delete a post
  Future<void> deletePost(String postId, String userId) async {
    await _firestore.collection('posts').doc(postId).delete();
    await _firestore.collection('users').doc(userId).update({
      'postCount': FieldValue.increment(-1),
    });
  }

  // ─── Likes ───

  /// Toggle like on a post
  Future<bool> toggleLike(String postId, String userId) async {
    final postRef = _firestore.collection('posts').doc(postId);
    final doc = await postRef.get();

    if (!doc.exists) return false;

    final likes = List<String>.from(doc.data()?['likes'] ?? []);
    final bool isLiked = likes.contains(userId);

    if (isLiked) {
      await postRef.update({
        'likes': FieldValue.arrayRemove([userId]),
        'likeCount': FieldValue.increment(-1),
      });
    } else {
      await postRef.update({
        'likes': FieldValue.arrayUnion([userId]),
        'likeCount': FieldValue.increment(1),
      });
    }

    return !isLiked; // Returns whether the post is now liked
  }

  // ─── Comments ───

  /// Add a comment
  Future<void> addComment(String postId, CommentModel comment) async {
    await _firestore
        .collection('posts')
        .doc(postId)
        .collection('comments')
        .doc(comment.commentId)
        .set(comment.toFirestore());

    await _firestore.collection('posts').doc(postId).update({
      'commentCount': FieldValue.increment(1),
    });
  }

  /// Get comments for a post
  Stream<List<CommentModel>> getComments(String postId) {
    return _firestore
        .collection('posts')
        .doc(postId)
        .collection('comments')
        .orderBy('createdAt', descending: false)
        .snapshots()
        .map((snapshot) =>
            snapshot.docs.map((doc) => CommentModel.fromFirestore(doc)).toList());
  }

  /// Delete a comment
  Future<void> deleteComment(String postId, String commentId) async {
    await _firestore
        .collection('posts')
        .doc(postId)
        .collection('comments')
        .doc(commentId)
        .delete();

    await _firestore.collection('posts').doc(postId).update({
      'commentCount': FieldValue.increment(-1),
    });
  }

  // ─── Follow System ───

  /// Follow a user
  Future<void> followUser(String currentUserId, String targetUserId) async {
    final batch = _firestore.batch();

    // Add to following
    batch.set(
      _firestore
          .collection('following')
          .doc(currentUserId)
          .collection('userFollowing')
          .doc(targetUserId),
      {'followedAt': Timestamp.now()},
    );

    // Add to followers
    batch.set(
      _firestore
          .collection('followers')
          .doc(targetUserId)
          .collection('userFollowers')
          .doc(currentUserId),
      {'followedAt': Timestamp.now()},
    );

    // Update counts
    batch.update(
      _firestore.collection('users').doc(currentUserId),
      {'following': FieldValue.increment(1)},
    );
    batch.update(
      _firestore.collection('users').doc(targetUserId),
      {'followers': FieldValue.increment(1)},
    );

    await batch.commit();
  }

  /// Unfollow a user
  Future<void> unfollowUser(String currentUserId, String targetUserId) async {
    final batch = _firestore.batch();

    batch.delete(
      _firestore
          .collection('following')
          .doc(currentUserId)
          .collection('userFollowing')
          .doc(targetUserId),
    );

    batch.delete(
      _firestore
          .collection('followers')
          .doc(targetUserId)
          .collection('userFollowers')
          .doc(currentUserId),
    );

    batch.update(
      _firestore.collection('users').doc(currentUserId),
      {'following': FieldValue.increment(-1)},
    );
    batch.update(
      _firestore.collection('users').doc(targetUserId),
      {'followers': FieldValue.increment(-1)},
    );

    await batch.commit();
  }

  /// Check if following
  Future<bool> isFollowing(String currentUserId, String targetUserId) async {
    final doc = await _firestore
        .collection('following')
        .doc(currentUserId)
        .collection('userFollowing')
        .doc(targetUserId)
        .get();
    return doc.exists;
  }

  /// Get followers list
  Stream<List<String>> getFollowers(String userId) {
    return _firestore
        .collection('followers')
        .doc(userId)
        .collection('userFollowers')
        .snapshots()
        .map((snapshot) => snapshot.docs.map((doc) => doc.id).toList());
  }

  /// Get following list
  Stream<List<String>> getFollowing(String userId) {
    return _firestore
        .collection('following')
        .doc(userId)
        .collection('userFollowing')
        .snapshots()
        .map((snapshot) => snapshot.docs.map((doc) => doc.id).toList());
  }

  // ─── Search ───

  /// Search users by username
  Future<List<UserModel>> searchUsers(String query) async {
    if (query.isEmpty) return [];

    final snapshot = await _firestore
        .collection('users')
        .where('username', isGreaterThanOrEqualTo: query.toLowerCase())
        .where('username', isLessThanOrEqualTo: '${query.toLowerCase()}\uf8ff')
        .limit(20)
        .get();

    return snapshot.docs.map((doc) => UserModel.fromFirestore(doc)).toList();
  }

  /// Get explore posts (popular posts)
  Future<List<PostModel>> getExplorePosts({int limit = 30}) async {
    final snapshot = await _firestore
        .collection('posts')
        .orderBy('likeCount', descending: true)
        .limit(limit)
        .get();

    return snapshot.docs.map((doc) => PostModel.fromFirestore(doc)).toList();
  }

  // ─── Notifications ───

  /// Add a notification
  Future<void> addNotification(String toUserId, NotificationModel notification) async {
    await _firestore
        .collection('notifications')
        .doc(toUserId)
        .collection('userNotifications')
        .doc(notification.notificationId)
        .set(notification.toFirestore());
  }

  /// Get notifications
  Stream<List<NotificationModel>> getNotifications(String userId) {
    return _firestore
        .collection('notifications')
        .doc(userId)
        .collection('userNotifications')
        .orderBy('createdAt', descending: true)
        .limit(50)
        .snapshots()
        .map((snapshot) => snapshot.docs
            .map((doc) => NotificationModel.fromFirestore(doc))
            .toList());
  }

  /// Mark notification as read
  Future<void> markNotificationRead(String userId, String notificationId) async {
    await _firestore
        .collection('notifications')
        .doc(userId)
        .collection('userNotifications')
        .doc(notificationId)
        .update({'read': true});
  }

  /// Mark all notifications as read
  Future<void> markAllNotificationsRead(String userId) async {
    final snapshot = await _firestore
        .collection('notifications')
        .doc(userId)
        .collection('userNotifications')
        .where('read', isEqualTo: false)
        .get();

    final batch = _firestore.batch();
    for (final doc in snapshot.docs) {
      batch.update(doc.reference, {'read': true});
    }
    await batch.commit();
  }

  // ─── User ───

  /// Get user stream
  Stream<UserModel?> getUserStream(String userId) {
    return _firestore
        .collection('users')
        .doc(userId)
        .snapshots()
        .map((doc) => doc.exists ? UserModel.fromFirestore(doc) : null);
  }
}
