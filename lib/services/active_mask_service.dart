import '../models/user_model.dart';
import 'local_mask_library.dart';
import 'storage_service.dart';

class ActiveMaskRuntime {
  const ActiveMaskRuntime({
    required this.maskId,
    required this.localBundleDir,
    required this.name,
  });

  final String maskId;
  final String localBundleDir;
  final String name;
}

class ActiveMaskException implements Exception {
  const ActiveMaskException(this.message);

  final String message;

  @override
  String toString() => message;
}

class ActiveMaskService {
  ActiveMaskService({
    StorageService? storageService,
    LocalMaskLibrary? localMaskLibrary,
  }) : _storageService = storageService ?? StorageService(),
       _localMaskLibrary = localMaskLibrary ?? const LocalMaskLibrary();

  final StorageService _storageService;
  final LocalMaskLibrary _localMaskLibrary;

  Future<ActiveMaskRuntime> resolveActiveMask(
    ActiveFixedMask activeMask,
  ) async {
    try {
      final cached = await _localMaskLibrary.findById(activeMask.maskId);
      if (cached != null) {
        final validation = await _localMaskLibrary.validateBundle(cached);
        if (validation.isValid) {
          return ActiveMaskRuntime(
            maskId: cached.maskId,
            localBundleDir: cached.bundleDir,
            name: activeMask.name,
          );
        }
      }

      final downloaded = await _storageService.downloadActiveMaskBundle(
        userId: activeMask.userId,
        maskId: activeMask.maskId,
        storagePrefix: activeMask.bundleStoragePrefix,
        identityId: activeMask.identityId,
      );
      return ActiveMaskRuntime(
        maskId: downloaded.maskId,
        localBundleDir: downloaded.bundleDir,
        name: activeMask.name,
      );
    } on ActiveMaskException {
      rethrow;
    } catch (e) {
      throw ActiveMaskException(e.toString());
    }
  }
}
