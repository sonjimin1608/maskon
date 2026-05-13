import 'dart:io';

import 'package:path/path.dart' as path;
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:uuid/uuid.dart';

class StorageService {
  static const String _profileBucket = 'profile-images';
  static const String _postBucket = 'post-images';

  final SupabaseClient _client = Supabase.instance.client;
  final Uuid _uuid = const Uuid();

  Future<String> uploadProfileImage({
    required String userId,
    required File imageFile,
  }) async {
    final extension = _fileExtension(imageFile.path);
    final objectPath = '$userId/profile$extension';

    await _uploadFile(
      bucket: _profileBucket,
      objectPath: objectPath,
      imageFile: imageFile,
      extension: extension,
      upsert: true,
    );

    return _client.storage.from(_profileBucket).getPublicUrl(objectPath);
  }

  Future<String> uploadPostImage({
    required String userId,
    required File imageFile,
  }) async {
    final extension = _fileExtension(imageFile.path);
    final objectPath = '$userId/${_uuid.v4()}$extension';

    await _uploadFile(
      bucket: _postBucket,
      objectPath: objectPath,
      imageFile: imageFile,
      extension: extension,
      upsert: true,
    );

    return _client.storage.from(_postBucket).getPublicUrl(objectPath);
  }

  Future<String> uploadPostVideo({
    required String userId,
    required File videoFile,
  }) async {
    final extension = _fileExtension(videoFile.path);
    final objectPath = '$userId/${_uuid.v4()}$extension';

    await _uploadFile(
      bucket: _postBucket,
      objectPath: objectPath,
      imageFile: videoFile,
      extension: extension,
      upsert: true,
    );

    return _client.storage.from(_postBucket).getPublicUrl(objectPath);
  }

  Future<String> uploadFromPath({
    required String userId,
    required String filePath,
    required String folder,
  }) async {
    if (folder != _profileBucket && folder != _postBucket) {
      throw const StorageServiceException('지원하지 않는 이미지 저장소입니다.');
    }

    final file = File(filePath);
    final extension = _fileExtension(filePath);
    final objectPath = '$userId/${_uuid.v4()}$extension';

    await _uploadFile(
      bucket: folder,
      objectPath: objectPath,
      imageFile: file,
      extension: extension,
      upsert: true,
    );

    return _client.storage.from(folder).getPublicUrl(objectPath);
  }

  Future<void> deleteImage(String imageUrl) async {
    try {
      final uri = Uri.parse(imageUrl);
      final segments = uri.pathSegments;
      final objectIndex = segments.indexOf('object');

      if (objectIndex == -1 || objectIndex + 3 > segments.length) {
        return;
      }

      final bucket = segments[objectIndex + 2];
      final objectPath = segments.sublist(objectIndex + 3).join('/');

      if (bucket.isEmpty || objectPath.isEmpty) {
        return;
      }

      await _client.storage.from(bucket).remove([objectPath]);
    } catch (_) {
      // Ignore stale or malformed URLs.
    }
  }

  Future<void> _uploadFile({
    required String bucket,
    required String objectPath,
    required File imageFile,
    required String extension,
    required bool upsert,
  }) async {
    try {
      await _client.storage
          .from(bucket)
          .upload(
            objectPath,
            imageFile,
            fileOptions: FileOptions(
              contentType: _contentTypeForExtension(extension),
              cacheControl: '3600',
              upsert: upsert,
            ),
          );
    } on StorageException catch (e) {
      throw StorageServiceException(_messageForStorageException(e));
    } on FileSystemException {
      throw const StorageServiceException('이미지 파일을 읽을 수 없습니다. 다시 선택해 주세요.');
    } catch (_) {
      throw const StorageServiceException('이미지를 업로드하지 못했습니다. 잠시 후 다시 시도해 주세요.');
    }
  }

  String _messageForStorageException(StorageException exception) {
    final statusCode = exception.statusCode;
    final error = exception.error?.toLowerCase() ?? '';
    final message = exception.message.toLowerCase();

    if (statusCode == '404' ||
        error.contains('bucket') ||
        message.contains('bucket not found')) {
      return '이미지 저장소가 준비되지 않았습니다. 잠시 후 다시 시도해 주세요.';
    }

    if (statusCode == '401' || statusCode == '403') {
      return '이미지를 업로드할 권한이 없습니다. 다시 로그인한 뒤 시도해 주세요.';
    }

    if (statusCode == '413' ||
        error.contains('entity too large') ||
        message.contains('too large')) {
      return '이미지 파일이 너무 큽니다. 더 작은 이미지를 선택해 주세요.';
    }

    if (statusCode == '415' ||
        error.contains('mime') ||
        message.contains('mime') ||
        message.contains('type')) {
      return '지원하지 않는 이미지 형식입니다. JPG, PNG, WEBP 이미지를 선택해 주세요.';
    }

    if (message.contains('row-level security') ||
        message.contains('violates row-level security') ||
        message.contains('rls')) {
      return '이미지를 업로드할 권한이 없습니다. 다시 로그인한 뒤 시도해 주세요.';
    }

    return '이미지를 업로드하지 못했습니다. 잠시 후 다시 시도해 주세요.';
  }

  String _fileExtension(String filePath) {
    final extension = path.extension(filePath);
    return extension.isEmpty ? '.jpg' : extension.toLowerCase();
  }

  String _contentTypeForExtension(String extension) {
    switch (extension.toLowerCase()) {
      case '.png':
        return 'image/png';
      case '.webp':
        return 'image/webp';
      case '.gif':
        return 'image/gif';
      case '.heic':
        return 'image/heic';
      case '.mp4':
        return 'video/mp4';
      case '.mov':
        return 'video/quicktime';
      case '.m4v':
        return 'video/x-m4v';
      case '.webm':
        return 'video/webm';
      case '.jpeg':
      case '.jpg':
      default:
        return 'image/jpeg';
    }
  }
}

class StorageServiceException implements Exception {
  const StorageServiceException(this.message);

  final String message;

  @override
  String toString() => message;
}
