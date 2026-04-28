import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:maskon_mask_core/maskon_mask_core.dart';

void main() {
  test('camera init result accepts legacy integer texture id', () {
    final result = MaskCameraInitResult.fromNative(7);

    expect(result.cameraTextureId, 7);
  });

  test('camera init result accepts map texture id', () {
    final result = MaskCameraInitResult.fromNative({'cameraTextureId': 12});

    expect(result.cameraTextureId, 12);
  });

  test('face mesh event parses native point and triangle payload', () {
    final event = NativeFaceMeshEvent.fromEvent({
      'points': Float32List.fromList([
        1.0,
        2.0,
        3.0,
        4.0,
        5.0,
        6.0,
        7.0,
        8.0,
        9.0,
      ]),
      'triangles': Int32List.fromList([0, 1, 2]),
      'imageWidth': 640,
      'imageHeight': 480,
      'rotation': 90,
      'previewWidth': 960,
      'previewHeight': 960,
      'displayWidth': 720,
      'displayHeight': 1280,
    });

    expect(event.faces, hasLength(1));
    expect(event.faces.single.points, hasLength(3));
    expect(event.faces.single.triangles, hasLength(1));
    expect(event.rotation, 90);
    expect(event.displayHeight, 1280);
  });

  test('mask debug options serialize to the existing native channel shape', () {
    final options = MaskDebugOptions(
      viewMode: 'fitted',
      presetView: 'positiveZ',
      showAxes: true,
      showAnchors: false,
      backfaceCulling: true,
      primitiveVisibility: const [true, false],
    );

    expect(options.toMap(), {
      'viewMode': 'fitted',
      'presetView': 'positiveZ',
      'showAxes': true,
      'showAnchors': false,
      'backfaceCulling': true,
      'primitiveVisibility': const [true, false],
    });
  });
}
