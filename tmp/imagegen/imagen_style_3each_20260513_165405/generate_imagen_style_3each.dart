import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:dio/dio.dart';
import 'package:maskon/services/gemini_image_sheet_client.dart';

const String imagenModel = 'imagen-4.0-generate-001';
const int perStyleCount = 3;
const List<String> styleIds = <String>[
  'webtoon',
  'semiRealToon',
  'illustrationPortrait',
];

MaskPromptCategory category(String id) =>
    maskPromptCategories.firstWhere((item) => item.id == id);

MaskPromptOption option(String categoryId, String optionId) =>
    category(categoryId).optionById(optionId)!;

MaskPromptOption randomOption(Random random, String categoryId) {
  final options = category(categoryId).options;
  return options[random.nextInt(options.length)];
}

String? envValue(String key) {
  final fromProcess = Platform.environment[key]?.trim();
  if (fromProcess != null && fromProcess.isNotEmpty) return fromProcess;

  final envFile = File('.env');
  if (!envFile.existsSync()) return null;
  for (final line in envFile.readAsLinesSync()) {
    final trimmed = line.trim();
    if (trimmed.isEmpty || trimmed.startsWith('#')) continue;
    final separator = trimmed.indexOf('=');
    if (separator <= 0) continue;
    if (trimmed.substring(0, separator).trim() != key) continue;
    final value = trimmed.substring(separator + 1).trim();
    return value.isEmpty ? null : value;
  }
  return null;
}

MaskPromptSelection randomSelectionForStyle(Random random, String styleId) {
  return MaskPromptSelection(
    gender: randomOption(random, 'gender'),
    style: option('style', styleId),
    mood: randomOption(random, 'mood'),
    faceShape: randomOption(random, 'faceShape'),
    eyes: randomOption(random, 'eyes'),
    expression: randomOption(random, 'expression'),
    outerSilhouette: randomOption(random, 'outerSilhouette'),
    bangs: randomOption(random, 'bangs'),
    colorTheme: randomOption(random, 'colorTheme'),
  );
}

Map<String, String> ids(MaskPromptSelection selection) => <String, String>{
  'gender': selection.gender.id,
  'style': selection.style.id,
  'mood': selection.mood.id,
  'faceShape': selection.faceShape.id,
  'eyes': selection.eyes.id,
  'expression': selection.expression.id,
  'outerSilhouette': selection.outerSilhouette.id,
  'bangs': selection.bangs.id,
  'colorTheme': selection.colorTheme.id,
};

Map<String, String> labels(MaskPromptSelection selection) => <String, String>{
  'gender': selection.gender.labelKo,
  'style': selection.style.labelKo,
  'mood': selection.mood.labelKo,
  'faceShape': selection.faceShape.labelKo,
  'eyes': selection.eyes.labelKo,
  'expression': selection.expression.labelKo,
  'outerSilhouette': selection.outerSilhouette.labelKo,
  'bangs': selection.bangs.labelKo,
  'colorTheme': selection.colorTheme.labelKo,
};

String stableKey(MaskPromptSelection selection) => ids(
  selection,
).entries.map((entry) => '${entry.key}:${entry.value}').join('|');

String buildImagenPrompt(String categoryPrompt) {
  return 'Create one square front-facing portrait image for MediaPipe face landmark detection. '
      '$categoryPrompt '
      'Single centered front portrait view, exact 0-degree front view, full face visible, symmetrical neutral head pose, looking straight ahead. '
      'Plain white background, clean portrait image, face and head only, no body, no clothing, no visible words, no watermark, no side view, no back view, no extra objects.';
}

String buildImagenFallbackPrompt(MaskPromptSelection selection) {
  return 'Square front-facing stylized portrait, face and head only, plain white background. '
      'Style: ${selection.style.fragment}. '
      'Face: ${selection.faceShape.fragment}. '
      'Eyes: ${selection.eyes.fragment}, clear iris and pupils. '
      'Expression: ${selection.expression.fragment}. '
      'Hair: ${selection.outerSilhouette.fragment}, ${selection.bangs.fragment}, ${selection.colorTheme.fragment}. '
      'Slightly attractive but natural. Show eyebrows, nose, lips, chin clearly. No text.';
}

String? findImageBase64(Object? value) {
  if (value is Map) {
    for (final key in <String>['bytesBase64Encoded', 'imageBytes', 'data']) {
      final candidate = value[key];
      if (candidate is String && candidate.length > 1000) return candidate;
    }
    for (final child in value.values) {
      final result = findImageBase64(child);
      if (result != null) return result;
    }
  }
  if (value is List) {
    for (final child in value) {
      final result = findImageBase64(child);
      if (result != null) return result;
    }
  }
  return null;
}

