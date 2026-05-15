import 'dart:io';

import 'package:maskon_core/maskon_core.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';

import '../models/user_model.dart';
import 'gemini_image_sheet_client.dart';
import 'local_mask_library.dart';
import 'storage_service.dart';

typedef ActiveMaskCreationStatusChanged = void Function(String status);

typedef GenerateFrontMaskCallback =
    Future<GeminiGeneratedFrontMask> Function({
      required String userPrompt,
      required Directory outputDirectory,
      GeminiStatusChanged? onStatus,
    });

typedef CreateFacePatchBundleCallback =
    Future<FacePatchBundleResult> Function({
      required String frontImagePath,
      required String outputDir,
      required String maskId,
    });

typedef UploadActiveMaskBundleCallback =
    Future<UploadedActiveMaskBundle> Function({
      required String userId,
      required LocalMaskEntry entry,
    });

typedef SaveActiveMaskRecordCallback =
    Future<ActiveFixedMask?> Function({
      required String maskId,
      required String name,
      required String bundleStoragePrefix,
      required String sourceImageStoragePath,
      required String profileImageUrl,
    });

typedef SaveIdentityScopedMaskRecordCallback =
    Future<ActiveFixedMask?> Function({
      required String userId,
      required String identityId,
      required String identityHandle,
      required String maskId,
      required String name,
      required String bundleStoragePrefix,
      required String sourceImageStoragePath,
      required String profileImageUrl,
    });

class ActiveMaskCreationException implements Exception {
  const ActiveMaskCreationException(this.message);

  final String message;

  @override
  String toString() => message;
}

class ActiveMaskCreationService {
  ActiveMaskCreationService({
    GeminiFrontMaskClient? geminiClient,
    LocalMaskLibrary? localMaskLibrary,
    StorageService? storageService,
    FacePatchBundleBridge? bundleBridge,
    Future<Directory> Function()? tempDirectoryFactory,
    GenerateFrontMaskCallback? generateFrontMask,
    CreateFacePatchBundleCallback? createFacePatchBundle,
    UploadActiveMaskBundleCallback? uploadActiveMaskBundle,
  }) : _geminiClient = geminiClient ?? GeminiFrontMaskClient(),
       _localMaskLibrary = localMaskLibrary ?? const LocalMaskLibrary(),
       _storageService = storageService,
       _bundleBridge =
           bundleBridge ?? const MethodChannelFacePatchBundleBridge(),
       _tempDirectoryFactory = tempDirectoryFactory,
       _generateFrontMask = generateFrontMask,
       _createFacePatchBundle = createFacePatchBundle,
       _uploadActiveMaskBundle = uploadActiveMaskBundle;

  static const String defaultMaskName = '가입 마스크';
  static const String maskGenerationStatus = '마스크 생성 중';

  final GeminiFrontMaskClient _geminiClient;
  final LocalMaskLibrary _localMaskLibrary;
  final StorageService? _storageService;
  final FacePatchBundleBridge _bundleBridge;
  final Future<Directory> Function()? _tempDirectoryFactory;
  final GenerateFrontMaskCallback? _generateFrontMask;
  final CreateFacePatchBundleCallback? _createFacePatchBundle;
  final UploadActiveMaskBundleCallback? _uploadActiveMaskBundle;

