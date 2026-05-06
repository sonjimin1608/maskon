import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:maskon/services/gemini_image_sheet_client.dart';

void main() {
  test('prompt builder keeps user prompt and 2x2 view rules', () {
    final prompt = buildGeminiMaskSheetPrompt('silver chrome cat mask');

    expect(prompt, contains('silver chrome cat mask'));
    expect(prompt, contains('top-left quadrant: front view'));
    expect(prompt, contains('top-right quadrant: left view'));
    expect(prompt, contains('bottom-left quadrant: right view'));
    expect(prompt, contains('bottom-right quadrant: back view'));
    expect(prompt, contains('Do not include any text'));
  });

  test('category prompt includes selected traits and fixed constraints', () {
    final prompt = buildMaskCategoryPrompt(_sampleSelection());

    expect(prompt, contains('stylized cartoon full-face character mask'));
    expect(prompt, contains('wearable digital character shell'));
    expect(prompt, contains('not a real human face'));
    expect(prompt, contains('non-photorealistic'));
    expect(
      prompt,
      contains('suitable for 3D reconstruction and AR face tracking'),
    );
    expect(prompt, contains('oval face shape'));
    expect(prompt, contains('large round eyes'));
    expect(prompt, contains('neutral flat expression'));
    expect(prompt, contains('bob cut blocky hair-shell silhouette'));
    expect(prompt, contains('center-parted bangs'));
    expect(prompt, contains('strawberry pink color theme'));
    expect(prompt, contains('smooth semi-matte cartoon surface'));
    expect(prompt, contains('clear facial landmarks'));
    expect(prompt, contains('simple clean forms'));
    expect(prompt, contains('no thin fragile parts'));
  });

  test(
    'category prompt keeps negative constraints except celebrity copyright terms',
    () {
      final prompt = buildMaskCategoryPrompt(_sampleSelection());

      expect(prompt, contains('realistic human face'));
      expect(prompt, contains('photorealistic skin'));
      expect(prompt, contains('animal face'));
      expect(prompt, contains('robot face'));
      expect(prompt, contains('monster face'));
      expect(prompt, contains('half mask'));
      expect(prompt, contains('partial mask'));
      expect(prompt, contains('open-face mask'));
      expect(prompt, contains('exposed real face area'));
      expect(prompt, contains('exaggerated smile'));
      expect(prompt, contains('open mouth'));
      expect(prompt, contains('accessories'));
      expect(prompt, contains('glasses'));
      expect(prompt, contains('thin hair strands'));
      expect(prompt, contains('unclear facial landmarks'));
      expect(prompt, isNot(contains('celebrity likeness')));
      expect(prompt, isNot(contains('idol likeness')));
      expect(prompt, isNot(contains('famous character')));
      expect(prompt, isNot(contains('copyrighted character')));
    },
  );

  test('category prompt includes extra request only when provided', () {
    final withExtra = buildMaskCategoryPrompt(
      _sampleSelection(extraRequest: 'slightly softer cheeks'),
    );
    final withoutExtra = buildMaskCategoryPrompt(_sampleSelection());

    expect(withExtra, contains('Additional user request:'));
    expect(withExtra, contains('slightly softer cheeks'));
    expect(withoutExtra, isNot(contains('Additional user request:')));
  });

  test('calls Gemini image generation and writes inline image bytes', () async {
    final temp = await Directory.systemTemp.createTemp('maskon_gemini_test_');
    addTearDown(() async => temp.delete(recursive: true));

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

    final result = await GeminiImageSheetClient(dio: dio).generateMaskSheet(
      apiKey: 'gemini_test_key',
      userPrompt: 'opal butterfly mask',
      outputDirectory: temp,
    );

    expect(result.model, geminiMaskSheetModel);
    expect(result.prompt, contains('opal butterfly mask'));
    expect(await result.imageSheetFile.readAsBytes(), imageBytes);

    final request = fake.requests.single;
    expect(
      '${request.method} ${request.path}',
      'POST /models/$geminiMaskSheetModel:generateContent',
    );
    expect(request.headers['x-goog-api-key'], 'gemini_test_key');

    final body = request.data as Map<dynamic, dynamic>;
    final generationConfig = body['generationConfig'] as Map<dynamic, dynamic>;
    final imageConfig =
        generationConfig['imageConfig'] as Map<dynamic, dynamic>;
    expect(generationConfig['responseModalities'], <String>['Image']);
    expect(imageConfig['aspectRatio'], '1:1');
    expect(imageConfig['imageSize'], '2K');
  });

  test('throws readable error when API key is missing', () async {
    expect(
      () => GeminiImageSheetClient().generateMaskSheet(
        apiKey: '',
        userPrompt: 'mask',
        outputDirectory: Directory.systemTemp,
      ),
      throwsA(
        isA<GeminiImageSheetException>().having(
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
      () => GeminiImageSheetClient(dio: dio).generateMaskSheet(
        apiKey: 'gemini_test_key',
        userPrompt: 'mask',
        outputDirectory: Directory.systemTemp,
      ),
      throwsA(
        isA<GeminiImageSheetException>().having(
          (error) => error.message,
          'message',
          contains('생성된 이미지가 없습니다'),
        ),
      ),
    );
  });

  test('wraps Gemini HTTP errors as user-readable errors', () async {
    final fake = _FakeAdapter(<_FakeResponse>[
      _json(<String, Object>{
        'error': <String, Object>{'code': 403, 'message': 'permission denied'},
      }, statusCode: 403),
    ]);
    final dio = Dio(
      BaseOptions(baseUrl: 'https://generativelanguage.googleapis.com/v1beta'),
    )..httpClientAdapter = fake;

    expect(
      () => GeminiImageSheetClient(dio: dio).generateMaskSheet(
        apiKey: 'gemini_test_key',
        userPrompt: 'mask',
        outputDirectory: Directory.systemTemp,
      ),
      throwsA(
        isA<GeminiImageSheetException>().having(
          (error) => error.message,
          'message',
          contains('Gemini HTTP 오류 403'),
        ),
      ),
    );
  });
}

MaskPromptSelection _sampleSelection({String extraRequest = ''}) {
  MaskPromptOption option(String categoryId, String optionId) {
    final category = maskPromptCategories.firstWhere(
      (category) => category.id == categoryId,
    );
    return category.optionById(optionId)!;
  }

  return MaskPromptSelection(
    gender: option('gender', 'female'),
    style: option('style', 'toon3d'),
    mood: option('mood', 'calm'),
    faceShape: option('faceShape', 'oval'),
    eyes: option('eyes', 'largeRound'),
    expression: option('expression', 'neutral'),
    outerSilhouette: option('outerSilhouette', 'bob'),
    bangs: option('bangs', 'centerParted'),
    colorTheme: option('colorTheme', 'strawberryPink'),
    extraRequest: extraRequest,
  );
}

_FakeResponse _json(Map<String, Object> body, {int statusCode = 200}) {
  return _FakeResponse.json(body, statusCode: statusCode);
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

class _FakeResponse {
  _FakeResponse.json(Map<String, Object> json, {this.statusCode = 200})
    : body = Uint8List.fromList(utf8.encode(jsonEncode(json))),
      headers = <String, List<String>>{
        Headers.contentTypeHeader: <String>[Headers.jsonContentType],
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
