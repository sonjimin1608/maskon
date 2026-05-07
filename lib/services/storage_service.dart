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

    await _client.storage
        .from(_profileBucket)
        .upload(
          objectPath,
          imageFile,
          fileOptions: FileOptions(
            contentType: _contentTypeForExtension(extension),
            cacheControl: '3600',
            upsert: true,
          ),
        );

    return _client.storage.from(_profileBucket).getPublicUrl(objectPath);
  }

  Future<String> uploadPostImage({
    required String userId,
    required File imageFile,
  }) async {
    final extension = _fileExtension(imageFile.path);
    final objectPath = '$userId/${_uuid.v4()}$extension';

    await _client.storage
        .from(_postBucket)
        .upload(
          objectPath,
          imageFile,
          fileOptions: FileOptions(
            contentType: _contentTypeForExtension(extension),
            cacheControl: '3600',
            upsert: true,
          ),
        );

    return _client.storage.from(_postBucket).getPublicUrl(objectPath);
  }

  Future<String> uploadFromPath({
    required String userId,
    required String filePath,
    required String folder,
  }) async {
    final file = File(filePath);
    final extension = _fileExtension(filePath);
    final objectPath = '$userId/${_uuid.v4()}$extension';

    await _client.storage
        .from(folder)
        .upload(
          objectPath,
          file,
          fileOptions: FileOptions(
            contentType: _contentTypeForExtension(extension),
            cacheControl: '3600',
            upsert: true,
          ),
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
      case '.jpeg':
      case '.jpg':
      default:
        return 'image/jpeg';
    }
  }
}