  Future<ActiveFixedMask> createActiveMask({
    required String userId,
    String? identityId,
    String? identityHandle,
    required MaskPromptSelection selection,
    required SaveActiveMaskRecordCallback saveActiveMask,
    SaveIdentityScopedMaskRecordCallback? saveIdentityScopedMask,
    ActiveMaskCreationStatusChanged? onStatus,
  }) async {
    if (userId.isEmpty) {
      throw const ActiveMaskCreationException('로그인 정보를 확인할 수 없습니다.');
    }

    final scopedIdentityId = identityId?.trim();
    final scopedIdentityHandle = identityHandle?.trim();
    final hasIdentityScope =
        scopedIdentityId != null && scopedIdentityId.isNotEmpty;
    if (!hasIdentityScope &&
        scopedIdentityHandle != null &&
        scopedIdentityHandle.isNotEmpty) {
      throw const ActiveMaskCreationException(
        'identityId is required when identityHandle is provided.',
      );
    }
    if (hasIdentityScope &&
        (scopedIdentityHandle == null || scopedIdentityHandle.isEmpty)) {
      throw const ActiveMaskCreationException(
        'identityHandle is required when identityId is provided.',
      );
    }
    if (hasIdentityScope && saveIdentityScopedMask == null) {
      throw const ActiveMaskCreationException(
        'identity-scoped masks require an identity-aware save callback.',
      );
    }

    onStatus?.call(maskGenerationStatus);
    final maskId = _localMaskLibrary.newMaskId();
    final tempRoot = await _temporaryDirectory();
    final runDirectory = Directory(
      p.join(
        tempRoot.path,
        'maskon_required_mask_${DateTime.now().millisecondsSinceEpoch}',
      ),
    );
    final categoryPrompt = buildMaskCategoryPrompt(selection);
    final generated = await _generate(
      userPrompt: categoryPrompt,
      outputDirectory: runDirectory,
      onStatus: _maskGenerationStatus(onStatus),
      clientRequestId: maskId,
      identityId: scopedIdentityId,
      identityHandle: scopedIdentityHandle,
    );

    return _finishActiveMask(
      generated: generated,
      maskId: maskId,
      userId: userId,
      scopedIdentityId: scopedIdentityId,
      scopedIdentityHandle: scopedIdentityHandle,
      saveActiveMask: saveActiveMask,
      saveIdentityScopedMask: saveIdentityScopedMask,
      onStatus: onStatus,
    );
  }

  Future<ActiveFixedMask?> resumeLatestActiveMask({
    required String userId,
    String? identityId,
    String? identityHandle,
    required SaveActiveMaskRecordCallback saveActiveMask,
    SaveIdentityScopedMaskRecordCallback? saveIdentityScopedMask,
    ActiveMaskCreationStatusChanged? onStatus,
  }) async {
    if (userId.isEmpty) {
      throw const ActiveMaskCreationException('로그인 정보를 확인할 수 없습니다.');
    }

    final scopedIdentityId = identityId?.trim();
    final scopedIdentityHandle = identityHandle?.trim();
    final hasIdentityScope =
        scopedIdentityId != null && scopedIdentityId.isNotEmpty;
    if (hasIdentityScope &&
        (scopedIdentityHandle == null || scopedIdentityHandle.isEmpty)) {
      throw const ActiveMaskCreationException(
        'identityHandle is required when identityId is provided.',
      );
    }
    if (hasIdentityScope && saveIdentityScopedMask == null) {
      throw const ActiveMaskCreationException(
        'identity-scoped masks require an identity-aware save callback.',
      );
    }

    onStatus?.call(maskGenerationStatus);
    final tempRoot = await _temporaryDirectory();
    final runDirectory = Directory(
      p.join(
        tempRoot.path,
        'maskon_resume_mask_${DateTime.now().millisecondsSinceEpoch}',
      ),
    );
    final generated = await _geminiClient.resumeLatestFrontMask(
      outputDirectory: runDirectory,
      onStatus: _maskGenerationStatus(onStatus),
      identityId: scopedIdentityId,
    );
    if (generated == null) return null;

    final maskId = _resumeMaskId(generated.clientRequestId);
    return _finishActiveMask(
      generated: generated,
      maskId: maskId,
      userId: userId,
      scopedIdentityId: scopedIdentityId,
      scopedIdentityHandle: scopedIdentityHandle,
      saveActiveMask: saveActiveMask,
      saveIdentityScopedMask: saveIdentityScopedMask,
      onStatus: onStatus,
    );
  }

