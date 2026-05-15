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
          ({required userPrompt, required outputDirectory, onStatus}) async {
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
        final prefix = StorageService.activeMaskBundlePrefix(
          userId: userId,
          maskId: entry.maskId,
        );
        final profileImagePath = StorageService.activeMaskProfileImagePath(
          userId: userId,
          maskId: entry.maskId,
        );
        return UploadedActiveMaskBundle(
          bundleStoragePrefix: prefix,
          sourceImageStoragePath:
              '$prefix${LocalMaskLibrary.faceImageFileName}',
          profileImageUrl: 'https://example.com/$profileImagePath',
        );
      },
    );

    final activeMask = await service.createActiveMask(
      userId: 'user-1',
      selection: _sampleSelection(),
      saveActiveMask:
          ({
            required maskId,
            required name,
            required bundleStoragePrefix,
            required sourceImageStoragePath,
            required profileImageUrl,
          }) async {
            events.add('save');
            expect(bundleStoragePrefix, 'user-1/$maskId/');
            expect(sourceImageStoragePath, 'user-1/$maskId/mask.face.jpg');
            expect(
              profileImageUrl,
              'https://example.com/user-1/active_masks/$maskId.jpg',
            );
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
    expect(activeMask.bundleStoragePrefix, matches(_localMaskPathPattern()));
  });

  test(
    'stores identity-scoped masks without calling legacy active save',
    () async {
      final events = <String>[];
      var legacySaveCalled = false;
      final library = LocalMaskLibrary(
        rootDirectoryFactory: () async =>
            Directory(p.join(tempRoot.path, 'generated')),
      );
      final service = ActiveMaskCreationService(
        localMaskLibrary: library,
        tempDirectoryFactory: () async =>
            Directory(p.join(tempRoot.path, 'tmp')),
        generateFrontMask:
            ({required userPrompt, required outputDirectory, onStatus}) async {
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
          expect(entry.identityId, 'identity-2');
          expect(entry.identityHandle, '@alt');
          final prefix = StorageService.activeMaskBundlePrefix(
            userId: userId,
            identityId: entry.identityId,
            maskId: entry.maskId,
          );
          final profileImagePath = StorageService.activeMaskProfileImagePath(
            userId: userId,
            identityId: entry.identityId,
            maskId: entry.maskId,
          );
          return UploadedActiveMaskBundle(
            bundleStoragePrefix: prefix,
            sourceImageStoragePath:
                '$prefix${LocalMaskLibrary.faceImageFileName}',
            profileImageUrl: 'https://example.com/$profileImagePath',
          );
        },
      );

      final activeMask = await service.createActiveMask(
        userId: 'user-1',
        identityId: ' identity-2 ',
        identityHandle: ' @alt ',
        selection: _sampleSelection(),
        saveActiveMask:
            ({
              required maskId,
              required name,
              required bundleStoragePrefix,
              required sourceImageStoragePath,
              required profileImageUrl,
            }) async {
              legacySaveCalled = true;
              return null;
            },
        saveIdentityScopedMask:
            ({
              required userId,
              required identityId,
              required identityHandle,
              required maskId,
              required name,
              required bundleStoragePrefix,
              required sourceImageStoragePath,
              required profileImageUrl,
            }) async {
              events.add('saveIdentity');
              expect(userId, 'user-1');
              expect(identityId, 'identity-2');
              expect(identityHandle, '@alt');
              expect(bundleStoragePrefix, 'user-1/identity-2/$maskId/');
              expect(
                sourceImageStoragePath,
                'user-1/identity-2/$maskId/mask.face.jpg',
              );
              expect(
                profileImageUrl,
                'https://example.com/user-1/active_masks/identity-2/$maskId.jpg',
              );
              return ActiveFixedMask(
                userId: userId,
                maskId: maskId,
                name: name,
                bundleStoragePrefix: bundleStoragePrefix,
                sourceImageStoragePath: sourceImageStoragePath,
                createdAt: DateTime.utc(2026),
                updatedAt: DateTime.utc(2026),
              );
            },
      );

      expect(events, <String>['gptImage', 'bundle', 'upload', 'saveIdentity']);
      expect(legacySaveCalled, isFalse);
      expect(
        activeMask.bundleStoragePrefix,
        matches(_localMaskPathPattern(identityId: 'identity-2')),
      );
    },
  );

  test(
    'rejects identity-scoped masks without identity-aware save callback',
    () async {
      var generateCalled = false;
      var legacySaveCalled = false;
      final service = ActiveMaskCreationService(
        generateFrontMask:
            ({required userPrompt, required outputDirectory, onStatus}) async {
              generateCalled = true;
              throw StateError('generate should not run');
            },
      );

      await expectLater(
        service.createActiveMask(
          userId: 'user-1',
          identityId: 'identity-2',
          identityHandle: '@alt',
          selection: _sampleSelection(),
          saveActiveMask:
              ({
                required maskId,
                required name,
                required bundleStoragePrefix,
                required sourceImageStoragePath,
                required profileImageUrl,
              }) async {
                legacySaveCalled = true;
                return null;
              },
        ),
        throwsA(isA<ActiveMaskCreationException>()),
      );

      expect(generateCalled, isFalse);
      expect(legacySaveCalled, isFalse);
    },
  );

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
          ({required userPrompt, required outputDirectory, onStatus}) async {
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
        selection: _sampleSelection(),
        saveActiveMask:
            ({
              required maskId,
              required name,
              required bundleStoragePrefix,
              required sourceImageStoragePath,
              required profileImageUrl,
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

RegExp _localMaskPathPattern({String? identityId}) {
  final identitySegment = identityId == null ? '' : '$identityId/';
  return RegExp(
    '^user-1/${identitySegment}local_'
    r'[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-'
    r'[89ab][0-9a-f]{3}-[0-9a-f]{12}/$',
  );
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
    eyeColor: MaskPromptOption(
      id: 'softBrownEyes',
      labelKo: '소프트 브라운',
      fragment: 'soft brown irises',
    ),
    faceType: MaskPromptOption(
      id: 'puppy',
      labelKo: '강아지상',
      fragment: 'puppy-like friendly human facial impression',
    ),
    expression: MaskPromptOption(id: 'smile', labelKo: '미소', fragment: 'smile'),
    skinTone: MaskPromptOption(
      id: 'asian',
      labelKo: '아시아계',
      fragment: 'light warm beige',
    ),
    bangs: MaskPromptOption(id: 'full', labelKo: '풀뱅', fragment: 'full bangs'),
    colorTheme: MaskPromptOption(
      id: 'peachPink',
      labelKo: '피치 핑크',
      fragment: 'peach pink',
    ),
  );
}
