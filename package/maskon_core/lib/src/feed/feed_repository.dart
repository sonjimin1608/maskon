import 'models/comment.dart';
import 'models/feed_page.dart';
import 'models/feed_query.dart';
import 'models/video_post.dart';

abstract class FeedRepository {
  Future<FeedPage> fetchPage(FeedQuery query);
  Future<VideoPost> publish(VideoPost post);
  Future<void> recordView(String postId);
  Future<VideoPost> toggleLike({
    required String postId,
    required String identityId,
  });
  Future<List<Comment>> listComments(String postId);
  Future<Comment> postComment(Comment comment);
}
