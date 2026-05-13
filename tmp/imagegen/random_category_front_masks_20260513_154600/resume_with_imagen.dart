import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:dio/dio.dart';
import 'package:maskon/services/gemini_image_sheet_client.dart';

const int count = 10;
const String imagenModel = 'imagen-4.0-generate-001';

MaskPromptCategory category(String id) =>
    maskPromptCategories.firstWhere((item) => item.id == id);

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

MaskPromptSelection randomSelection(Random random) {
  return MaskPromptSelection(
    gender: randomOption(random, 'gender'),
    style: randomOption(random, 'style'),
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

List<MaskPromptSelection> selectionsForSeed(int seed) {
  final random = Random(seed);
  final usedKeys = <String>{};
  final selections = <MaskPromptSelection>[];
  while (selections.length < count) {
    final selection = randomSelection(random);
    final key = ids(
      selection,
    ).entries.map((entry) => '${entry.key}:${entry.value}').join('|');
    if (usedKeys.add(key)) {
      selections.add(selection);
    }
  }
  return selections;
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

  final imageBase64 = findImageBase64(response.data);
  if (imageBase64 == null) {
    return null;
  }
  return base64Decode(imageBase64);
}

String? findImageBase64(Object? value) {
  if (value is Map) {
    for (final key in <String>['bytesBase64Encoded', 'imageBytes', 'data']) {
      final candidate = value[key];
      if (candidate is String && candidate.length > 1000) {
        return candidate;
      }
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

String buildImagenFrontPrompt(String categoryPrompt) {
  return 'Create one isolated stylized avatar head-shell icon for an AR face asset, square image, centered on a plain white background. '
      '$categoryPrompt '
      'Exact 0-degree front view, head only from hair to chin, symmetric neutral pose, both eyes looking straight ahead. '
      'Show clear iris/pupil contrast, eyebrows, nose, visible lips, and chin. Keep the lips and chin uncovered. '
      'Single head-shell object only, cropped to the head, clean product asset, no visible words or watermark.';
}

String buildImagenFallbackPrompt(MaskPromptSelection selection) {
  return 'Stylized avatar head icon, front view, head only, plain white background. '
      'Style: ${selection.style.fragment}. '
      'Face: ${selection.faceShape.fragment}. '
      'Eyes: ${selection.eyes.fragment}, visible iris and pupils. '
      'Hair shell and accents: ${selection.colorTheme.fragment}. '
      'Show eyebrows, nose, lips, chin clearly. No text, no body, no clothing.';
}

Future<void> writeManifest({
  required Directory outputDir,
  required int seed,
  required List<Map<String, Object?>> items,
}) async {
  final manifestFile = File('${outputDir.path}/manifest.json');
  await manifestFile.writeAsString(
    const JsonEncoder.withIndent('  ').convert(<String, Object?>{
      'seed': seed,
      'count': count,
      'models': <String, String>{
        'existing_gemini': geminiFrontMaskModel,
        'imagen': imagenModel,
      },
      'prompt_flow': 'buildMaskCategoryPrompt -> buildGeminiFrontMaskPrompt',
      'output_dir': outputDir.path,
      'items': items,
    }),
    flush: true,
  );
}

Future<void> main(List<String> args) async {
  final seed = int.parse(args.isNotEmpty ? args[0] : '20260513154600');
  final outputDir = Directory(
    args.length > 1
        ? args[1]
        : 'output/imagegen/random_category_front_masks_20260513_154651',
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

  final items = <Map<String, Object?>>[];
  final imagenPromptByIndex = <int, String>{};
  final selections = selectionsForSeed(seed);
  for (var index = 1; index <= selections.length; index += 1) {
    final selection = selections[index - 1];
    final categoryPrompt = buildMaskCategoryPrompt(selection);
    final imagenPrompt = buildImagenFrontPrompt(categoryPrompt);
    final finalPrompt = buildGeminiFrontMaskPrompt(categoryPrompt);
    final frontFile = File(
      '${outputDir.path}/case_${index.toString().padLeft(2, '0')}_front.png',
    );
    final existed = await frontFile.exists();
    final existingGemini = existed && index <= 5;

    if (!existed) {
      stdout.writeln(
        '[$index/$count] Imagen ${selection.style.id} / ${selection.faceShape.id}',
      );
      var usedImagenPrompt = imagenPrompt;
      var bytes = await generateImagen(
        dio: dio,
        apiKey: apiKey,
        prompt: usedImagenPrompt,
      );
      if (bytes == null) {
        usedImagenPrompt = buildImagenFallbackPrompt(selection);
        stdout.writeln('  retry with simplified Imagen prompt');
        bytes = await generateImagen(
          dio: dio,
          apiKey: apiKey,
          prompt: usedImagenPrompt,
        );
      }
      if (bytes == null) {
        throw StateError('Imagen response did not contain image bytes');
      }
      await frontFile.writeAsBytes(bytes, flush: true);
      imagenPromptByIndex[index] = usedImagenPrompt;
    } else if (existingGemini) {
      stdout.writeln('[$index/$count] keep existing Gemini ${frontFile.path}');
    } else {
      stdout.writeln('[$index/$count] keep existing Imagen ${frontFile.path}');
      imagenPromptByIndex[index] = imagenPrompt;
    }

    items.add(<String, Object?>{
      'index': index,
      'provider': existingGemini ? 'gemini_existing' : 'imagen',
      'ids': ids(selection),
      'labels': labels(selection),
      'category_prompt': categoryPrompt,
      'final_prompt': finalPrompt,
      'imagen_prompt': existingGemini
          ? null
          : imagenPromptByIndex[index] ?? imagenPrompt,
      'front_file': frontFile.path,
      'prompt_length': categoryPrompt.length,
    });
    await writeManifest(outputDir: outputDir, seed: seed, items: items);
  }

  stdout.writeln('manifest: ${outputDir.path}/manifest.json');
}
