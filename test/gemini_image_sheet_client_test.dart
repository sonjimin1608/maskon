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

    expect(prompt, contains(geminiMaskSheetPromptVersion));
    expect(prompt, contains('silver chrome cat mask'));
    expect(prompt, contains('top-left: front exterior view'));
    expect(prompt, contains('exact 0-degree front view'));
    expect(prompt, contains('left-facing exterior side profile'));
    expect(prompt, contains('nose points to the left edge'));
    expect(prompt, contains('right-facing exterior side profile'));
    expect(prompt, contains('nose points to the right edge'));
    expect(prompt, contains('bottom-right: back exterior view'));
    expect(prompt, contains('exact 180-degree rear view'));
    expect(prompt, contains('consistently in all four views'));
    expect(prompt, contains('visible eye in the side views'));
    expect(prompt, contains('not three-quarter views'));
    expect(prompt, contains('closed rear head and hair shell surface'));
    expect(prompt, contains('plain white background'));
    expect(prompt, contains('No divider lines'));
    expect(prompt, contains('clean product sheet'));
    expect(prompt, contains('Single centered mask object'));
    expect(prompt, isNot(contains('Required qualities')));
    expect(prompt, isNot(contains('Avoid:')));
    expect(prompt, isNot(contains('Do not include')));
    expect(prompt, isNot(contains('Only ')));
    expect(prompt, isNot(contains('unlabeled')));
  });

  test(
    'category prompt includes selected traits and essential constraints',
    () {
      final prompt = buildMaskCategoryPrompt(_sampleSelection());

      expect(prompt, contains('stylized cartoon full-face character mask'));
      expect(prompt, contains('Wearable digital character shell'));
      expect(prompt, contains('non-photorealistic'));
      expect(prompt, contains('3D/AR tracking friendly'));
      expect(prompt, contains('oval face shape'));
      expect(prompt, contains('round human-like eyes with moderate size'));
      expect(
        prompt,
        contains('neutral expression with a clear closed-mouth line'),
      );
      expect(prompt, contains('bob cut blocky hair-shell silhouette'));
      expect(prompt, contains('center-parted bangs'));
      expect(prompt, contains('strawberry pink hair-shell and accent palette'));
      expect(prompt, contains('Neutral peach face surface'));
      expect(
        prompt,
        contains('palette colors the hair shell and small accents'),
      );
      expect(prompt, contains('semi-matte cartoon surface'));
      expect(prompt, contains('closed back-of-head shell'));
      expect(prompt, contains('solid rear exterior'));
      expect(prompt, contains('readable facial landmarks'));
      expect(prompt, contains('moderate human-like eyes'));
      expect(prompt, contains('no oversized/chibi eyes'));
      expect(prompt, contains('cohesive hair-shell volume'));
    },
  );

  test('category prompt stays compact like a direct user prompt', () {
    final prompt = buildMaskCategoryPrompt(_sampleSelection());

    expect(prompt.length, lessThan(650));
    expect(prompt, contains('neutral expression with a clear closed-mouth line'));
    expect(prompt, isNot(contains('minimal unadorned design')));
    expect(prompt, isNot(contains('flat closed-mouth neutral expression')));
    expect(prompt, isNot(contains('simple durable forms')));
    expect(prompt, isNot(contains('strawberry pink color theme')));
    expect(prompt, isNot(contains('accessory-free')));
    expect(prompt, isNot(contains('not a real human face')));
    expect(prompt, isNot(contains('no accessories')));
    expect(prompt, isNot(contains('no thin fragile parts')));
    expect(prompt, isNot(contains('Required qualities')));
    expect(prompt, isNot(contains('Selected traits')));
    expect(prompt, isNot(contains('Avoid:')));
    expect(prompt, isNot(contains('Negative prompt fragment')));
    expect(prompt, isNot(contains('horror')));
    expect(prompt, isNot(contains('gore')));
    expect(prompt, isNot(contains('skull')));
    expect(prompt, isNot(contains('zombie')));
    expect(prompt, isNot(contains('celebrity likeness')));
    expect(prompt, isNot(contains('idol likeness')));
    expect(prompt, isNot(contains('famous character')));
    expect(prompt, isNot(contains('copyrighted character')));
  });

  test('style category exposes the MediaPipe-safe style set', () {
    final styleCategory = maskPromptCategories.firstWhere(
      (category) => category.id == 'style',
    );

    expect(
      styleCategory.options.map((option) => option.id),
      <String>['webtoon', 'semiRealToon', 'illustrationPortrait'],
    );
  });

  test('category prompt includes extra request only when provided', () {
    final withExtra = buildMaskCategoryPrompt(
      _sampleSelection(extraRequest: 'slightly softer cheeks'),
    );
    final withoutExtra = buildMaskCategoryPrompt(_sampleSelection());

    expect(
      withExtra,
      contains('Extra design detail to preserve in every view:'),
    );
    expect(withExtra, contains('slightly softer cheeks'));
    expect(withoutExtra, isNot(contains('Extra design detail')));
  });

  test('calls Gemini image generation and writes inline image bytes', () async {
    final temp = await Directory.systemTemp.createTemp('maskon_gemini_test_');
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

    final result = await GeminiImageSheetClient(dio: dio).generateMaskSheet(
      apiKey: 'gemini_test_key',
      userPrompt: 'opal butterfly mask',
      outputDirectory: temp,
      onStatus: statuses.add,
    );

    expect(result.model, geminiMaskSheetModel);
    expect(result.prompt, contains(geminiMaskSheetPromptVersion));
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
    expect(generationConfig['responseModalities'], <String>['TEXT', 'IMAGE']);
    expect(imageConfig['aspectRatio'], '1:1');
    expect(imageConfig['imageSize'], '1K');
    expect(statuses, contains('Gemini 요청 전송'));
    expect(statuses.any((status) => status.startsWith('Gemini 응답 수신')), true);
    expect(statuses, contains('Gemini 이미지 추출 중'));
    expect(
      statuses.any((status) => status.startsWith('Gemini 이미지시트 저장 완료')),
      true,
    );
  });

  test(
    'extracts image when Dio returns Gemini response as JSON string',
    () async {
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
                    'inline_data': <String, String>{
                      'mimeType': 'image/png',
                      'data': base64Encode(imageBytes),
                    },
                  },
                ],
              },
            },
          ],
        }, contentType: Headers.textPlainContentType),
      ]);
      final dio = Dio(
        BaseOptions(
          baseUrl: 'https://generativelanguage.googleapis.com/v1beta',
        ),
      )..httpClientAdapter = fake;

      final result = await GeminiImageSheetClient(dio: dio).generateMaskSheet(
        apiKey: 'gemini_test_key',
        userPrompt: 'mask',
        outputDirectory: temp,
      );

      expect(await result.imageSheetFile.readAsBytes(), imageBytes);
    },
  );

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

  test('retries temporary Gemini 503 errors before succeeding', () async {
    final temp = await Directory.systemTemp.createTemp('maskon_gemini_test_');
    addTearDown(() async => temp.delete(recursive: true));

    final imageBytes = Uint8List.fromList(<int>[0x89, 0x50, 0x4e, 0x47]);
    final fake = _FakeAdapter(<_FakeResponse>[
      _json(<String, Object>{
        'error': <String, Object>{
          'code': 503,
          'message': 'The model is overloaded.',
        },
      }, statusCode: 503),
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

    final result =
        await GeminiImageSheetClient(
          dio: dio,
          retryDelays: const <Duration>[Duration.zero],
        ).generateMaskSheet(
          apiKey: 'gemini_test_key',
          userPrompt: 'mask',
          outputDirectory: temp,
        );

    expect(fake.requests, hasLength(2));
    expect(await result.imageSheetFile.readAsBytes(), imageBytes);
  });

  test('maps repeated Gemini 503 errors to a clear temporary error', () async {
    final fake = _FakeAdapter(<_FakeResponse>[
      _json(<String, Object>{
        'error': <String, Object>{
          'code': 503,
          'message': 'The model is overloaded.',
        },
      }, statusCode: 503),
      _json(<String, Object>{
        'error': <String, Object>{
          'code': 503,
          'message': 'The model is overloaded.',
        },
      }, statusCode: 503),
    ]);
    final dio = Dio(
      BaseOptions(baseUrl: 'https://generativelanguage.googleapis.com/v1beta'),
    )..httpClientAdapter = fake;

    expect(
      () =>
          GeminiImageSheetClient(
            dio: dio,
            retryDelays: const <Duration>[Duration.zero],
          ).generateMaskSheet(
            apiKey: 'gemini_test_key',
            userPrompt: 'mask',
            outputDirectory: Directory.systemTemp,
          ),
      throwsA(
        isA<GeminiImageSheetException>()
            .having((error) => error.message, 'message', contains('HTTP 503'))
            .having((error) => error.message, 'message', contains('일시적으로 과부하')),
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
    style: option('style', 'webtoon'),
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
