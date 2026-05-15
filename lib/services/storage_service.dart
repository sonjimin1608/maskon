import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:path/path.dart' as path;
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:uuid/uuid.dart';

import 'local_mask_library.dart';

class UploadedActiveMaskBundle {
  const UploadedActiveMaskBundle({
    required this.bundleStoragePrefix,
    required this.sourceImageStoragePath,
    required this.profileImageUrl,
  });

  final String bundleStoragePrefix;
  final String sourceImageStoragePath;
  final String profileImageUrl;
}

class StorageService {
  static const String _profileBucket = 'profile-images';
  static const String _postBucket = 'post-images';
  static const String _maskBundleBucket = 'mask-bundles';
  static const List<String> _activeMaskRuntimeFiles = <String>[
    LocalMaskLibrary.manifestFileName,
    ...LocalMaskLibrary.requiredRuntimeFiles,
  ];

  StorageService({SupabaseClient? client, LocalMaskLibrary? localMaskLibrary})
    : _client = client ?? Supabase.instance.client,
      _localMaskLibrary = localMaskLibrary ?? const LocalMaskLibrary();

  final SupabaseClient _client;
  final LocalMaskLibrary _localMaskLibrary;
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
    final extension = _fileExtension(videoFile.path, fallback: '.mp4');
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

  Future<UploadedActiveMaskBundle> uploadActiveMaskBundle({
    required String userId,
    required LocalMaskEntry entry,
    String? identityId,
  }) async {
    final validation = await _localMaskLibrary.validateBundle(entry);
    if (!validation.isValid) {
      throw StorageServiceException(validation.errors.join('\n'));
    }

    final prefix = activeMaskBundlePrefix(
      userId: userId,
      identityId: identityId ?? entry.identityId,
      maskId: entry.maskId,
    );
    final bundleDir = Directory(entry.bundleDir);
    final faceImageFile = File(
      path.join(bundleDir.path, LocalMaskLibrary.faceImageFileName),
    );
    for (final name in _activeMaskRuntimeFiles) {
      if (name == LocalMaskLibrary.manifestFileName) continue;
      await _uploadFile(
        bucket: _maskBundleBucket,
        objectPath: '$prefix$name',
        imageFile: File(path.join(bundleDir.path, name)),
        extension: path.extension(name),
        upsert: true,
      );
    }

    await _uploadFile(
      bucket: _maskBundleBucket,
      objectPath: '$prefix${LocalMaskLibrary.manifestFileName}',
      imageFile: File(
        path.join(bundleDir.path, LocalMaskLibrary.manifestFileName),
      ),
      extension: '.json',
      upsert: true,
    );

    final profileImagePath = activeMaskProfileImagePath(
      userId: userId,
      identityId: identityId ?? entry.identityId,
      maskId: entry.maskId,
    );
    await _uploadFile(
      bucket: _profileBucket,
      objectPath: profileImagePath,
      imageFile: faceImageFile,
      extension: '.jpg',
      upsert: true,
    );

    return UploadedActiveMaskBundle(
      bundleStoragePrefix: prefix,
      sourceImageStoragePath: '$prefix${LocalMaskLibrary.faceImageFileName}',
      profileImageUrl: _client.storage
          .from(_profileBucket)
          .getPublicUrl(profileImagePath),
    );
  }

  Future<LocalMaskEntry> downloadActiveMaskBundle({
    required String userId,
    required String maskId,
    required String storagePrefix,
    String? identityId,
  }) async {
    final prefix = _normalizeBundlePrefix(
      storagePrefix.isEmpty
          ? activeMaskBundlePrefix(
              userId: userId,
              identityId: identityId,
              maskId: maskId,
            )
          : storagePrefix,
    );
    final root = await _localMaskLibrary.rootDirectory();
    final targetDir = Directory(path.join(root.path, maskId));
    final tempDir = Directory(path.join(root.path, '$maskId.download'));
    if (await tempDir.exists()) {
      await tempDir.delete(recursive: true);
    }
    await tempDir.create(recursive: true);

    try {
      final manifestBytes = await _downloadObject(
        '$prefix${LocalMaskLibrary.manifestFileName}',
      );
      final manifestFile = File(
        path.join(tempDir.path, LocalMaskLibrary.manifestFileName),
      );
      await manifestFile.writeAsBytes(manifestBytes, flush: true);

      for (final name in _manifestFileNames(manifestBytes)) {
        if (!_isSafeBundleFileName(name)) {
          throw StorageServiceException('Invalid bundle file name: $name');
        }
        final bytes = await _downloadObject('$prefix$name');
        await File(
          path.join(tempDir.path, name),
        ).writeAsBytes(bytes, flush: true);
      }

      final validation = await _localMaskLibrary.validateBundleDirectory(
        tempDir,
        expectedMaskId: maskId,
      );
      if (!validation.isValid) {
        throw StorageServiceException(validation.errors.join('\n'));
      }

      if (await targetDir.exists()) {
        await targetDir.delete(recursive: true);
      }
      await tempDir.rename(targetDir.path);
      return _localMaskLibrary.saveMetadata(
        maskId: maskId,
        bundleDir: targetDir.path,
        name: maskId,
        identityId: identityId,
        sourceImagePath: path.join(
          targetDir.path,
          LocalMaskLibrary.faceImageFileName,
        ),
      );
    } catch (_) {
      if (await tempDir.exists()) {
        await tempDir.delete(recursive: true);
      }
      rethrow;
    }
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

  Future<Uint8List> _downloadObject(String objectPath) async {
    try {
      return await _client.storage.from(_maskBundleBucket).download(objectPath);
    } on StorageException catch (e) {
      throw StorageServiceException(_messageForStorageException(e));
    } catch (_) {
      throw const StorageServiceException('Failed to download mask bundle.');
    }
  }

  List<String> _manifestFileNames(Uint8List manifestBytes) {
    final decoded = jsonDecode(utf8.decode(manifestBytes));
    if (decoded is! Map) {
      throw const StorageServiceException('Invalid mask bundle manifest.');
    }
    final files = decoded['files'];
    if (files is! Map) {
      throw const StorageServiceException('Invalid mask bundle file spec.');
    }
    return files.keys.map((key) => key.toString()).toList(growable: false);
  }

  bool _isSafeBundleFileName(String name) {
    return _activeMaskRuntimeFiles.contains(name) &&
        !name.contains('/') &&
        !name.contains(r'\') &&
        path.basename(name) == name;
  }

  String _normalizeBundlePrefix(String prefix) {
    return prefix.endsWith('/') ? prefix : '$prefix/';
  }

  static String activeMaskBundlePrefix({
    required String userId,
    String? identityId,
    required String maskId,
  }) {
    final scope = identityId?.trim();
    if (scope == null || scope.isEmpty) {
      return '$userId/$maskId/';
    }
    return '$userId/$scope/$maskId/';
  }

  static String activeMaskProfileImagePath({
    required String userId,
    String? identityId,
    required String maskId,
  }) {
    final scope = identityId?.trim();
    if (scope == null || scope.isEmpty) {
      return '$userId/active_masks/$maskId.jpg';
    }
    return '$userId/active_masks/$scope/$maskId.jpg';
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

  String _fileExtension(String filePath, {String fallback = '.jpg'}) {
    final extension = path.extension(filePath);
    return extension.isEmpty ? fallback : extension.toLowerCase();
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
      case '.json':
        return 'application/json';
      case '.bin':
      case '.filamat':
        return 'application/octet-stream';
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
