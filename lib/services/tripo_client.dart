import 'dart:async';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:path/path.dart' as p;

import 'image_sheet_splitter.dart';

typedef TripoProgressCallback = void Function(TripoProgress progress);

class TripoProgress {
  const TripoProgress(this.message, {this.percent});

  final String message;
  final int? percent;
}

class TripoGeneratedModel {
  const TripoGeneratedModel({
    required this.taskId,
    required this.modelUrl,
    required this.glbFile,
  });

  final String taskId;
  final Uri modelUrl;
  final File glbFile;
}

class TripoException implements Exception {
  const TripoException(this.message);

  final String message;

  @override
  String toString() => message;
}

class TripoClient {
  TripoClient({
    Dio? dio,
    this.pollInterval = const Duration(seconds: 2),
    this.maxPollAttempts = 180,
  }) : _dio =
           dio ??
           Dio(
             BaseOptions(
               baseUrl: 'https://api.tripo3d.ai/v2/openapi',
               connectTimeout: const Duration(seconds: 20),
               receiveTimeout: const Duration(minutes: 3),
             ),
           );

  final Dio _dio;
  final Duration pollInterval;
  final int maxPollAttempts;

  Future<TripoGeneratedModel> generateMaskFromViews({
    required String apiKey,
    required List<MaskSheetPart> parts,
    required Directory outputDirectory,
    TripoProgressCallback? onProgress,
  }) async {
    final normalizedKey = apiKey.trim();
    if (normalizedKey.isEmpty) {
      throw const TripoException('TRIPO_API_KEY가 비어 있습니다. .env에 API 키를 넣어주세요.');
    }

    final filesByView = {for (final part in parts) part.view: part.file};
    final uploadTokens = <String>[];
    for (
      var index = 0;
      index < ImageSheetSplitter.tripoViewOrder.length;
      index++
    ) {
      final view = ImageSheetSplitter.tripoViewOrder[index];
      final file = filesByView[view];
      if (file == null) {
        throw TripoException('${view.koreanLabel} 이미지 파일이 없습니다.');
      }
      onProgress?.call(
        TripoProgress('업로드 ${index + 1}/4 · ${view.koreanLabel}'),
      );
      uploadTokens.add(await _uploadImage(apiKey: normalizedKey, file: file));
    }

    onProgress?.call(const TripoProgress('생성 요청'));
    final taskId = await _createMultiviewTask(
      apiKey: normalizedKey,
      uploadTokens: uploadTokens,
    );

    final modelUrl = await _waitForModelUrl(
      apiKey: normalizedKey,
      taskId: taskId,
      onProgress: onProgress,
    );

    await outputDirectory.create(recursive: true);
    final glbFile = File(p.join(outputDirectory.path, 'tripo_$taskId.glb'));
    onProgress?.call(const TripoProgress('GLB 다운로드'));
    await _dio.downloadUri(modelUrl, glbFile.path);

    return TripoGeneratedModel(
      taskId: taskId,
      modelUrl: modelUrl,
      glbFile: glbFile,
    );
  }

  Future<String> _uploadImage({
    required String apiKey,
    required File file,
  }) async {
    final response = await _dio.post<Object?>(
      '/upload/sts',
      data: FormData.fromMap(<String, Object>{
        'file': await MultipartFile.fromFile(
          file.path,
          filename: p.basename(file.path),
        ),
      }),
      options: Options(headers: _authHeaders(apiKey)),
    );
    final data = _responseData(response.data);
    final token = data['image_token'];
    if (token is! String || token.isEmpty) {
      throw const TripoException('Tripo 업로드 응답에 image_token이 없습니다.');
    }
    return token;
  }

  Future<String> _createMultiviewTask({
    required String apiKey,
    required List<String> uploadTokens,
  }) async {
    final response = await _dio.post<Object?>(
      '/task',
      data: <String, Object>{
        'type': 'multiview_to_model',
        'model_version': 'v3.1-20260211',
        'files': [
          for (final token in uploadTokens)
            <String, String>{'type': 'image', 'file_token': token},
        ],
        'texture': true,
        'pbr': true,
        'texture_quality': 'standard',
        'texture_alignment': 'original_image',
        'orientation': 'default',
      },
      options: Options(
        headers: <String, String>{
          ..._authHeaders(apiKey),
          Headers.contentTypeHeader: Headers.jsonContentType,
        },
      ),
    );
    final data = _responseData(response.data);
    final taskId = data['task_id'];
    if (taskId is! String || taskId.isEmpty) {
      throw const TripoException('Tripo 생성 응답에 task_id가 없습니다.');
    }
    return taskId;
  }

  Future<Uri> _waitForModelUrl({
    required String apiKey,
    required String taskId,
    TripoProgressCallback? onProgress,
  }) async {
    for (var attempt = 0; attempt < maxPollAttempts; attempt++) {
      if (attempt > 0 && pollInterval > Duration.zero) {
        await Future<void>.delayed(pollInterval);
      }

      final response = await _dio.get<Object?>(
        '/task/$taskId',
        options: Options(headers: _authHeaders(apiKey)),
      );
      final data = _responseData(response.data);
      final status = data['status'] as String?;
      final progress = (data['progress'] as num?)?.round();

      if (status == 'queued' || status == 'running') {
        onProgress?.call(
          TripoProgress('Tripo $status ${progress ?? 0}%', percent: progress),
        );
        continue;
      }

      if (status == 'success') {
        onProgress?.call(const TripoProgress('Tripo 생성 완료', percent: 100));
        final output = data['output'];
        if (output is! Map) {
          throw const TripoException('Tripo 결과에 output이 없습니다.');
        }
        final url = _firstString(output, const <String>[
          'model',
          'pbr_model',
          'base_model',
        ]);
        if (url == null) {
          throw const TripoException('Tripo 결과에 다운로드 가능한 모델 URL이 없습니다.');
        }
        return Uri.parse(url);
      }

      if (status == 'failed' ||
          status == 'banned' ||
          status == 'expired' ||
          status == 'cancelled' ||
          status == 'unknown') {
        throw TripoException('Tripo 생성 실패: $status');
      }

      throw TripoException('알 수 없는 Tripo 상태입니다: ${status ?? 'null'}');
    }

    throw const TripoException('Tripo 생성 시간이 너무 오래 걸립니다. 잠시 후 다시 시도해주세요.');
  }

  Map<String, Object?> _responseData(Object? raw) {
    if (raw is! Map) {
      throw const TripoException('Tripo 응답 형식이 올바르지 않습니다.');
    }
    final code = raw['code'];
    if (code is num && code != 0) {
      throw TripoException(
        'Tripo API 오류(code=$code): ${raw['message'] ?? raw['error'] ?? raw}',
      );
    }
    final data = raw['data'];
    if (data is! Map) {
      throw const TripoException('Tripo 응답에 data가 없습니다.');
    }
    return data.map((key, value) => MapEntry(key.toString(), value));
  }

  String? _firstString(Map<dynamic, dynamic> map, List<String> keys) {
    for (final key in keys) {
      final value = map[key];
      if (value is String && value.isNotEmpty) return value;
    }
    return null;
  }

  Map<String, String> _authHeaders(String apiKey) => <String, String>{
    'Authorization': 'Bearer $apiKey',
  };
}
