import 'dart:io';
import 'package:firebase_storage/firebase_storage.dart';
import 'package:uuid/uuid.dart';

class StorageService {
  final FirebaseStorage _storage = FirebaseStorage.instance;
  final Uuid _uuid = const Uuid();

  /// Upload profile image
  Future<String> uploadProfileImage({
    required String userId,
    required File imageFile,
  }) async {
    final ref = _storage.ref().child('profile_images/$userId.jpg');

    await ref.putFile(
      imageFile,
      SettableMetadata(contentType: 'image/jpeg'),
    );

    return await ref.getDownloadURL();
  }

  /// Upload post image
  Future<String> uploadPostImage({
    required String userId,
    required File imageFile,
  }) async {
    final String imageId = _uuid.v4();
    final ref = _storage.ref().child('post_images/$userId/$imageId.jpg');

    await ref.putFile(
      imageFile,
      SettableMetadata(contentType: 'image/jpeg'),
    );

    return await ref.getDownloadURL();
  }

  /// Upload from file path (for camera captures)
  Future<String> uploadFromPath({
    required String userId,
    required String filePath,
    required String folder,
  }) async {
    final File file = File(filePath);
    final String imageId = _uuid.v4();
    final ext = filePath.split('.').last;
    final ref = _storage.ref().child('$folder/$userId/$imageId.$ext');

    await ref.putFile(
      file,
      SettableMetadata(contentType: 'image/$ext'),
    );

    return await ref.getDownloadURL();
  }

  /// Delete image by URL
  Future<void> deleteImage(String imageUrl) async {
    try {
      final ref = _storage.refFromURL(imageUrl);
      await ref.delete();
    } catch (e) {
      // Image might not exist, that's okay
    }
  }
}
