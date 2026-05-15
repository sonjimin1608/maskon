import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:flutter_test/flutter_test.dart';
import 'package:maskon/services/gemini_image_sheet_client.dart';

void main() {
  test('write style-two-each front mask imagegen prompts', () {
    const perStyle = 2;
    final seed = DateTime.now().millisecondsSinceEpoch;
    final random = Random(seed);
    final runId = DateTime.now()
        .toIso8601String()
        .replaceAll(RegExp(r'[-:.T]'), '')
        .substring(0, 14);
    final runName = 'style_2each_mediapipe_eval_$runId';
    final tempDir = Directory('tmp/imagegen/$runName')
      ..createSync(recursive: true);
    final promptDir = Directory('${tempDir.path}/prompts')
      ..createSync(recursive: true);
    final outputDir = Directory('output/imagegen/$runName')
      ..createSync(recursive: true);

    MaskPromptCategory category(String id) =>
        maskPromptCategories.firstWhere((category) => category.id == id);

    MaskPromptOption randomOption(String categoryId) {
      final options = category(categoryId).options;
      return options[random.nextInt(options.length)];
    }

    Map<String, Object> optionJson(MaskPromptOption option) =>
        <String, Object>{
          'id': option.id,
          'labelKo': option.labelKo,
          'fragment': option.fragment,
        };

    final styleOptions = category('style').options;
    final jobs = <Map<String, Object>>[];
    final items = <Map<String, Object>>[];
    var index = 0;
    for (final style in styleOptions) {
      for (var styleIndex = 0; styleIndex < perStyle; styleIndex++) {
        index += 1;
        final selection = MaskPromptSelection(
          gender: randomOption('gender'),
          style: style,
          mood: randomOption('mood'),
          eyeColor: randomOption('eyeColor'),
          faceType: randomOption('faceType'),
          expression: neutralMaskExpressionOption,
          skinTone: randomOption('skinTone'),
          bangs: randomOption('bangs'),
          colorTheme: randomOption('colorTheme'),
        );
        final categoryPrompt = buildMaskCategoryPrompt(selection);
        final finalPrompt = buildGeminiFrontMaskPrompt(categoryPrompt);
        final filename =
            'case_${index.toString().padLeft(2, '0')}_${style.id}.png';
        final promptFile = promptDir.uri
            .resolve('case_${index.toString().padLeft(2, '0')}_prompt.txt')
            .toFilePath();

        File(promptFile).writeAsStringSync(finalPrompt, encoding: utf8);
        jobs.add(<String, Object>{'prompt': finalPrompt, 'out': filename});
        items.add(<String, Object>{
          'index': index,
          'style_index': styleIndex + 1,
          'style_id': style.id,
          'output': outputDir.uri.resolve(filename).toFilePath(),
          'prompt_file': promptFile,
          'selections': <String, Object>{
            'gender': optionJson(selection.gender),
            'style': optionJson(selection.style),
            'mood': optionJson(selection.mood),
            'faceType': optionJson(selection.faceType),
            'eyeColor': optionJson(selection.eyeColor),
            'expression': optionJson(neutralMaskExpressionOption),
            'skinTone': optionJson(selection.skinTone),
            'bangs': optionJson(selection.bangs),
            'colorTheme': optionJson(selection.colorTheme),
          },
          'category_prompt': categoryPrompt,
          'final_prompt': finalPrompt,
          'prompt_length': finalPrompt.length,
        });
      }
    }

    final assignments = <Map<String, Object>>[
      for (var worker = 0; worker < items.length; worker++)
        <String, Object>{
          'worker': worker + 1,
          'items': <Object>[items[worker]],
        },
    ];

    File('${tempDir.path}/jobs.jsonl').writeAsStringSync(
      jobs.map(jsonEncode).join('\n'),
      encoding: utf8,
    );
    File('${tempDir.path}/assignments.json').writeAsStringSync(
      const JsonEncoder.withIndent('  ').convert(assignments),
      encoding: utf8,
    );
    File('${outputDir.path}/manifest.json').writeAsStringSync(
      const JsonEncoder.withIndent('  ').convert(<String, Object>{
        'run_name': runName,
        'seed': seed,
        'model': geminiFrontMaskModel,
        'quality': geminiFrontMaskQuality,
        'size': '1024x1024',
        'output_format': 'png',
        'per_style': perStyle,
        'style_ids': styleOptions.map((style) => style.id).toList(),
        'fixed_expression': optionJson(neutralMaskExpressionOption),
        'prompt_flow': 'buildMaskCategoryPrompt -> buildGeminiFrontMaskPrompt',
        'jobs_jsonl': tempDir.uri.resolve('jobs.jsonl').toFilePath(),
        'assignments_json': tempDir.uri
            .resolve('assignments.json')
            .toFilePath(),
        'output_dir': outputDir.path,
        'items': items,
      }),
      encoding: utf8,
    );
    stdout.writeln('RUN_NAME=$runName');
    stdout.writeln('SEED=$seed');
    stdout.writeln('JOBS_JSONL=${tempDir.path}/jobs.jsonl');
    stdout.writeln('ASSIGNMENTS=${tempDir.path}/assignments.json');
    stdout.writeln('OUTPUT_DIR=${outputDir.path}');
    stdout.writeln('MANIFEST=${outputDir.path}/manifest.json');
  });
}
