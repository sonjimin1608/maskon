import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter_test/flutter_test.dart';
import 'package:maskon/services/image_sheet_splitter.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('splits quadrants into Tripo view order', () async {
    final temp = await Directory.systemTemp.createTemp('maskon_splitter_test_');
    addTearDown(() async => temp.delete(recursive: true));

    final sheet = await _writeQuadrantSheet(temp);
    final outputDir = Directory('${temp.path}/parts');

    final parts = await ImageSheetSplitter().splitForTripoOrder(
      imageSheet: sheet,
      outputDirectory: outputDir,
    );

    expect(parts.map((part) => part.view), <MaskSheetView>[
      MaskSheetView.front,
      MaskSheetView.left,
      MaskSheetView.back,
      MaskSheetView.right,
    ]);
    expect(await _centerColor(parts[0].file), const _Rgb(255, 0, 0));
    expect(await _centerColor(parts[1].file), const _Rgb(0, 255, 0));
    expect(await _centerColor(parts[2].file), const _Rgb(255, 255, 0));
    expect(await _centerColor(parts[3].file), const _Rgb(0, 0, 255));
  });
}

Future<File> _writeQuadrantSheet(Directory temp) async {
  final recorder = ui.PictureRecorder();
  final canvas = ui.Canvas(recorder);
  canvas.drawRect(
    const ui.Rect.fromLTWH(0, 0, 2, 2),
    ui.Paint()..color = const ui.Color.fromARGB(255, 255, 0, 0),
  );
  canvas.drawRect(
    const ui.Rect.fromLTWH(2, 0, 2, 2),
    ui.Paint()..color = const ui.Color.fromARGB(255, 0, 255, 0),
  );
  canvas.drawRect(
    const ui.Rect.fromLTWH(0, 2, 2, 2),
    ui.Paint()..color = const ui.Color.fromARGB(255, 0, 0, 255),
  );
  canvas.drawRect(
    const ui.Rect.fromLTWH(2, 2, 2, 2),
    ui.Paint()..color = const ui.Color.fromARGB(255, 255, 255, 0),
  );

  final picture = recorder.endRecording();
  final image = await picture.toImage(4, 4);
  final png = await image.toByteData(format: ui.ImageByteFormat.png);
  image.dispose();

  final file = File('${temp.path}/sheet.png');
  await file.writeAsBytes(png!.buffer.asUint8List(), flush: true);
  return file;
}

Future<_Rgb> _centerColor(File file) async {
  final codec = await ui.instantiateImageCodec(await file.readAsBytes());
  final image = (await codec.getNextFrame()).image;
  final data = await image.toByteData(format: ui.ImageByteFormat.rawRgba);
  final x = image.width ~/ 2;
  final y = image.height ~/ 2;
  final offset = (y * image.width + x) * 4;
  final rgb = _Rgb(
    data!.getUint8(offset),
    data.getUint8(offset + 1),
    data.getUint8(offset + 2),
  );
  image.dispose();
  return rgb;
}

class _Rgb {
  const _Rgb(this.r, this.g, this.b);

  final int r;
  final int g;
  final int b;

  @override
  bool operator ==(Object other) {
    return other is _Rgb && r == other.r && g == other.g && b == other.b;
  }

  @override
  int get hashCode => Object.hash(r, g, b);

  @override
  String toString() => 'rgb($r, $g, $b)';
}
