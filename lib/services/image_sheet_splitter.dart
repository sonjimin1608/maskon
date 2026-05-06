import 'dart:io';
import 'dart:ui' as ui;

import 'package:path/path.dart' as p;

enum MaskSheetView { front, left, back, right }

extension MaskSheetViewLabel on MaskSheetView {
  String get fileName => switch (this) {
    MaskSheetView.front => 'front',
    MaskSheetView.left => 'left',
    MaskSheetView.back => 'back',
    MaskSheetView.right => 'right',
  };

  String get koreanLabel => switch (this) {
    MaskSheetView.front => '앞면',
    MaskSheetView.left => '왼쪽',
    MaskSheetView.back => '뒷면',
    MaskSheetView.right => '오른쪽',
  };
}

class MaskSheetPart {
  const MaskSheetPart({required this.view, required this.file});

  final MaskSheetView view;
  final File file;
}

class ImageSheetSplitter {
  static const int maxTripoUploadBytes = 20 * 1024 * 1024;

  static const List<MaskSheetView> tripoViewOrder = <MaskSheetView>[
    MaskSheetView.front,
    MaskSheetView.left,
    MaskSheetView.back,
    MaskSheetView.right,
  ];

  Future<List<MaskSheetPart>> splitForTripoOrder({
    required File imageSheet,
    required Directory outputDirectory,
  }) async {
    await outputDirectory.create(recursive: true);

    final bytes = await imageSheet.readAsBytes();
    final codec = await ui.instantiateImageCodec(bytes);
    final frame = await codec.getNextFrame();
    final image = frame.image;

    if (image.width < 2 || image.height < 2) {
      image.dispose();
      throw const FormatException('이미지시트는 2x2로 나눌 수 있는 크기여야 합니다.');
    }

    final halfWidth = image.width / 2.0;
    final halfHeight = image.height / 2.0;
    final rects = <MaskSheetView, ui.Rect>{
      MaskSheetView.front: ui.Rect.fromLTWH(0, 0, halfWidth, halfHeight),
      MaskSheetView.left: ui.Rect.fromLTWH(
        halfWidth,
        0,
        image.width - halfWidth,
        halfHeight,
      ),
      MaskSheetView.back: ui.Rect.fromLTWH(
        halfWidth,
        halfHeight,
        image.width - halfWidth,
        image.height - halfHeight,
      ),
      MaskSheetView.right: ui.Rect.fromLTWH(
        0,
        halfHeight,
        halfWidth,
        image.height - halfHeight,
      ),
    };

    final parts = <MaskSheetPart>[];
    for (final view in tripoViewOrder) {
      final crop = rects[view]!;
      final file = File(p.join(outputDirectory.path, '${view.fileName}.png'));
      await _writeCrop(image: image, sourceRect: crop, outputFile: file);
      parts.add(MaskSheetPart(view: view, file: file));
    }

    image.dispose();
    return parts;
  }

  Future<void> _writeCrop({
    required ui.Image image,
    required ui.Rect sourceRect,
    required File outputFile,
  }) async {
    final width = sourceRect.width.round().clamp(1, image.width);
    final height = sourceRect.height.round().clamp(1, image.height);
    final recorder = ui.PictureRecorder();
    final canvas = ui.Canvas(recorder);
    final targetRect = ui.Rect.fromLTWH(
      0,
      0,
      width.toDouble(),
      height.toDouble(),
    );
    canvas.drawImageRect(image, sourceRect, targetRect, ui.Paint());
    final picture = recorder.endRecording();
    final cropped = await picture.toImage(width, height);
    final pngBytes = await cropped.toByteData(format: ui.ImageByteFormat.png);
    cropped.dispose();

    if (pngBytes == null) {
      throw StateError('이미지 분할 결과를 PNG로 변환하지 못했습니다.');
    }
    await outputFile.writeAsBytes(pngBytes.buffer.asUint8List(), flush: true);
  }
}
