import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:maskon/models/user_model.dart';
import 'package:maskon/services/active_mask_creation_service.dart';
import 'package:maskon/services/gemini_image_sheet_client.dart';
import 'package:maskon/services/local_mask_library.dart';
import 'package:maskon/services/storage_service.dart';
import 'package:maskon_core/maskon_core.dart';
import 'package:path/path.dart' as p;

void main() {
  late Directory tempRoot;

  setUp(() async {
    tempRoot = await Directory.systemTemp.createTemp(
      'maskon_active_mask_test_',
    );
  });

  tearDown(() async {
    if (await tempRoot.exists()) {
      await tempRoot.delete(recursive: true);
    }
  });

  test('uploads generated bundle before saving active fixed mask', () async {
    final events = <String>[];
    final library = LocalMaskLibrary(
      rootDirectoryFactory: () async =>
          Directory(p.join(tempRoot.path, 'generated')),
    );
    final service = ActiveMaskCreationService(
      localMaskLibrary: library,
      tempDirectoryFactory: () async => Directory(p.join(tempRoot.path, 'tmp')),
      generateFrontMask:
          ({
            required apiKey,
            required userPrompt,
            required outputDirectory,
            onStatus,
          }) async {
            events.add('gptImage');
            await outputDirectory.create(recursive: true);
            final image = File(p.join(outputDirectory.path, 'front.png'));
            await image.writeAsBytes(<int>[1, 2, 3], flush: true);
            return GeminiGeneratedFrontMask(
              model: 'test-model',
              prompt: userPrompt,
              frontMaskFile: image,
            );
          },
      createFacePatchBundle:
          ({
            required frontImagePath,
            required outputDir,
            required maskId,
          }) async {
            events.add('bundle');
            await _writeBundleFiles(outputDir, maskId);
            return FacePatchBundleResult(
              maskId: maskId,
              bundleDir: outputDir,
              files: const <String>['mask.bundle.json'],
            );
          },
      uploadActiveMaskBundle: ({required userId, required entry}) async {
        events.add('upload');
        expect(userId, 'user-1');
        expect(entry.sourceImagePath, endsWith('mask.face.jpg'));
        return UploadedActiveMaskBundle(
          bundleStoragePrefix: '$userId/${entry.maskId}/',
          sourceImageStoragePath: '$userId/${entry.maskId}/mask.face.jpg',
        );
      },
    );

    final activeMask = await service.createActiveMask(
      userId: 'user-1',
      gptImageApiKey: 'openai-key',
      selection: _sampleSelection(),
      saveActiveMask:
          ({
            required maskId,
            required name,
            required bundleStoragePrefix,
            required sourceImageStoragePath,
          }) async {
            events.add('save');
            expect(bundleStoragePrefix, 'user-1/$maskId/');
            expect(sourceImageStoragePath, 'user-1/$maskId/mask.face.jpg');
            return ActiveFixedMask(
              userId: 'user-1',
              maskId: maskId,
              name: name,
              bundleStoragePrefix: bundleStoragePrefix,
              sourceImageStoragePath: sourceImageStoragePath,
              createdAt: DateTime.utc(2026),
              updatedAt: DateTime.utc(2026),
            );
          },
    );

    expect(events, <String>['gptImage', 'bundle', 'upload', 'save']);
    expect(activeMask.userId, 'user-1');
    expect(activeMask.bundleStoragePrefix, startsWith('user-1/local_'));
  });

  test('does not save active record when bundle upload fails', () async {
    var saveCalled = false;
    final library = LocalMaskLibrary(
      rootDirectoryFactory: () async =>
          Directory(p.join(tempRoot.path, 'generated')),
    );
    final service = ActiveMaskCreationService(
      localMaskLibrary: library,
      tempDirectoryFactory: () async => Directory(p.join(tempRoot.path, 'tmp')),
      generateFrontMask:
          ({
            required apiKey,
            required userPrompt,
            required outputDirectory,
            onStatus,
          }) async {
            await outputDirectory.create(recursive: true);
            final image = File(p.join(outputDirectory.path, 'front.png'));
            await image.writeAsBytes(<int>[1], flush: true);
            return GeminiGeneratedFrontMask(
              model: 'test-model',
              prompt: userPrompt,
              frontMaskFile: image,
            );
          },
      createFacePatchBundle:
          ({
            required frontImagePath,
            required outputDir,
            required maskId,
          }) async {
            await _writeBundleFiles(outputDir, maskId);
            return FacePatchBundleResult(
              maskId: maskId,
              bundleDir: outputDir,
              files: const <String>['mask.bundle.json'],
            );
          },
      uploadActiveMaskBundle: ({required userId, required entry}) async {
        throw const StorageServiceException('upload failed');
      },
    );

    await expectLater(
      service.createActiveMask(
        userId: 'user-1',
        gptImageApiKey: 'openai-key',
        selection: _sampleSelection(),
        saveActiveMask:
            ({
              required maskId,
              required name,
              required bundleStoragePrefix,
              required sourceImageStoragePath,
            }) async {
              saveCalled = true;
              return null;
            },
      ),
      throwsA(isA<StorageServiceException>()),
    );

    expect(saveCalled, isFalse);
  });
}

Future<void> _writeBundleFiles(String outputDir, String maskId) async {
  final dir = Directory(outputDir);
  await dir.create(recursive: true);
  await File(p.join(dir.path, 'mask.face.jpg')).writeAsBytes(<int>[1]);
  await File(p.join(dir.path, 'mask.rig.json')).writeAsString('{}');
  await File(p.join(dir.path, 'mask.indices.bin')).writeAsBytes(<int>[1]);
  await File(p.join(dir.path, 'mask.uvs.bin')).writeAsBytes(<int>[1]);
  await File(p.join(dir.path, 'mask.parent_map.bin')).writeAsBytes(<int>[1]);
  await File(
    p.join(dir.path, 'canonical_unlit.filamat'),
  ).writeAsBytes(<int>[1]);
  await File(
    p.join(dir.path, 'mask.bundle.json'),
  ).writeAsString('{"maskId":"$maskId","files":{}}');
}

MaskPromptSelection _sampleSelection() {
  return const MaskPromptSelection(
    gender: MaskPromptOption(
      id: 'female',
      labelKo: '여성형',
      fragment: 'female-coded',
    ),
    style: MaskPromptOption(
      id: 'anime',
      labelKo: '애니',
      fragment: 'anime style',
    ),
    mood: MaskPromptOption(id: 'cute', labelKo: '귀여움', fragment: 'cute mood'),
    faceShape: MaskPromptOption(
      id: 'round',
      labelKo: '둥근형',
      fragment: 'round face',
    ),
    eyes: MaskPromptOption(id: 'large', labelKo: '큰 눈', fragment: 'large eyes'),
    expression: MaskPromptOption(id: 'smile', labelKo: '미소', fragment: 'smile'),
    outerSilhouette: MaskPromptOption(
      id: 'soft',
      labelKo: '부드러움',
      fragment: 'soft silhouette',
    ),
    bangs: MaskPromptOption(id: 'full', labelKo: '풀뱅', fragment: 'full bangs'),
    colorTheme: MaskPromptOption(
      id: 'peachPink',
      labelKo: '피치 핑크',
      fragment: 'peach pink',
    ),
  );
}
