import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:maskon/models/comment_model.dart';
import 'package:maskon/models/post_model.dart';
import 'package:maskon/services/database_service.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

void main() {
  group('notification delivery wiring', () {
    test('post likes and comments create owner notifications', () {
      final databaseService = File(
        'lib/services/database_service.dart',
      ).readAsStringSync();
      final feedProvider = File(
        'lib/providers/feed_provider.dart',
      ).readAsStringSync();
      final feedScreen = File(
        'lib/screens/feed/feed_screen.dart',
      ).readAsStringSync();
      final postDetailScreen = File(
        'lib/screens/post_detail/post_detail_screen.dart',
      ).readAsStringSync();
      final mainScreen = File(
        'lib/screens/main/main_screen.dart',
      ).readAsStringSync();

      expect(databaseService, contains('NotificationType.like'));
      expect(databaseService, contains('NotificationType.comment'));
      expect(databaseService, contains('_createPostNotificationFromRow'));
      expect(databaseService, contains('getNotificationsOnce'));
      expect(databaseService, contains('recipientUserId: targetPost.userId'));
      expect(databaseService, contains('commentText: comment.text'));
      expect(
        databaseService,
        contains('actorHandle: comment.authorHandle.isNotEmpty'),
      );
      expect(
        postDetailScreen,
        contains('addComment(_post.postId, comment, post: _post)'),
      );
      expect(databaseService, contains("row['user_identity_id'] == null"));
      expect(feedProvider, contains('actorIdentityId'));
      expect(feedScreen, contains('actorIdentityId: currentIdentityId'));
      expect(mainScreen, contains('NotificationBellRefreshSignal.refresh()'));
    });

    test('bell button renders unread notification dot', () {
      final bellButton = File(
        'lib/widgets/notification_bell_button.dart',
      ).readAsStringSync();

      expect(bellButton, contains('hasUnread'));
      expect(bellButton, contains('if (hasUnread)'));
      expect(bellButton, contains('NotificationBellRefreshSignal'));
      expect(bellButton, contains('getNotificationsOnce'));
      expect(bellButton, contains('shape: BoxShape.circle'));
      expect(bellButton, isNot(contains("unreadCount > 9 ? '9+'")));
    });

    test(
      'addComment creates a comment notification from the supplied post',
      () async {
        final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
        final client = SupabaseClient(
          'http://127.0.0.1:${server.port}',
          'anon-key',
          accessToken: () async => 'commenter-token',
        );

        addTearDown(() async {
          await client.dispose();
          await server.close(force: true);
        });

        final requestsFuture = _captureRequests(server, count: 2);
        final post = PostModel(
          postId: 'post-1',
          userId: 'owner-1',
          username: 'owner',
          imageUrl: 'https://example.com/post.jpg',
          createdAt: DateTime.utc(2026, 5, 15),
        );
        final comment = CommentModel(
          commentId: 'comment-1',
          userId: 'commenter-1',
          authorHandle: '@commenter',
          username: '@commenter',
          userProfileUrl: 'https://example.com/commenter.jpg',
          text: 'hello',
          createdAt: DateTime.utc(2026, 5, 15, 1),
        );

        await DatabaseService(
          client: client,
        ).addComment('post-1', comment, post: post);
        final requests = await requestsFuture;

        expect(requests.map((request) => request.uri.path), [
          '/rest/v1/comments',
          '/rest/v1/notifications',
        ]);

        final notificationBody = jsonDecode(requests[1].body);
        expect(notificationBody['type'], 'comment');
        expect(notificationBody['user_id'], 'owner-1');
        expect(notificationBody['from_user_id'], 'commenter-1');
        expect(notificationBody['from_username'], '@commenter');
        expect(notificationBody['comment_text'], 'hello');
        expect(notificationBody['post_id'], 'post-1');
      },
    );
  });
}

Future<List<_CapturedRequest>> _captureRequests(
  HttpServer server, {
  required int count,
}) async {
  final requests = <_CapturedRequest>[];
  await for (final request in server) {
    final body = await utf8.decoder.bind(request).join();
    request.response.statusCode = HttpStatus.created;
    await request.response.close();
    requests.add(_CapturedRequest(uri: request.uri, body: body));
    if (requests.length == count) {
      break;
    }
  }
  return requests;
}

class _CapturedRequest {
  _CapturedRequest({required this.uri, required this.body});

  final Uri uri;
  final String body;
}
