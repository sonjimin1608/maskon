import 'dart:convert';
import 'dart:math';

import 'package:maskon/services/gemini_image_sheet_client.dart';

MaskPromptCategory category(String id) =>
    maskPromptCategories.firstWhere((item) => item.id == id);

MaskPromptOption option(String categoryId, String optionId) =>
    category(categoryId).options.firstWhere((item) => item.id == optionId);

MaskPromptOption randomOption(Random random, String categoryId) {
  final options = category(categoryId).options;
  return options[random.nextInt(options.length)];
}

Map<String, Object> buildItem({
  required int index,
  required String styleId,
  required Random random,
  required Set<String> usedKeys,
}) {
  while (true) {
    final selection = MaskPromptSelection(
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
    final ids = <String, String>{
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
    final key = ids.entries.map((entry) => '${entry.key}:${entry.value}').join('|');
    if (!usedKeys.add(key)) {
      continue;
    }
    final labels = <String, String>{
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
    final categoryPrompt = buildMaskCategoryPrompt(selection);
    return <String, Object>{
      'index': index,
      'styleId': styleId,
      'ids': ids,
      'labels': labels,
      'extraRequest': '',
      'category_prompt': categoryPrompt,
      'final_prompt': buildGeminiFrontMaskPrompt(categoryPrompt),
    };
  }
}

void main() {
  final random = Random(20260513);
  final usedKeys = <String>{};
  final items = <Map<String, Object>>[];
  var index = 1;
  for (final styleId in <String>['semiRealToon', 'illustrationPortrait']) {
    for (var i = 0; i < 10; i += 1) {
      items.add(
        buildItem(
          index: index,
          styleId: styleId,
          random: random,
          usedKeys: usedKeys,
        ),
      );
      index += 1;
    }
  }
  const encoder = JsonEncoder.withIndent('  ');
  print(
    encoder.convert(<String, Object>{
      'seed': 20260513,
      'prompt_flow': 'buildMaskCategoryPrompt -> buildGeminiFrontMaskPrompt',
      'items': items,
    }),
  );
}
