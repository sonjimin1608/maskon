import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:flutter_test/flutter_test.dart';
import 'package:maskon/services/gemini_image_sheet_client.dart';

void main() {
  test('write one retro game front mask imagegen prompt', () {
    final seed = DateTime.now().millisecondsSinceEpoch;
    final random = Random(seed);
    final runId = DateTime.now()
        .toIso8601String()
        .replaceAll(RegExp(r'[-:.T]'), '')
        .substring(0, 14);
    final runName = 'retro_game_front_mask_$runId';
    final tempDir = Directory('tmp/imagegen/$runName')
      ..createSync(recursive: true);
    final outputDir = Directory('output/imagegen/$runName')
      ..createSync(recursive: true);

    MaskPromptCategory category(String id) =>
        maskPromptCategories.firstWhere((category) => category.id == id);

    MaskPromptOption randomOption(String categoryId) {
      final options = category(categoryId).options;
      return options[random.nextInt(options.length)];
    }

    final style = category('style').optionById('retroGame')!;
    final selection = MaskPromptSelection(
      gender: randomOption('gender'),
      style: style,
      mood: randomOption('mood'),
      eyes: randomOption('eyes'),
      eyeColor: randomOption('eyeColor'),
      faceType: randomOption('faceType'),
      expression: randomOption('expression'),
      skinTone: randomOption('skinTone'),
      bangs: randomOption('bangs'),
      colorTheme: randomOption('colorTheme'),
    );
    final categoryPrompt = buildMaskCategoryPrompt(selection);
    final finalPrompt = buildGeminiFrontMaskPrompt(categoryPrompt);
    const filename = 'case_01_retroGame.png';

    Map<String, Object> optionJson(MaskPromptOption option) => <String, Object>{
      'id': option.id,
      'labelKo': option.labelKo,
      'fragment': option.fragment,
    };

    final manifest = <String, Object>{
      'run_name': runName,
      'seed': seed,
      'model': geminiFrontMaskModel,
      'quality': geminiFrontMaskQuality,
      'size': '1024x1024',
      'output_format': 'png',
      'prompt_flow': 'buildMaskCategoryPrompt -> buildGeminiFrontMaskPrompt',
      'jobs_jsonl': tempDir.uri.resolve('jobs.jsonl').toFilePath(),
      'output_dir': outputDir.path,
      'items': <Map<String, Object>>[
        <String, Object>{
          'index': 1,
          'output': outputDir.uri.resolve(filename).toFilePath(),
          'selections': <String, Object>{
            'gender': optionJson(selection.gender),
            'style': optionJson(selection.style),
            'mood': optionJson(selection.mood),
            'faceType': optionJson(selection.faceType),
            'eyes': optionJson(selection.eyes),
            'eyeColor': optionJson(selection.eyeColor),
            'expression': optionJson(selection.expression),
            'skinTone': optionJson(selection.skinTone),
            'bangs': optionJson(selection.bangs),
            'colorTheme': optionJson(selection.colorTheme),
          },
          'category_prompt': categoryPrompt,
          'final_prompt': finalPrompt,
          'prompt_length': finalPrompt.length,
        },
      ],
    };
    File('${tempDir.path}/jobs.jsonl').writeAsStringSync(
      jsonEncode(<String, Object>{'prompt': finalPrompt, 'out': filename}),
      encoding: utf8,
    );
    File('${outputDir.path}/manifest.json').writeAsStringSync(
      const JsonEncoder.withIndent('  ').convert(manifest),
      encoding: utf8,
    );
    stdout.writeln('RUN_NAME=$runName');
    stdout.writeln('JOBS_JSONL=${tempDir.path}/jobs.jsonl');
    stdout.writeln('OUTPUT_DIR=${outputDir.path}');
    stdout.writeln('MANIFEST=${outputDir.path}/manifest.json');
  });
}
