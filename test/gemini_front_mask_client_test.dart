import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:maskon/services/gemini_image_sheet_client.dart';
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
    expect(prompt, contains('skin-toned and clean'));
    expect(prompt, contains('Do not draw dark outlines'));
    expect(prompt, contains('Do not generate a full hairstyle'));
    expect(prompt, contains('Only allow small front bangs'));
    expect(prompt, contains('thin sideburns'));
    expect(prompt, contains('Hair must not cover the cheeks'));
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
    expect(prompt, contains('oval balanced face'));
    expect(prompt, contains('clear eyes/brows/nose/mouth/chin'));
    expect(prompt, contains('Skin tone:'));
    expect(prompt, contains('rosy beige'));
    expect(prompt, contains('uncovered lips'));
    expect(prompt, contains('moderate eyes'));
    expect(prompt, contains('minimal bangs/sideburns'));
    expect(prompt, isNot(contains('bob hair')));
    expect(prompt, isNot(contains('Neutral peach face')));
    expect(prompt.toLowerCase(), isNot(contains('mask')));
    expect(prompt.length, lessThan(450));
    expect(buildGeminiFrontMaskPrompt(prompt).length, lessThan(1800));
  });

  test('category prompt gives each style a distinct render lock', () {
    final webtoon = buildMaskCategoryPrompt(
      _sampleSelection(styleId: 'webtoon'),
    );
    final toon3d = buildMaskCategoryPrompt(_sampleSelection(styleId: 'toon3d'));
    final toyFigure = buildMaskCategoryPrompt(
      _sampleSelection(styleId: 'toyFigure'),
    );

    expect(webtoon, contains('soft airbrushed webtoon-inspired'));
    expect(webtoon, contains('no contour strokes'));
    expect(toon3d, contains('polished 3D animated character render'));
    expect(toyFigure, contains('designer toy figure portrait'));
    expect(webtoon, isNot(contains('semi-matte cartoon surface')));
    expect(toon3d, isNot(contains('semi-matte cartoon surface')));
    expect(toyFigure, isNot(contains('semi-matte cartoon surface')));
  });

  test('category prompt varies skin tone separately from color theme', () {
    final porcelain = buildMaskCategoryPrompt(
      _sampleSelection(skinToneId: 'porcelainIvory'),
    );
    final olive = buildMaskCategoryPrompt(
      _sampleSelection(skinToneId: 'oliveBeige'),
    );
    final stylized = buildMaskCategoryPrompt(
      _sampleSelection(skinToneId: 'lavenderPorcelain'),
    );

    expect(porcelain, contains('Skin tone: porcelain white'));
    expect(olive, contains('Skin tone: olive beige'));
    expect(stylized, contains('Skin tone: cool lavender porcelain'));
    expect(olive, contains('strawberry pink palette'));
  });

  test('skin tone category lists common tones before stylized tones', () {
    final skinTone = maskPromptCategories.firstWhere(
      (category) => category.id == 'skinTone',
    );
    final labels = skinTone.options.map((option) => option.labelKo).toList();

    expect(labels.take(3), <String>['살구색', '흰색', '검은색']);
    expect(labels.skip(labels.length - 3), <String>[
      '라벤더 포슬린',
      '펄 그레이',
      '민트 포슬린',
    ]);
  });

  test('color-selectable categories have visible swatch colors', () {
    for (final categoryId in <String>['skinTone', 'colorTheme']) {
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
  String skinToneId = 'roseBeige',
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
    faceShape: option('faceShape', 'oval'),
    eyes: option('eyes', 'largeRound'),
    expression: option('expression', 'neutral'),
    skinTone: option('skinTone', skinToneId),
    bangs: option('bangs', 'centerParted'),
    colorTheme: option('colorTheme', colorThemeId),
    extraRequest: extraRequest,
  );
}
