import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:maskon/services/gemini_image_sheet_client.dart';
import 'package:maskon/services/mask_prompt_selection_builder.dart';
import 'package:maskon/widgets/mask_option_swatch.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

void main() {
  test('front prompt keeps user prompt and excludes multiview rules', () {
    final prompt = buildGeminiFrontMaskPrompt('silver chrome cat portrait');

    expect(prompt, contains(geminiFrontMaskPromptVersion));
    expect(prompt, contains('silver chrome cat portrait'));
    expect(prompt, contains('square 1:1 front-facing portrait image'));
    expect(prompt, contains('Centered full face'));
    expect(prompt, contains('exact 0-degree view'));
    expect(prompt, contains('No text, logos, borders'));
    expect(prompt, contains('MediaPipe face landmark detection'));
    expect(prompt, contains('clean facial texture map'));
    expect(prompt, contains('does not mean generic or style-neutral'));
    expect(prompt, contains('recognizable from face rendering alone'));
    expect(prompt, contains('selected skin color and clean'));
    expect(prompt, contains('style-specific strokes or highlights'));
    expect(prompt, contains('heavy dark silhouette outlines'));
    expect(prompt, contains('Do not generate a full hairstyle'));
    expect(prompt, contains('Follow the Hair rule'));
    expect(prompt, contains('Hair may sit only above the forehead'));
    expect(prompt, contains('must not cover the eyes, brows'));
    expect(prompt.toLowerCase(), isNot(contains('mask')));
    expect(prompt, isNot(contains('2x2')));
    expect(prompt, isNot(contains('side profile')));
    expect(prompt, isNot(contains('back exterior')));
    expect(prompt, isNot(contains('Tripo')));
    expect(prompt.length, lessThan(1600));
  });

  test('category prompt still includes compact tracking-safe traits', () {
    final prompt = buildMaskCategoryPrompt(_sampleSelection());

    expect(prompt, contains('Front portrait'));
    expect(prompt, contains('deer-like gentle human facial impression'));
    expect(prompt, contains('Skin color:'));
    expect(prompt, contains('light warm beige'));
    expect(prompt, contains('soft brown irises'));
    expect(prompt, contains('neutral closed-mouth expression'));
    expect(prompt, contains('strawberry pink hair and brow colors'));
    expect(prompt, contains('visible pupils, brows, nose'));
    expect(prompt, contains('closed mouth/lips, chin, cheeks'));
    expect(prompt, contains('Hair rule: center-parted bangs'));
    expect(prompt, contains('no face/eye/brow cover'));
    expect(prompt, isNot(contains('moderate eyes')));
    expect(prompt, isNot(contains('minimal bangs/sideburns')));
    expect(prompt, isNot(contains('bob hair')));
    expect(prompt, isNot(contains('Neutral peach face')));
    expect(prompt.toLowerCase(), isNot(contains('mask')));
    expect(prompt.length, lessThan(850));
    expect(buildGeminiFrontMaskPrompt(prompt).length, lessThan(2200));
  });

  test('category prompt gives each style a distinct render lock', () {
    final webtoon = buildMaskCategoryPrompt(
      _sampleSelection(styleId: 'webtoon'),
    );
    final retroGame = buildMaskCategoryPrompt(
      _sampleSelection(styleId: 'retroGame'),
    );
    final semiRealToon = buildMaskCategoryPrompt(
      _sampleSelection(styleId: 'semiRealToon'),
    );

    expect(webtoon, contains('modern Korean webtoon face texture'));
    expect(webtoon, contains('clean digital line art'));
    expect(webtoon, contains('moderate human-like expressive eyes'));
    expect(webtoon, contains('simple lip outline'));
    expect(webtoon, contains('oversized doll eyes'));
    expect(webtoon, isNot(contains('no ink line art')));
    expect(retroGame, contains('retro RPG character portrait'));
    expect(
      retroGame,
      contains(
        'retro RPG-inspired character face from the face rendering alone',
      ),
    );
    expect(retroGame, contains('Keep the selected facial impression intact'));
    expect(retroGame, isNot(contains('almond half-lidded human eyes')));
    expect(retroGame, isNot(contains('angular stylized silhouette')));
    expect(retroGame, isNot(contains('compact V-shaped jaw')));
    expect(retroGame, isNot(contains('strong straight brows')));
    expect(retroGame, isNot(contains('chunky layered hair masses')));
    expect(retroGame, isNot(contains('simplified vertical nose')));
    expect(retroGame, contains('visibly square pixel-art color tiles'));
    expect(retroGame, contains('chunky pixel-like color clusters'));
    expect(retroGame, contains('stepped shading bands'));
    expect(retroGame, contains('hard-edged staircase transitions'));
    expect(retroGame, contains('obvious at thumbnail size'));
    expect(retroGame, contains('larger clean rectangular color blocks'));
    expect(retroGame, contains('not smooth painterly gradients'));
    expect(retroGame, contains('tile-like highlight blocks'));
    expect(retroGame, contains('sprite-inspired facial highlights'));
    expect(retroGame, contains('blocky shadow shapes'));
    expect(retroGame, contains('MediaPipe-readable human eyes'));
    expect(retroGame, contains('outer face oval'));
    expect(retroGame, contains('white sclera'));
    expect(retroGame, contains('round irises'));
    expect(retroGame, contains('full low-resolution sprite output'));
    expect(
      retroGame,
      contains('tiny noisy dithering or speckles over landmarks'),
    );
    expect(retroGame, contains('square icon eyes'));
    expect(retroGame, contains('heavy black face outlines'));
    expect(semiRealToon, contains('semi-realistic stylized face texture'));
    expect(semiRealToon, contains('natural facial proportions'));
    expect(semiRealToon, contains('soft realistic skin shading'));
    expect(semiRealToon, contains('human-proportioned'));
    expect(semiRealToon, contains('moderate almond'));
    expect(semiRealToon, contains('normal eye spacing'));
    expect(semiRealToon, contains('oversized doll eyes'));
    expect(webtoon, isNot(contains('semi-matte cartoon surface')));
    expect(retroGame, isNot(contains('semi-matte cartoon surface')));
    expect(semiRealToon, isNot(contains('semi-matte cartoon surface')));
  });

  test('category prompt varies skin tone separately from color theme', () {
    final white = buildMaskCategoryPrompt(
      _sampleSelection(skinToneId: 'white'),
    );
    final asian = buildMaskCategoryPrompt(
      _sampleSelection(skinToneId: 'asian'),
    );
    final black = buildMaskCategoryPrompt(
      _sampleSelection(skinToneId: 'black'),
    );
    final latino = buildMaskCategoryPrompt(
      _sampleSelection(skinToneId: 'latino'),
    );

    expect(white, contains('Skin color: fair light'));
    expect(asian, contains('Skin color: light warm beige'));
    expect(black, contains('Skin color: deep brown'));
    expect(latino, contains('Skin color: warm tan brown'));
    expect(asian, contains('strawberry pink hair and brow colors'));
    expect(asian, isNot(contains('strawberry pink palette')));
  });

  test('skin color category lists only common skin-color options', () {
    final skinTone = maskPromptCategories.firstWhere(
      (category) => category.id == 'skinTone',
    );
    final labels = skinTone.options.map((option) => option.labelKo).toList();

    expect(labels, <String>['백인', '아시아계', '흑인', '라틴계']);
    expect(labels, isNot(contains('살구색')));
    expect(labels, isNot(contains('흰색')));
    expect(labels, isNot(contains('검은색')));
    expect(labels, isNot(contains('로즈 베이지')));
    expect(labels, isNot(contains('허니 골드')));
    expect(labels, isNot(contains('선탠 브론즈')));
    expect(labels, isNot(contains('라벤더 포슬린')));
    expect(labels, isNot(contains('펄 그레이')));
    expect(labels, isNot(contains('민트 포슬린')));
  });

  test('category list adds neutral gender, eye color, and face type', () {
    final categoryIds = maskPromptCategories
        .map((category) => category.id)
        .toList();
    expect(categoryIds, isNot(contains('eyes')));
    expect(categoryIds, contains('eyeColor'));
    expect(categoryIds, contains('faceType'));
    expect(categoryIds, isNot(contains('expression')));
    expect(categoryIds, isNot(contains('faceShape')));

    final gender = maskPromptCategories.firstWhere(
      (category) => category.id == 'gender',
    );
    expect(gender.options.map((option) => option.id), contains('neutral'));

    final faceType = maskPromptCategories.firstWhere(
      (category) => category.id == 'faceType',
    );
    expect(
      faceType.options.map((option) => option.labelKo),
      containsAll(<String>['고양이상', '사슴상', '강아지상', '곰상', '여우상', '아랍상', '두부상']),
    );
    expect(
      faceType.options.map((option) => option.labelKo),
      isNot(contains('뱀상')),
    );
  });

  test('color theme label targets hair and brow color', () {
    final colorTheme = maskPromptCategories.firstWhere(
      (category) => category.id == 'colorTheme',
    );
    expect(colorTheme.labelKo, '머리/눈썹 색상');
  });

  test('bare forehead prompt does not allow bangs', () {
    final prompt = buildMaskCategoryPrompt(_sampleSelection(bangsId: 'none'));

    expect(prompt, contains('Hair rule: bare forehead'));
    expect(prompt, contains('no bangs/sideburns'));
    expect(prompt, isNot(contains('bangs may appear')));
  });

  test(
    'selection builder no longer requires face shape, eye shape, or expression',
    () {
      final selectedIds = <String, String>{
        for (final category in maskPromptCategories)
          category.id: category.options.first.id,
        'faceShape': 'oval',
        'eyes': 'largeRound',
        'expression': 'confident',
      };
      selectedIds.remove('eyes');

      final selection = buildMaskPromptSelectionFromOptionIds(selectedIds);

      expect(selection, isNotNull);
      expect(
        selection!.faceType.id,
        maskPromptCategories
            .firstWhere((category) => category.id == 'faceType')
            .options
            .first
            .id,
      );
      expect(selection.expression.id, neutralMaskExpressionOption.id);
    },
  );

  test('color-selectable categories have visible swatch colors', () {
    for (final categoryId in <String>['skinTone', 'eyeColor', 'colorTheme']) {
      final category = maskPromptCategories.firstWhere(
        (category) => category.id == categoryId,
      );
      for (final option in category.options) {
        expect(
          maskOptionSwatchColors(option.id),
          isNotNull,
          reason: '${category.id}.${option.id} needs a swatch',
        );
      }
    }
  });

  test(
    'starts Supabase job, polls status, and writes front image bytes',
    () async {
      final temp = await Directory.systemTemp.createTemp(
        'maskon_gpt_image_front_',
      );
      addTearDown(() async => temp.delete(recursive: true));
      final statuses = <String>[];
      final calls = <({String functionName, Map<String, Object> body})>[];

      final imageBytes = Uint8List.fromList(<int>[0x89, 0x50, 0x4e, 0x47]);
      final result =
          await GeminiFrontMaskClient(
            pollInterval: Duration.zero,
            functionInvoker: ({required functionName, required body}) async {
              calls.add((functionName: functionName, body: body));
              if (body['action'] == 'start') {
                return <String, Object>{
                  'jobId': 'job-1',
                  'status': 'running',
                  'clientRequestId': body['client_request_id']!,
                  'prompt': body['prompt']!,
                  'model': body['model']!,
                };
              }
              if (body['action'] == 'status') {
                return <String, Object>{
                  'jobId': body['job_id']!,
                  'status': 'succeeded',
                  'clientRequestId': 'local_test-mask',
                  'prompt': 'job prompt',
                  'model': geminiFrontMaskModel,
                  'result': <String, Object>{
                    'imageBase64': base64Encode(imageBytes),
                  },
                };
              }
              return <String, Object>{
                'data': <Object>[
                  <String, String>{'b64_json': base64Encode(imageBytes)},
                ],
              };
            },
          ).generateFrontMask(
            userPrompt: 'opal butterfly portrait',
            outputDirectory: temp,
            onStatus: statuses.add,
            clientRequestId: 'local_test-mask',
          );

      expect(result.model, geminiFrontMaskModel);
      expect(result.prompt, 'job prompt');
      expect(result.frontMaskFile.path, contains('gpt_image_front_mask_'));
      expect(await result.frontMaskFile.readAsBytes(), imageBytes);
      expect(result.jobId, 'job-1');
      expect(result.clientRequestId, 'local_test-mask');

      expect(calls, hasLength(2));
      final startCall = calls.first;
      expect(startCall.functionName, 'generate-front-mask');
      expect(startCall.body['action'], 'start');
      expect(startCall.body['model'], geminiFrontMaskModel);
      expect(startCall.body['quality'], geminiFrontMaskQuality);
      expect(startCall.body['size'], '1024x1024');
      expect(startCall.body['output_format'], 'png');
      expect(startCall.body['prompt'], contains('opal butterfly portrait'));
      expect(startCall.body['client_request_id'], 'local_test-mask');
      expect(calls.last.body['action'], 'status');
      expect(calls.last.body['job_id'], 'job-1');
      expect(statuses, contains('GPT Image request sent'));
    },
  );

  test('throws readable error when Supabase job fails', () async {
    await expectLater(
      () =>
          GeminiFrontMaskClient(
            pollInterval: Duration.zero,
            functionInvoker: ({required functionName, required body}) async {
              if (body['action'] == 'start') {
                return <String, Object>{'jobId': 'job-1', 'status': 'running'};
              }
              return <String, Object>{
                'jobId': 'job-1',
                'status': 'failed',
                'error': <String, Object>{'message': 'model overloaded'},
              };
            },
          ).generateFrontMask(
            userPrompt: 'portrait',
            outputDirectory: Directory.systemTemp,
          ),
      throwsA(
        isA<GeminiFrontMaskException>().having(
          (error) => error.message,
          'message',
          contains('model overloaded'),
        ),
      ),
    );
  });

  test('throws readable error when user prompt is missing', () async {
    expect(
      () =>
          GeminiFrontMaskClient(
            functionInvoker: ({required functionName, required body}) async =>
                <String, Object>{},
          ).generateFrontMask(
            userPrompt: '',
            outputDirectory: Directory.systemTemp,
          ),
      throwsA(isA<GeminiFrontMaskException>()),
    );
  });

  test('throws readable error when GPT Image returns no image', () async {
    expect(
      () =>
          GeminiFrontMaskClient(
            functionInvoker: ({required functionName, required body}) async =>
                <String, Object>{'data': <Object>[]},
          ).generateFrontMask(
            userPrompt: 'portrait',
            outputDirectory: Directory.systemTemp,
          ),
      throwsA(isA<GeminiFrontMaskException>()),
    );
  });

  test('does not retry when Supabase function returns 503', () async {
    var calls = 0;

    await expectLater(
      () =>
          GeminiFrontMaskClient(
            functionInvoker: ({required functionName, required body}) async {
              calls++;
              throw const FunctionException(
                status: 503,
                details: <String, Object>{
                  'error': <String, Object>{'message': 'model overloaded'},
                },
              );
            },
          ).generateFrontMask(
            userPrompt: 'portrait',
            outputDirectory: Directory.systemTemp,
          ),
      throwsA(
        isA<GeminiFrontMaskException>().having(
          (error) => error.message,
          'message',
          allOf(contains('Please try again shortly'), contains('HTTP 503')),
        ),
      ),
    );
    expect(calls, 1);
  });
}

MaskPromptSelection _sampleSelection({
  String extraRequest = '',
  String styleId = 'webtoon',
  String skinToneId = 'asian',
  String eyeColorId = 'softBrownEyes',
  String bangsId = 'centerParted',
  String colorThemeId = 'strawberryPink',
}) {
  MaskPromptOption option(String categoryId, String optionId) {
    final category = maskPromptCategories.firstWhere(
      (category) => category.id == categoryId,
    );
    return category.optionById(optionId)!;
  }

  return MaskPromptSelection(
    gender: option('gender', 'female'),
    style: option('style', styleId),
    mood: option('mood', 'calm'),
    eyeColor: option('eyeColor', eyeColorId),
    faceType: option('faceType', 'deer'),
    expression: neutralMaskExpressionOption,
    skinTone: option('skinTone', skinToneId),
    bangs: option('bangs', bangsId),
    colorTheme: option('colorTheme', colorThemeId),
    extraRequest: extraRequest,
  );
}
