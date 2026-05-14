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
      required String apiKey,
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
    required String gptImageApiKey,
    required MaskPromptSelection selection,
    required SaveActiveMaskRecordCallback saveActiveMask,
    SaveIdentityScopedMaskRecordCallback? saveIdentityScopedMask,
    ActiveMaskCreationStatusChanged? onStatus,
  }) async {
    final apiKey = gptImageApiKey.trim();
    if (apiKey.isEmpty) {
      throw const GeminiFrontMaskException('GPT_IMAGE_API_KEY가 비어 있습니다.');
    }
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

    onStatus?.call('GPT Image 요청 준비 중');
    final tempRoot = await _temporaryDirectory();
    final runDirectory = Directory(
      p.join(
        tempRoot.path,
        'maskon_required_mask_${DateTime.now().millisecondsSinceEpoch}',
      ),
    );
    final categoryPrompt = buildMaskCategoryPrompt(selection);
    final generated = await _generate(
      apiKey: apiKey,
      userPrompt: categoryPrompt,
      outputDirectory: runDirectory,
      onStatus: onStatus,
    );

    onStatus?.call('로컬 마스크 번들 생성 중');
    final maskId = _localMaskLibrary.newMaskId();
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
          )
        : await saveActiveMask(
            maskId: entry.maskId,
            name: defaultMaskName,
            bundleStoragePrefix: uploaded.bundleStoragePrefix,
            sourceImageStoragePath: uploaded.sourceImageStoragePath,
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

  Future<GeminiGeneratedFrontMask> _generate({
    required String apiKey,
    required String userPrompt,
    required Directory outputDirectory,
    GeminiStatusChanged? onStatus,
  }) {
    final callback = _generateFrontMask;
    if (callback != null) {
      return callback(
        apiKey: apiKey,
        userPrompt: userPrompt,
        outputDirectory: outputDirectory,
        onStatus: onStatus,
      );
    }
    return _geminiClient.generateFrontMask(
      apiKey: apiKey,
      userPrompt: userPrompt,
      outputDirectory: outputDirectory,
      onStatus: onStatus,
    );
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
