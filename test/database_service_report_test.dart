import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:maskon/services/database_service.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

void main() {
  group('DatabaseService.reportPost', () {
    test('inserts a report without an upsert conflict target', () async {
      final call = await _startReportCall(statusCode: HttpStatus.created);

      await call.future;
      final request = await call.request;

      expect(request.method, 'POST');
      expect(request.uri.path, '/rest/v1/post_reports');
      expect(request.uri.queryParameters, isNot(contains('on_conflict')));
      expect(jsonDecode(request.body), {
        'post_id': 'post-1',
        'reporter_id': 'user-1',
        'reason': 'inappropriate',
      });
    });

    test('treats duplicate reports as already accepted', () async {
      final call = await _startReportCall(
        statusCode: HttpStatus.conflict,
        responseBody: jsonEncode({
          'code': '23505',
          'message': 'duplicate key value violates unique constraint',
          'details': null,
          'hint': null,
        }),
      );

      await call.future;
    });

    test('still surfaces non-duplicate PostgREST failures', () async {
      final call = await _startReportCall(
        statusCode: HttpStatus.notFound,
        responseBody: jsonEncode({
          'code': 'PGRST205',
          'message': "Could not find the table 'public.post_reports'",
          'details': null,
          'hint': null,
        }),
      );

      await expectLater(
        call.future,
        throwsA(
          isA<PostgrestException>().having(
            (error) => error.code,
            'code',
            'PGRST205',
          ),
        ),
      );
    });
  });

  group('DatabaseService.deletePost', () {
    test('requests deleted row data before storage cleanup', () async {
      final call = await _startDeleteCall(
        responseBody: jsonEncode([
          {'post_id': 'post-1'},
        ]),
      );

      final deleted = await call.future;
      final request = await call.request;

      expect(deleted, isTrue);
      expect(request.method, 'DELETE');
      expect(request.uri.path, '/rest/v1/posts');
      expect(request.uri.queryParameters['post_id'], 'eq.post-1');
      expect(request.uri.queryParameters['user_id'], 'eq.user-1');
      expect(request.uri.queryParameters['select'], 'post_id');
    });

    test('returns false when no post row was deleted', () async {
      final call = await _startDeleteCall(responseBody: jsonEncode([]));

      await expectLater(call.future, completion(isFalse));
    });
  });
}

Future<_ReportCall> _startReportCall({
  required int statusCode,
  String responseBody = '',
}) async {
  final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
  final client = SupabaseClient(
    'http://127.0.0.1:${server.port}',
    'anon-key',
    accessToken: () async => 'user-token',
  );

  addTearDown(() async {
    await client.dispose();
    await server.close(force: true);
  });

  final requestFuture = server.first.then((request) async {
    final body = await utf8.decoder.bind(request).join();
    request.response.statusCode = statusCode;
    if (responseBody.isNotEmpty) {
      request.response.headers.contentType = ContentType.json;
      request.response.write(responseBody);
    }
    await request.response.close();
    return _CapturedReportRequest(
      method: request.method,
      uri: request.uri,
      body: body,
    );
  });

  final future = DatabaseService(
    client: client,
  ).reportPost(postId: 'post-1', reporterId: 'user-1');

  return _ReportCall(future: future, request: requestFuture);
}

class _ReportCall {
  _ReportCall({required this.future, required this.request});

  final Future<void> future;
  final Future<_CapturedReportRequest> request;
}

class _CapturedReportRequest {
  _CapturedReportRequest({
    required this.method,
    required this.uri,
    required this.body,
  });

  final String method;
  final Uri uri;
  final String body;
}

Future<_DeleteCall> _startDeleteCall({required String responseBody}) async {
  final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
  final client = SupabaseClient(
    'http://127.0.0.1:${server.port}',
    'anon-key',
    accessToken: () async => 'user-token',
  );

  addTearDown(() async {
    await client.dispose();
    await server.close(force: true);
  });

  final requestFuture = server.first.then((request) async {
    await utf8.decoder.bind(request).join();
    request.response.statusCode = HttpStatus.ok;
    request.response.headers.contentType = ContentType.json;
    request.response.write(responseBody);
    await request.response.close();
    return _CapturedDeleteRequest(method: request.method, uri: request.uri);
  });

  final future = DatabaseService(client: client).deletePost('post-1', 'user-1');

  return _DeleteCall(future: future, request: requestFuture);
}

class _DeleteCall {
  _DeleteCall({required this.future, required this.request});

  final Future<bool> future;
  final Future<_CapturedDeleteRequest> request;
}

class _CapturedDeleteRequest {
  _CapturedDeleteRequest({required this.method, required this.uri});

  final String method;
  final Uri uri;
}
