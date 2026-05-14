import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:maskon/services/gemini_image_sheet_client.dart';

void main() {
  test('front prompt keeps user prompt and excludes multiview rules', () {
    final prompt = buildGeminiFrontMaskPrompt('silver chrome cat portrait');

    expect(prompt, contains(geminiFrontMaskPromptVersion));
    expect(prompt, contains('silver chrome cat portrait'));
    expect(prompt, contains('front-facing portrait image'));
    expect(prompt, contains('single centered front portrait view'));
    expect(prompt, contains('exact 0-degree front view'));
    expect(prompt, contains('no facial shadows'));
    expect(prompt, contains('dark edges along the facial outline'));
    expect(prompt, contains('MediaPipe face landmark detection'));
    expect(prompt.toLowerCase(), isNot(contains('mask')));
    expect(prompt, isNot(contains('2x2')));
    expect(prompt, isNot(contains('side profile')));
    expect(prompt, isNot(contains('back exterior')));
    expect(prompt, isNot(contains('Tripo')));
  });

  test('category prompt still includes compact tracking-safe traits', () {
    final prompt = buildMaskCategoryPrompt(_sampleSelection());

    expect(prompt, contains('Front-facing character portrait'));
    expect(prompt, contains('slightly attractive but natural'));
    expect(prompt, contains('Face shape lock'));
    expect(prompt, contains('clear eyes, brows, nose, visible mouth, chin'));
    expect(prompt, contains('Face material:'));
    expect(prompt, contains('uncovered lips'));
    expect(prompt, contains('moderate eyes'));
    expect(prompt, contains('no oversized/chibi eyes'));
    expect(prompt, isNot(contains('Neutral peach face')));
    expect(prompt.toLowerCase(), isNot(contains('mask')));
    expect(prompt.length, lessThan(700));
  });

  test('category prompt gives each style a distinct render lock', () {
    final webtoon = buildMaskCategoryPrompt(
      _sampleSelection(styleId: 'webtoon'),
    );
    final toon3d = buildMaskCategoryPrompt(_sampleSelection(styleId: 'toon3d'));
    final toyFigure = buildMaskCategoryPrompt(
      _sampleSelection(styleId: 'toyFigure'),
    );

    expect(webtoon, contains('flat 2D webtoon art'));
    expect(toon3d, contains('polished 3D animated character render'));
    expect(toyFigure, contains('designer toy figure portrait'));
    expect(webtoon, isNot(contains('semi-matte cartoon surface')));
    expect(toon3d, isNot(contains('semi-matte cartoon surface')));
    expect(toyFigure, isNot(contains('semi-matte cartoon surface')));
  });

  test('category prompt varies face material from color theme', () {
    final cream = buildMaskCategoryPrompt(
      _sampleSelection(colorThemeId: 'creamBeige'),
    );
    final mint = buildMaskCategoryPrompt(
      _sampleSelection(colorThemeId: 'mintGreen'),
    );
    final blackMint = buildMaskCategoryPrompt(
      _sampleSelection(colorThemeId: 'blackMint'),
    );

    expect(cream, contains('porcelain-matte ivory skin'));
    expect(mint, contains('satin painted face surface'));
    expect(blackMint, contains('smooth resin face'));
  });

  test('calls Gemini image generation and writes front image bytes', () async {
    final temp = await Directory.systemTemp.createTemp('maskon_gemini_front_');
    addTearDown(() async => temp.delete(recursive: true));
    final statuses = <String>[];

    final imageBytes = Uint8List.fromList(<int>[0x89, 0x50, 0x4e, 0x47]);
    final fake = _FakeAdapter(<_FakeResponse>[
      _json(<String, Object>{
        'candidates': <Object>[
          <String, Object>{
            'content': <String, Object>{
              'parts': <Object>[
                <String, Object>{
                  'inlineData': <String, String>{
                    'mimeType': 'image/png',
                    'data': base64Encode(imageBytes),
                  },
                },
              ],
            },
          },
        ],
      }),
    ]);
    final dio = Dio(
      BaseOptions(baseUrl: 'https://generativelanguage.googleapis.com/v1beta'),
    )..httpClientAdapter = fake;

    final result = await GeminiFrontMaskClient(dio: dio).generateFrontMask(
      apiKey: 'gemini_test_key',
      userPrompt: 'opal butterfly portrait',
      outputDirectory: temp,
      onStatus: statuses.add,
    );

    expect(result.model, geminiFrontMaskModel);
    expect(result.prompt, contains(geminiFrontMaskPromptVersion));
    expect(result.prompt, contains('opal butterfly portrait'));
    expect(result.frontMaskFile.path, contains('gemini_front_mask_'));
    expect(await result.frontMaskFile.readAsBytes(), imageBytes);

    final request = fake.requests.single;
    expect(
      '${request.method} ${request.path}',
      'POST /models/$geminiFrontMaskModel:generateContent',
    );
    expect(request.headers['x-goog-api-key'], 'gemini_test_key');

    final body = request.data as Map<dynamic, dynamic>;
    final generationConfig = body['generationConfig'] as Map<dynamic, dynamic>;
    final imageConfig =
        generationConfig['imageConfig'] as Map<dynamic, dynamic>;
    expect(generationConfig['responseModalities'], <String>['IMAGE']);
    expect(imageConfig['aspectRatio'], '1:1');
    expect(imageConfig['imageSize'], '1K');
    expect(statuses, contains('Gemini 정면 이미지 저장 중'));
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
          contains('GEMINI_API_KEY'),
        ),
      ),
    );
  });

  test('throws readable error when Gemini returns no image', () async {
    final fake = _FakeAdapter(<_FakeResponse>[
      _json(<String, Object>{
        'candidates': <Object>[
          <String, Object>{
            'content': <String, Object>{
              'parts': <Object>[
                <String, String>{'text': 'No image was generated.'},
              ],
            },
          },
        ],
      }),
    ]);
    final dio = Dio(
      BaseOptions(baseUrl: 'https://generativelanguage.googleapis.com/v1beta'),
    )..httpClientAdapter = fake;

    expect(
      () => GeminiFrontMaskClient(dio: dio).generateFrontMask(
        apiKey: 'gemini_test_key',
        userPrompt: 'portrait',
        outputDirectory: Directory.systemTemp,
      ),
      throwsA(isA<GeminiFrontMaskException>()),
    );
  });

  test('does not retry when Gemini returns 503', () async {
    final fake = _FakeAdapter(<_FakeResponse>[
      _json(<String, Object>{
        'error': <String, Object>{'message': 'model overloaded'},
      }, statusCode: 503),
      _json(<String, Object>{'unused': true}),
    ]);
    final dio = Dio(
      BaseOptions(baseUrl: 'https://generativelanguage.googleapis.com/v1beta'),
    )..httpClientAdapter = fake;

    await expectLater(
      () => GeminiFrontMaskClient(dio: dio).generateFrontMask(
        apiKey: 'gemini_test_key',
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

  test('does not retry when Gemini times out', () async {
    final fake = _ThrowingAdapter(
      (options) => DioException.receiveTimeout(
        timeout: const Duration(minutes: 2),
        requestOptions: options,
      ),
    );
    final dio = Dio(
      BaseOptions(baseUrl: 'https://generativelanguage.googleapis.com/v1beta'),
    )..httpClientAdapter = fake;

    await expectLater(
      () => GeminiFrontMaskClient(dio: dio).generateFrontMask(
        apiKey: 'gemini_test_key',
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
    outerSilhouette: option('outerSilhouette', 'bob'),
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