Future<List<int>?> generateImagen({
  required Dio dio,
  required String apiKey,
  required String prompt,
}) async {
  final response = await dio.post<Map<String, Object?>>(
    '/v1beta/models/$imagenModel:predict',
    options: Options(
      headers: <String, String>{
        'x-goog-api-key': apiKey,
        'Content-Type': Headers.jsonContentType,
      },
    ),
    data: <String, Object?>{
      'instances': <Object>[
        <String, Object?>{'prompt': prompt},
      ],
      'parameters': <String, Object?>{
        'sampleCount': 1,
        'aspectRatio': '1:1',
        'personGeneration': 'allow_adult',
      },
    },
  );

  final base64Image = findImageBase64(response.data);
  if (base64Image == null) return null;
  return base64Decode(base64Image);
}

Future<void> writeManifest({
  required Directory outputDir,
  required int seed,
  required List<Map<String, Object?>> items,
}) async {
  await File('${outputDir.path}/manifest.json').writeAsString(
    const JsonEncoder.withIndent('  ').convert(<String, Object?>{
      'seed': seed,
      'model': imagenModel,
      'per_style_count': perStyleCount,
      'style_ids': styleIds,
      'prompt_flow':
          'buildMaskCategoryPrompt -> buildGeminiFrontMaskPrompt; Imagen call uses the same category prompt in an Imagen-safe front portrait wrapper',
      'output_dir': outputDir.path,
      'items': items,
    }),
    flush: true,
  );
}

Future<void> main(List<String> args) async {
  final seed =
      int.tryParse(args.isNotEmpty ? args[0] : '') ??
      DateTime.now().millisecondsSinceEpoch;
  final outputDir = Directory(
    args.length > 1
        ? args[1]
        : 'output/imagegen/imagen_style_3each_20260513_165405',
  );
  final apiKey = envValue('GEMINI_API_KEY');
  if (apiKey == null) {
    stderr.writeln('GEMINI_API_KEY is missing from environment or .env');
    exitCode = 2;
    return;
  }

  await outputDir.create(recursive: true);
  final dio = Dio(
    BaseOptions(
      baseUrl: 'https://generativelanguage.googleapis.com',
      connectTimeout: const Duration(seconds: 20),
      receiveTimeout: const Duration(minutes: 8),
    ),
  );
  final random = Random(seed);
  final usedKeys = <String>{};
  final items = <Map<String, Object?>>[];
  var index = 1;

  for (final styleId in styleIds) {
    for (var styleIndex = 1; styleIndex <= perStyleCount; styleIndex += 1) {
      late MaskPromptSelection selection;
      while (true) {
        selection = randomSelectionForStyle(random, styleId);
        if (usedKeys.add(stableKey(selection))) break;
      }

      final categoryPrompt = buildMaskCategoryPrompt(selection);
      final internalFinalPrompt = buildGeminiFrontMaskPrompt(categoryPrompt);
      var imagenPrompt = buildImagenPrompt(categoryPrompt);
      final frontFile = File(
        '${outputDir.path}/case_${index.toString().padLeft(2, '0')}_${styleId}_front.png',
      );

      stdout.writeln(
        '[$index/${styleIds.length * perStyleCount}] Imagen $styleId #$styleIndex',
      );
      var bytes = await generateImagen(
        dio: dio,
        apiKey: apiKey,
        prompt: imagenPrompt,
      );
      if (bytes == null) {
        imagenPrompt = buildImagenFallbackPrompt(selection);
        stdout.writeln('  retry with simplified Imagen prompt');
        bytes = await generateImagen(
          dio: dio,
          apiKey: apiKey,
          prompt: imagenPrompt,
        );
      }
      if (bytes == null) {
        throw StateError('Imagen response did not contain image bytes');
      }
      await frontFile.writeAsBytes(bytes, flush: true);

      items.add(<String, Object?>{
        'index': index,
        'style_slot': styleIndex,
        'provider': 'imagen',
        'ids': ids(selection),
        'labels': labels(selection),
        'category_prompt': categoryPrompt,
        'internal_final_prompt': internalFinalPrompt,
        'imagen_prompt': imagenPrompt,
        'front_file': frontFile.path,
        'prompt_length': categoryPrompt.length,
      });
      await writeManifest(outputDir: outputDir, seed: seed, items: items);
      index += 1;
    }
  }

  stdout.writeln('manifest: ${outputDir.path}/manifest.json');
}
