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