  Future<ActiveFixedMask> _finishActiveMask({
    required GeminiGeneratedFrontMask generated,
    required String maskId,
    required String userId,
    required String? scopedIdentityId,
    required String? scopedIdentityHandle,
    required SaveActiveMaskRecordCallback saveActiveMask,
    required SaveIdentityScopedMaskRecordCallback? saveIdentityScopedMask,
    ActiveMaskCreationStatusChanged? onStatus,
  }) async {
    final hasIdentityScope =
        scopedIdentityId != null && scopedIdentityId.isNotEmpty;
    onStatus?.call('로컬 마스크 번들 생성 중');
    final bundleDir = await _localMaskLibrary.createBundleDirectory(maskId);
    final result = await _createBundle(
      frontImagePath: generated.frontMaskFile.path,
      outputDir: bundleDir.path,
      maskId: maskId,
    );
    final entry = await _localMaskLibrary.saveMetadata(
      maskId: result.maskId,
      bundleDir: result.bundleDir,
      name: defaultMaskName,
      sourceImagePath: p.join(
        result.bundleDir,
        LocalMaskLibrary.faceImageFileName,
      ),
      identityId: scopedIdentityId,
      identityHandle: scopedIdentityHandle,
    );

    onStatus?.call('마스크 번들 업로드 중');
    final uploaded = await _upload(userId: userId, entry: entry);

    onStatus?.call('고정 마스크 등록 중');
    final activeMask = hasIdentityScope
        ? await saveIdentityScopedMask!(
            userId: userId,
            identityId: scopedIdentityId,
            identityHandle: scopedIdentityHandle!,
            maskId: entry.maskId,
            name: defaultMaskName,
            bundleStoragePrefix: uploaded.bundleStoragePrefix,
            sourceImageStoragePath: uploaded.sourceImageStoragePath,
            profileImageUrl: uploaded.profileImageUrl,
          )
        : await saveActiveMask(
            maskId: entry.maskId,
            name: defaultMaskName,
            bundleStoragePrefix: uploaded.bundleStoragePrefix,
            sourceImageStoragePath: uploaded.sourceImageStoragePath,
            profileImageUrl: uploaded.profileImageUrl,
          );
    if (activeMask == null) {
      throw const ActiveMaskCreationException('고정 마스크 등록에 실패했습니다.');
    }
    onStatus?.call('고정 마스크 생성 완료');
    return activeMask;
  }

  Future<Directory> _temporaryDirectory() async {
    final factory = _tempDirectoryFactory;
    if (factory != null) {
      final dir = await factory();
      if (!await dir.exists()) {
        await dir.create(recursive: true);
      }
      return dir;
    }
    return getTemporaryDirectory();
  }

  GeminiStatusChanged? _maskGenerationStatus(
    ActiveMaskCreationStatusChanged? onStatus,
  ) {
    if (onStatus == null) return null;
    return (_) => onStatus(maskGenerationStatus);
  }

  Future<GeminiGeneratedFrontMask> _generate({
    required String userPrompt,
    required Directory outputDirectory,
    GeminiStatusChanged? onStatus,
    String? clientRequestId,
    String? identityId,
    String? identityHandle,
  }) {
    final callback = _generateFrontMask;
    if (callback != null) {
      return callback(
        userPrompt: userPrompt,
        outputDirectory: outputDirectory,
        onStatus: onStatus,
      );
    }
    return _geminiClient.generateFrontMask(
      userPrompt: userPrompt,
      outputDirectory: outputDirectory,
      onStatus: onStatus,
      clientRequestId: clientRequestId,
      identityId: identityId,
      identityHandle: identityHandle,
    );
  }

  String _resumeMaskId(String? clientRequestId) {
    if (clientRequestId != null && clientRequestId.startsWith('local_')) {
      return clientRequestId;
    }
    return _localMaskLibrary.newMaskId();
  }

  Future<FacePatchBundleResult> _createBundle({
    required String frontImagePath,
    required String outputDir,
    required String maskId,
  }) {
    final callback = _createFacePatchBundle;
    if (callback != null) {
      return callback(
        frontImagePath: frontImagePath,
        outputDir: outputDir,
        maskId: maskId,
      );
    }
    return _bundleBridge.createFacePatchBundle(
      frontImagePath: frontImagePath,
      outputDir: outputDir,
      maskId: maskId,
    );
  }

  Future<UploadedActiveMaskBundle> _upload({
    required String userId,
    required LocalMaskEntry entry,
  }) {
    final callback = _uploadActiveMaskBundle;
    if (callback != null) {
      return callback(userId: userId, entry: entry);
    }
    return (_storageService ?? StorageService()).uploadActiveMaskBundle(
      userId: userId,
      entry: entry,
      identityId: entry.identityId,
    );
  }
}
