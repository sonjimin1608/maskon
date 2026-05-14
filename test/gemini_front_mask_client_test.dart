import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:maskon/services/gemini_image_sheet_client.dart';
import 'package:maskon/widgets/mask_option_swatch.dart';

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

  test('calls GPT Image generation and writes front image bytes', () async {
    final temp = await Directory.systemTemp.createTemp(
      'maskon_gpt_image_front_',
    );
    addTearDown(() async => temp.delete(recursive: true));
    final statuses = <String>[];

    final imageBytes = Uint8List.fromList(<int>[0x89, 0x50, 0x4e, 0x47]);
    final fake = _FakeAdapter(<_FakeResponse>[
      _json(<String, Object>{
        'data': <Object>[
          <String, String>{'b64_json': base64Encode(imageBytes)},
        ],
      }),
    ]);
    final dio = Dio(BaseOptions(baseUrl: 'https://api.openai.com/v1'))
      ..httpClientAdapter = fake;

    final result = await GeminiFrontMaskClient(dio: dio).generateFrontMask(
      apiKey: 'openai_test_key',
      userPrompt: 'opal butterfly portrait',
      outputDirectory: temp,
      onStatus: statuses.add,
    );

    expect(result.model, geminiFrontMaskModel);
    expect(result.prompt, contains(geminiFrontMaskPromptVersion));
    expect(result.prompt, contains('opal butterfly portrait'));
    expect(result.frontMaskFile.path, contains('gpt_image_front_mask_'));
    expect(await result.frontMaskFile.readAsBytes(), imageBytes);

    final request = fake.requests.single;
    expect('${request.method} ${request.path}', 'POST /images/generations');
    expect(
      request.headers[HttpHeaders.authorizationHeader],
      'Bearer openai_test_key',
    );

    final body = request.data as Map<dynamic, dynamic>;
    expect(body['model'], geminiFrontMaskModel);
    expect(body['quality'], geminiFrontMaskQuality);
    expect(body['size'], '1024x1024');
    expect(body['output_format'], 'png');
    expect(statuses, contains('GPT Image 정면 이미지 저장 중'));
  });

  test('throws readable error when API key is missing', () async {
    expect(
      () => GeminiFrontMaskClient().generateFrontMask(
        apiKey: '',
        userPrompt: 'portrait',
        outputDirectory: Directory.systemTemp,
      ),
      throwsA(
        isA<GeminiFrontMaskException>().having(
          (error) => error.message,
          'message',
          contains('GPT_IMAGE_API_KEY'),
        ),
      ),
    );
  });

  test('throws readable error when GPT Image returns no image', () async {
    final fake = _FakeAdapter(<_FakeResponse>[
      _json(<String, Object>{'data': <Object>[]}),
    ]);
    final dio = Dio(BaseOptions(baseUrl: 'https://api.openai.com/v1'))
      ..httpClientAdapter = fake;

    expect(
      () => GeminiFrontMaskClient(dio: dio).generateFrontMask(
        apiKey: 'openai_test_key',
        userPrompt: 'portrait',
        outputDirectory: Directory.systemTemp,
      ),
      throwsA(isA<GeminiFrontMaskException>()),
    );
  });

  test('does not retry when GPT Image returns 503', () async {
    final fake = _FakeAdapter(<_FakeResponse>[
      _json(<String, Object>{
        'error': <String, Object>{'message': 'model overloaded'},
      }, statusCode: 503),
      _json(<String, Object>{'unused': true}),
    ]);
    final dio = Dio(BaseOptions(baseUrl: 'https://api.openai.com/v1'))
      ..httpClientAdapter = fake;

    await expectLater(
      () => GeminiFrontMaskClient(dio: dio).generateFrontMask(
        apiKey: 'openai_test_key',
        userPrompt: 'portrait',
        outputDirectory: Directory.systemTemp,
      ),
      throwsA(
        isA<GeminiFrontMaskException>().having(
          (error) => error.message,
          'message',
          allOf(contains('잠시 뒤 다시 시도해주세요'), contains('HTTP 503')),
        ),
      ),
    );
    expect(fake.requests, hasLength(1));
  });

  test('does not retry when GPT Image times out', () async {
    final fake = _ThrowingAdapter(
      (options) => DioException.receiveTimeout(
        timeout: const Duration(minutes: 7),
        requestOptions: options,
      ),
    );
    final dio = Dio(BaseOptions(baseUrl: 'https://api.openai.com/v1'))
      ..httpClientAdapter = fake;

    await expectLater(
      () => GeminiFrontMaskClient(dio: dio).generateFrontMask(
        apiKey: 'openai_test_key',
        userPrompt: 'portrait',
        outputDirectory: Directory.systemTemp,
      ),
      throwsA(
        isA<GeminiFrontMaskException>().having(
          (error) => error.message,
          'message',
          allOf(contains('응답 시간이 초과'), contains('잠시 뒤 다시 시도해주세요')),
        ),
      ),
    );
    expect(fake.requests, hasLength(1));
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

_FakeResponse _json(
  Map<String, Object> body, {
  int statusCode = 200,
  String contentType = Headers.jsonContentType,
}) {
  return _FakeResponse.json(
    body,
    statusCode: statusCode,
    contentType: contentType,
  );
}

class _FakeAdapter implements HttpClientAdapter {
  _FakeAdapter(this._responses);

  final List<_FakeResponse> _responses;
  final List<RequestOptions> requests = <RequestOptions>[];

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    requests.add(options);
    final response = _responses.removeAt(0);
    return response.toResponseBody();
  }

  @override
  void close({bool force = false}) {}
}

class _ThrowingAdapter implements HttpClientAdapter {
  _ThrowingAdapter(this._errorBuilder);

  final DioException Function(RequestOptions options) _errorBuilder;
  final List<RequestOptions> requests = <RequestOptions>[];

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    requests.add(options);
    throw _errorBuilder(options);
  }

  @override
  void close({bool force = false}) {}
}

class _FakeResponse {
  _FakeResponse.json(
    Map<String, Object> json, {
    this.statusCode = 200,
    String contentType = Headers.jsonContentType,
  }) : body = Uint8List.fromList(utf8.encode(jsonEncode(json))),
       headers = <String, List<String>>{
         Headers.contentTypeHeader: <String>[contentType],
       };

  final Uint8List body;
  final int statusCode;
  final Map<String, List<String>> headers;

  ResponseBody toResponseBody() {
    return ResponseBody(
      Stream<Uint8List>.value(body),
      statusCode,
      headers: headers,
    );
  }
}
