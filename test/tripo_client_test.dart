import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:maskon/services/image_sheet_splitter.dart';
import 'package:maskon/services/tripo_client.dart';

void main() {
  test(
    'uploads four views, creates task, polls, and downloads model',
    () async {
      final temp = await Directory.systemTemp.createTemp('maskon_tripo_test_');
      addTearDown(() async => temp.delete(recursive: true));

      final fake = _FakeAdapter(<_FakeResponse>[
        _json(<String, Object>{
          'code': 0,
          'data': <String, Object>{'image_token': 'front-token'},
        }),
        _json(<String, Object>{
          'code': 0,
          'data': <String, Object>{'image_token': 'left-token'},
        }),
        _json(<String, Object>{
          'code': 0,
          'data': <String, Object>{'image_token': 'back-token'},
        }),
        _json(<String, Object>{
          'code': 0,
          'data': <String, Object>{'image_token': 'right-token'},
        }),
        _json(<String, Object>{
          'code': 0,
          'data': <String, Object>{'task_id': 'task-1'},
        }),
        _json(<String, Object>{
          'code': 0,
          'data': <String, Object>{
            'task_id': 'task-1',
            'status': 'running',
            'progress': 42,
            'output': <String, Object>{},
          },
        }),
        _json(<String, Object>{
          'code': 0,
          'data': <String, Object>{
            'task_id': 'task-1',
            'status': 'success',
            'progress': 100,
            'output': <String, Object>{
              'model': 'https://download.example/model.glb',
            },
          },
        }),
        _FakeResponse.bytes(Uint8List.fromList(<int>[0x67, 0x6c, 0x62])),
      ]);
      final dio = Dio(BaseOptions(baseUrl: 'https://api.tripo3d.ai/v2/openapi'))
        ..httpClientAdapter = fake;

      final parts = <MaskSheetPart>[
        for (final view in ImageSheetSplitter.tripoViewOrder)
          MaskSheetPart(
            view: view,
            file: await _writeFile(temp, '${view.fileName}.png'),
          ),
      ];
      final progressMessages = <String>[];

      final result = await TripoClient(dio: dio, pollInterval: Duration.zero)
          .generateMaskFromViews(
            apiKey: 'tsk_test',
            parts: parts,
            outputDirectory: Directory('${temp.path}/models'),
            onProgress: (progress) => progressMessages.add(progress.message),
          );

      expect(result.taskId, 'task-1');
      expect(await result.glbFile.readAsBytes(), <int>[0x67, 0x6c, 0x62]);
      expect(progressMessages, contains('Tripo running 42%'));
      expect(
        fake.requests.map((request) => '${request.method} ${request.path}'),
        <String>[
          'POST /upload/sts',
          'POST /upload/sts',
          'POST /upload/sts',
          'POST /upload/sts',
          'POST /task',
          'GET /task/task-1',
          'GET /task/task-1',
          'GET https://download.example/model.glb',
        ],
      );
    },
  );

  test('throws readable error for finalized failure states', () async {
    final temp = await Directory.systemTemp.createTemp(
      'maskon_tripo_failed_test_',
    );
    addTearDown(() async => temp.delete(recursive: true));

    final fake = _FakeAdapter(<_FakeResponse>[
      for (var i = 0; i < 4; i++)
        _json(<String, Object>{
          'code': 0,
          'data': <String, Object>{'image_token': 'token-$i'},
        }),
      _json(<String, Object>{
        'code': 0,
        'data': <String, Object>{'task_id': 'task-2'},
      }),
      _json(<String, Object>{
        'code': 0,
        'data': <String, Object>{
          'task_id': 'task-2',
          'status': 'failed',
          'progress': 0,
          'output': <String, Object>{},
        },
      }),
    ]);
    final dio = Dio(BaseOptions(baseUrl: 'https://api.tripo3d.ai/v2/openapi'))
      ..httpClientAdapter = fake;
    final parts = <MaskSheetPart>[
      for (final view in ImageSheetSplitter.tripoViewOrder)
        MaskSheetPart(
          view: view,
          file: await _writeFile(temp, '${view.fileName}.png'),
        ),
    ];

    expect(
      () => TripoClient(dio: dio, pollInterval: Duration.zero)
          .generateMaskFromViews(
            apiKey: 'tsk_test',
            parts: parts,
            outputDirectory: Directory('${temp.path}/models'),
          ),
      throwsA(
        isA<TripoException>().having(
          (error) => error.message,
          'message',
          contains('failed'),
        ),
      ),
    );
  });
}

Future<File> _writeFile(Directory directory, String name) async {
  final file = File('${directory.path}/$name');
  await file.writeAsBytes(<int>[1, 2, 3], flush: true);
  return file;
}

_FakeResponse _json(Map<String, Object> body) {
  return _FakeResponse.json(body);
}

class _FakeAdapter implements HttpClientAdapter {
  _FakeAdapter(this._responses);

  final List<_FakeResponse> _responses;
  final List<RequestOptions> requests = <RequestOptions>[];

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    requests.add(options);
    final response = _responses.removeAt(0);
    return response.toResponseBody();
  }

  @override
  void close({bool force = false}) {}
}

class _FakeResponse {
  _FakeResponse.json(Map<String, Object> json)
    : body = Uint8List.fromList(utf8.encode(jsonEncode(json))),
      headers = <String, List<String>>{
        Headers.contentTypeHeader: <String>[Headers.jsonContentType],
      };

  _FakeResponse.bytes(this.body) : headers = <String, List<String>>{};

  final Uint8List body;
  final Map<String, List<String>> headers;

  ResponseBody toResponseBody() {
    return ResponseBody(Stream<Uint8List>.value(body), 200, headers: headers);
  }
}
