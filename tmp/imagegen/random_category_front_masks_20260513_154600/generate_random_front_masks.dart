import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:maskon/services/gemini_image_sheet_client.dart';

MaskPromptCategory category(String id) =>
    maskPromptCategories.firstWhere((item) => item.id == id);

MaskPromptOption randomOption(Random random, String categoryId) {
  final options = category(categoryId).options;
  return options[random.nextInt(options.length)];
}

String _stamp(DateTime value) {
  String two(int number) => number.toString().padLeft(2, '0');
  return '${value.year}${two(value.month)}${two(value.day)}_'
      '${two(value.hour)}${two(value.minute)}${two(value.second)}';
}

String? _envValue(String key) {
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
    if (value.isEmpty) return null;
    return value;
  }
  return null;
}

MaskPromptSelection _randomSelection(Random random) {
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

Map<String, String> _ids(MaskPromptSelection selection) => <String, String>{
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

Map<String, String> _labels(MaskPromptSelection selection) => <String, String>{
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

Future<void> main(List<String> args) async {
  const count = 10;
  final seed =
      int.tryParse(args.isEmpty ? '' : args.first) ??
      DateTime.now().millisecondsSinceEpoch;
  final random = Random(seed);
  final stamp = _stamp(DateTime.now());
  final outputDir = Directory(
    'output/imagegen/random_category_front_masks_$stamp',
  );
  final manifestFile = File('${outputDir.path}/manifest.json');
  final apiKey = _envValue('GEMINI_API_KEY');

  if (apiKey == null) {
    stderr.writeln('GEMINI_API_KEY is missing from environment or .env');
    exitCode = 2;
    return;
  }

  await outputDir.create(recursive: true);
  final client = GeminiFrontMaskClient();
  final usedKeys = <String>{};
  final items = <Map<String, Object?>>[];

  for (var i = 1; i <= count; i += 1) {
    late MaskPromptSelection selection;
    late Map<String, String> ids;
    while (true) {
      selection = _randomSelection(random);
      ids = _ids(selection);
      final key = ids.entries
          .map((entry) => '${entry.key}:${entry.value}')
          .join('|');
      if (usedKeys.add(key)) break;
    }

    final categoryPrompt = buildMaskCategoryPrompt(selection);
    stdout.writeln(
      '[$i/$count] ${selection.style.id} / ${selection.faceShape.id}',
    );
    final generated = await client.generateFrontMask(
      apiKey: apiKey,
      userPrompt: categoryPrompt,
      outputDirectory: outputDir,
      onStatus: (status) => stdout.writeln('  $status'),
    );
    final frontFile = File(
      '${outputDir.path}/case_${i.toString().padLeft(2, '0')}_front.png',
    );
    if (await frontFile.exists()) {
      await frontFile.delete();
    }
    await generated.frontMaskFile.rename(frontFile.path);

    items.add(<String, Object?>{
      'index': i,
      'ids': ids,
      'labels': _labels(selection),
      'category_prompt': categoryPrompt,
      'final_prompt': generated.prompt,
      'front_file': frontFile.path,
      'prompt_length': categoryPrompt.length,
    });
  }

  await manifestFile.writeAsString(
    const JsonEncoder.withIndent('  ').convert(<String, Object?>{
      'seed': seed,
      'count': count,
      'model': geminiFrontMaskModel,
      'prompt_flow': 'buildMaskCategoryPrompt -> buildGeminiFrontMaskPrompt',
      'output_dir': outputDir.path,
      'items': items,
    }),
    flush: true,
  );
  stdout.writeln('manifest: ${manifestFile.path}');
}
