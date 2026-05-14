import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:maskon/services/local_mask_library.dart';
import 'package:path/path.dart' as p;

void main() {
  test('generates local uuid mask ids with runtime-compatible prefix', () {
    const library = LocalMaskLibrary();

    expect(
      library.newMaskId(),
      matches(
        RegExp(
          r'^local_[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-'
          r'[89ab][0-9a-f]{3}-[0-9a-f]{12}$',
        ),
      ),
    );
  });

  test('saves and lists local mask metadata with manifest present', () async {
    final temp = await Directory.systemTemp.createTemp('maskon_local_masks_');
    addTearDown(() async => temp.delete(recursive: true));
    final library = LocalMaskLibrary(rootDirectoryFactory: () async => temp);
    const maskId = 'local_123';
    final bundleDir = await library.createBundleDirectory(maskId);
    await File(p.join(bundleDir.path, 'mask.bundle.json')).writeAsString('{}');

    final saved = await library.saveMetadata(
      maskId: maskId,
      bundleDir: bundleDir.path,
      name: 'Test mask',
      sourceImagePath: p.join(bundleDir.path, 'mask.face.jpg'),
    );

    final masks = await library.listMasks();
    expect(saved.maskId, maskId);
    expect(masks, hasLength(1));
    expect(masks.single.maskId, maskId);
    expect(masks.single.name, 'Test mask');
    expect(masks.single.bundleDir, bundleDir.path);
  });

  test('persists optional identity metadata with local masks', () async {
    final temp = await Directory.systemTemp.createTemp('maskon_local_masks_');
    addTearDown(() async => temp.delete(recursive: true));
    final library = LocalMaskLibrary(rootDirectoryFactory: () async => temp);
    const maskId = 'local_identity';
    final bundleDir = await library.createBundleDirectory(maskId);
    await File(p.join(bundleDir.path, 'mask.bundle.json')).writeAsString('{}');

    await library.saveMetadata(
      maskId: maskId,
      bundleDir: bundleDir.path,
      name: 'Identity mask',
      identityId: 'identity-2',
      identityHandle: '@alt',
    );

    final found = await library.findById(maskId);
    final listed = await library.listMasks();

    expect(found?.identityId, 'identity-2');
    expect(found?.identityHandle, '@alt');
    expect(listed.single.identityId, 'identity-2');
    expect(listed.single.identityHandle, '@alt');
  });

  test('finds a saved mask by id', () async {
    final temp = await Directory.systemTemp.createTemp('maskon_local_masks_');
    addTearDown(() async => temp.delete(recursive: true));
    final library = LocalMaskLibrary(rootDirectoryFactory: () async => temp);
    const maskId = 'local_find';
    final bundleDir = await library.createBundleDirectory(maskId);
    await _writeValidBundle(bundleDir, maskId: maskId);
    await library.saveMetadata(
      maskId: maskId,
      bundleDir: bundleDir.path,
      name: 'Find me',
    );

    final found = await library.findById(maskId);

    expect(found, isNotNull);
    expect(found!.maskId, maskId);
    expect(found.name, 'Find me');
  });

  test('validates bundle file sizes and hashes', () async {
    final temp = await Directory.systemTemp.createTemp('maskon_local_masks_');
    addTearDown(() async => temp.delete(recursive: true));
    final library = LocalMaskLibrary(rootDirectoryFactory: () async => temp);
    final bundleDir = await library.createBundleDirectory('local_valid');
    await _writeValidBundle(bundleDir, maskId: 'local_valid');

    final validation = await library.validateBundleDirectory(
      bundleDir,
      expectedMaskId: 'local_valid',
    );

    expect(validation.isValid, isTrue);
    expect(validation.errors, isEmpty);
  });

  test('reports hash failures when cache bundle content changes', () async {
    final temp = await Directory.systemTemp.createTemp('maskon_local_masks_');
    addTearDown(() async => temp.delete(recursive: true));
    final library = LocalMaskLibrary(rootDirectoryFactory: () async => temp);
    final bundleDir = await library.createBundleDirectory('local_bad_hash');
    await _writeValidBundle(bundleDir, maskId: 'local_bad_hash');
    await File(
      p.join(bundleDir.path, LocalMaskLibrary.faceImageFileName),
    ).writeAsBytes(<int>[9, 9, 9], flush: true);

    final validation = await library.validateBundleDirectory(bundleDir);

    expect(validation.isValid, isFalse);
    expect(
      validation.errors,
      contains(contains('sha256 mismatch for mask.face.jpg')),
    );
  });

  test('caches valid bundles and rejects invalid bundle hashes', () async {
    final temp = await Directory.systemTemp.createTemp('maskon_local_masks_');
    addTearDown(() async => temp.delete(recursive: true));
    final library = LocalMaskLibrary(rootDirectoryFactory: () async => temp);
    final validDir = await library.createBundleDirectory('local_cache_ok');
    await _writeValidBundle(validDir, maskId: 'local_cache_ok');

    final cached = await library.cacheBundle(
      maskId: 'local_cache_ok',
      bundleDir: validDir,
      name: 'Cached mask',
    );

    expect(cached.maskId, 'local_cache_ok');
    expect(await library.listMasks(), hasLength(1));

    final invalidDir = await library.createBundleDirectory('local_cache_bad');
    await _writeValidBundle(invalidDir, maskId: 'local_cache_bad');
    await File(
      p.join(invalidDir.path, LocalMaskLibrary.indicesFileName),
    ).writeAsBytes(<int>[7], flush: true);

    await expectLater(
      library.cacheBundle(
        maskId: 'local_cache_bad',
        bundleDir: invalidDir,
        name: 'Bad mask',
      ),
      throwsA(isA<LocalMaskBundleException>()),
    );
  });

  test('ignores incomplete local mask folders', () async {
    final temp = await Directory.systemTemp.createTemp('maskon_local_masks_');
    addTearDown(() async => temp.delete(recursive: true));
    final library = LocalMaskLibrary(rootDirectoryFactory: () async => temp);
    final bundleDir = await library.createBundleDirectory('local_incomplete');
    await File(
      p.join(bundleDir.path, LocalMaskLibrary.metaFileName),
    ).writeAsString('{}');

    expect(await library.listMasks(), isEmpty);
  });
}

Future<void> _writeValidBundle(Directory dir, {required String maskId}) async {
  final files = <String, List<int>>{
    LocalMaskLibrary.rigFileName: utf8.encode('{"maskId":"$maskId"}'),
    LocalMaskLibrary.faceImageFileName: <int>[1, 2, 3, 4],
    LocalMaskLibrary.indicesFileName: <int>[5, 6, 7, 8],
    LocalMaskLibrary.uvsFileName: <int>[9, 10, 11, 12],
    LocalMaskLibrary.parentMapFileName: <int>[13, 14, 15, 16],
    LocalMaskLibrary.materialFileName: <int>[17, 18, 19, 20],
  };

  final manifestFiles = <String, Map<String, Object>>{};
  for (final entry in files.entries) {
    final file = File(p.join(dir.path, entry.key));
    await file.writeAsBytes(entry.value, flush: true);
    manifestFiles[entry.key] = <String, Object>{
      'bytes': entry.value.length,
      'sha256': sha256.convert(entry.value).toString(),
    };
  }

  await File(p.join(dir.path, LocalMaskLibrary.manifestFileName)).writeAsString(
    jsonEncode(<String, Object>{
      'bundleVersion': 1,
      'maskId': maskId,
      'files': manifestFiles,
    }),
    flush: true,
  );
}
