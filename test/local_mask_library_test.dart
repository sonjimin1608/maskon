import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:maskon/services/local_mask_library.dart';
import 'package:path/path.dart' as p;

void main() {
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
