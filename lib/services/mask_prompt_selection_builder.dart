import 'gemini_image_sheet_client.dart';

MaskPromptSelection? buildMaskPromptSelectionFromOptionIds(
  Map<String, String> selectedOptionIds,
) {
  MaskPromptOption? option(String categoryId) {
    final category = maskPromptCategories.firstWhere(
      (category) => category.id == categoryId,
    );
    return category.optionById(selectedOptionIds[categoryId]);
  }

  final gender = option('gender');
  final style = option('style');
  final mood = option('mood');
  final eyes = option('eyes');
  final eyeColor = option('eyeColor');
  final faceType = option('faceType');
  final expression = option('expression');
  final skinTone = option('skinTone');
  final bangs = option('bangs');
  final colorTheme = option('colorTheme');

  if (gender == null ||
      style == null ||
      mood == null ||
      eyes == null ||
      eyeColor == null ||
      faceType == null ||
      expression == null ||
      skinTone == null ||
      bangs == null ||
      colorTheme == null) {
    return null;
  }

  return MaskPromptSelection(
    gender: gender,
    style: style,
    mood: mood,
    eyes: eyes,
    eyeColor: eyeColor,
    faceType: faceType,
    expression: expression,
    skinTone: skinTone,
    bangs: bangs,
    colorTheme: colorTheme,
  );
}
