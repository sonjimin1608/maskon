import 'package:meta/meta.dart';

@immutable
class Comment {
  const Comment({
    required this.commentId,
    required this.postId,
    required this.authorIdentityId,
    required this.authorHandle,
    required this.body,
    required this.createdAt,
  });

  final String commentId;
  final String postId;
  final String authorIdentityId;
  final String authorHandle;
  final String body;
  final DateTime createdAt;
}
