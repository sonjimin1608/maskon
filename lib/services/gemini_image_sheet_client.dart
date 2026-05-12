import 'dart:convert';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:path/path.dart' as p;

const String geminiMaskSheetModel = 'gemini-3.1-flash-image-preview';
const String geminiMaskSheetPromptVersion =
    'maskon_category_sheet_v6_strict_views';

typedef GeminiStatusChanged = void Function(String statusMessage);

class MaskPromptOption {
  const MaskPromptOption({
    required this.id,
    required this.labelKo,
    required this.fragment,
  });

  final String id;
  final String labelKo;
  final String fragment;
}

class MaskPromptCategory {
  const MaskPromptCategory({
    required this.id,
    required this.labelKo,
    required this.options,
  });

  final String id;
  final String labelKo;
  final List<MaskPromptOption> options;

  MaskPromptOption? optionById(String? id) {
    if (id == null) return null;
    for (final option in options) {
      if (option.id == id) return option;
    }
    return null;
  }
}

class MaskPromptSelection {
  const MaskPromptSelection({
    required this.gender,
    required this.style,
    required this.mood,
    required this.faceShape,
    required this.eyes,
    required this.expression,
    required this.outerSilhouette,
    required this.bangs,
    required this.colorTheme,
    this.extraRequest = '',
  });

  final MaskPromptOption gender;
  final MaskPromptOption style;
  final MaskPromptOption mood;
  final MaskPromptOption faceShape;
  final MaskPromptOption eyes;
  final MaskPromptOption expression;
  final MaskPromptOption outerSilhouette;
  final MaskPromptOption bangs;
  final MaskPromptOption colorTheme;
  final String extraRequest;
}

const List<MaskPromptCategory> maskPromptCategories = <MaskPromptCategory>[
  MaskPromptCategory(
    id: 'gender',
    labelKo: '성별',
    options: <MaskPromptOption>[
      MaskPromptOption(id: 'male', labelKo: '남성형', fragment: 'male-coded'),
      MaskPromptOption(id: 'female', labelKo: '여성형', fragment: 'female-coded'),
    ],
  ),
  MaskPromptCategory(
    id: 'style',
    labelKo: '스타일',
    options: <MaskPromptOption>[
      MaskPromptOption(id: 'webtoon', labelKo: '웹툰', fragment: 'webtoon style'),
      MaskPromptOption(
        id: 'semiRealToon',
        labelKo: '반실사 툰',
        fragment: 'semi-realistic toon style',
      ),
      MaskPromptOption(
        id: 'illustrationPortrait',
        labelKo: '일러스트 초상화',
        fragment: 'illustrated portrait style',
      ),
    ],
  ),
  MaskPromptCategory(
    id: 'mood',
    labelKo: '무드',
    options: <MaskPromptOption>[
      MaskPromptOption(id: 'cute', labelKo: '귀여운', fragment: 'cute mood'),
      MaskPromptOption(id: 'chic', labelKo: '시크한', fragment: 'chic mood'),
      MaskPromptOption(
        id: 'playful',
        labelKo: '장난기 있는',
        fragment: 'playful mood',
      ),
      MaskPromptOption(
        id: 'mysterious',
        labelKo: '신비로운',
        fragment: 'mysterious mood',
      ),
      MaskPromptOption(
        id: 'confident',
        labelKo: '자신감 있는',
        fragment: 'confident mood',
      ),
      MaskPromptOption(id: 'calm', labelKo: '차분한', fragment: 'calm mood'),
      MaskPromptOption(id: 'hip', labelKo: '힙한', fragment: 'hip mood'),
    ],
  ),
  MaskPromptCategory(
    id: 'faceShape',
    labelKo: '얼굴형',
    options: <MaskPromptOption>[
      MaskPromptOption(
        id: 'round',
        labelKo: '둥근형',
        fragment: 'round face shape',
      ),
      MaskPromptOption(id: 'oval', labelKo: '타원형', fragment: 'oval face shape'),
      MaskPromptOption(
        id: 'slim',
        labelKo: '갸름한형',
        fragment: 'slim face shape',
      ),
      MaskPromptOption(
        id: 'angular',
        labelKo: '각진형',
        fragment: 'angular face shape',
      ),
      MaskPromptOption(
        id: 'chubby',
        labelKo: '통통한형',
        fragment: 'chubby face shape',
      ),
    ],
  ),
  MaskPromptCategory(
    id: 'eyes',
    labelKo: '눈',
    options: <MaskPromptOption>[
      MaskPromptOption(
        id: 'simpleRound',
        labelKo: '단순한 둥근 눈',
        fragment: 'simple round human-like eyes with moderate size',
      ),
      MaskPromptOption(
        id: 'largeRound',
        labelKo: '또렷한 둥근 눈',
        fragment: 'round human-like eyes with moderate size',
      ),
      MaskPromptOption(
        id: 'crescent',
        labelKo: '초승달 눈',
        fragment: 'crescent eyes',
      ),
      MaskPromptOption(id: 'sharp', labelKo: '날카로운 눈', fragment: 'sharp eyes'),
      MaskPromptOption(
        id: 'halfLidded',
        labelKo: '반쯤 감긴 눈',
        fragment: 'half-lidded eyes',
      ),
      MaskPromptOption(
        id: 'gentle',
        labelKo: '부드러운 눈',
        fragment: 'gentle eyes',
      ),
      MaskPromptOption(id: 'upward', labelKo: '올라간 눈', fragment: 'upward eyes'),
    ],
  ),
  MaskPromptCategory(
    id: 'expression',
    labelKo: '표정',
    options: <MaskPromptOption>[
      MaskPromptOption(
        id: 'neutral',
        labelKo: '중립',
        fragment: 'neutral expression with a clear closed-mouth line',
      ),
      MaskPromptOption(
        id: 'blank',
        labelKo: '무표정',
        fragment: 'blank flat expression',
      ),
      MaskPromptOption(
        id: 'calm',
        labelKo: '차분한 표정',
        fragment: 'calm minimal expression',
      ),
      MaskPromptOption(
        id: 'subtleSmile',
        labelKo: '희미한 미소',
        fragment: 'very subtle closed-mouth smile',
      ),
      MaskPromptOption(
        id: 'confident',
        labelKo: '자신감 있는 표정',
        fragment: 'confident minimal expression',
      ),
    ],
  ),
  MaskPromptCategory(
    id: 'outerSilhouette',
    labelKo: '외곽 실루엣',
    options: <MaskPromptOption>[
      MaskPromptOption(
        id: 'basic',
        labelKo: '기본형',
        fragment: 'basic smooth outer silhouette',
      ),
      MaskPromptOption(
        id: 'longStraight',
        labelKo: '긴 직선형',
        fragment: 'long straight blocky hair-shell silhouette',
      ),
      MaskPromptOption(
        id: 'bob',
        labelKo: '단발형',
        fragment: 'bob cut blocky hair-shell silhouette',
      ),
      MaskPromptOption(
        id: 'layered',
        labelKo: '레이어드형',
        fragment: 'layered large-shape hair-shell silhouette',
      ),
      MaskPromptOption(
        id: 'sideVolume',
        labelKo: '옆 볼륨형',
        fragment: 'side-volume smooth hair-shell silhouette',
      ),
      MaskPromptOption(
        id: 'topVolume',
        labelKo: '윗 볼륨형',
        fragment: 'top-volume smooth hair-shell silhouette',
      ),
      MaskPromptOption(
        id: 'slim',
        labelKo: '슬림형',
        fragment: 'slim smooth outer silhouette',
      ),
    ],
  ),
  MaskPromptCategory(
    id: 'bangs',
    labelKo: '앞머리',
    options: <MaskPromptOption>[
      MaskPromptOption(id: 'none', labelKo: '없음', fragment: 'bare forehead'),
      MaskPromptOption(id: 'short', labelKo: '짧은 앞머리', fragment: 'short bangs'),
      MaskPromptOption(
        id: 'rounded',
        labelKo: '둥근 앞머리',
        fragment: 'rounded bangs',
      ),
      MaskPromptOption(
        id: 'centerParted',
        labelKo: '가르마 앞머리',
        fragment: 'center-parted bangs',
      ),
      MaskPromptOption(
        id: 'sideParted',
        labelKo: '사이드 앞머리',
        fragment: 'side-parted bangs',
      ),
      MaskPromptOption(
        id: 'softLayered',
        labelKo: '부드러운 레이어드 앞머리',
        fragment: 'soft layered bangs',
      ),
    ],
  ),
  MaskPromptCategory(
    id: 'colorTheme',
    labelKo: '색상 테마',
    options: <MaskPromptOption>[
      MaskPromptOption(
        id: 'creamBeige',
        labelKo: '크림 베이지',
        fragment: 'cream beige hair-shell and accent palette',
      ),
      MaskPromptOption(
        id: 'peachPink',
        labelKo: '피치 핑크',
        fragment: 'peach pink hair-shell and accent palette',
      ),
      MaskPromptOption(
        id: 'strawberryPink',
        labelKo: '스트로베리 핑크',
        fragment: 'strawberry pink hair-shell and accent palette',
      ),
      MaskPromptOption(
        id: 'lavenderPurple',
        labelKo: '라벤더 퍼플',
        fragment: 'lavender purple hair-shell and accent palette',
      ),
      MaskPromptOption(
        id: 'sodaBlue',
        labelKo: '소다 블루',
        fragment: 'soda blue hair-shell and accent palette',
      ),
      MaskPromptOption(
        id: 'mintGreen',
        labelKo: '민트 그린',
        fragment: 'mint green hair-shell and accent palette',
      ),
      MaskPromptOption(
        id: 'lemonYellow',
        labelKo: '레몬 옐로',
        fragment: 'lemon yellow hair-shell and accent palette',
      ),
      MaskPromptOption(
        id: 'orangeCoral',
        labelKo: '오렌지 코랄',
        fragment: 'orange coral hair-shell and accent palette',
      ),
      MaskPromptOption(
        id: 'cherryRed',
        labelKo: '체리 레드',
        fragment: 'cherry red hair-shell and accent palette',
      ),
      MaskPromptOption(
        id: 'blackWhite',
        labelKo: '블랙 화이트',
        fragment: 'black and white hair-shell and accent palette',
      ),
      MaskPromptOption(
        id: 'blackPurple',
        labelKo: '블랙 퍼플',
        fragment: 'black and purple hair-shell and accent palette',
      ),
      MaskPromptOption(
        id: 'blackMint',
        labelKo: '블랙 민트',
        fragment: 'black and mint hair-shell and accent palette',
      ),
      MaskPromptOption(
        id: 'darkBrownBlueGray',
        labelKo: '다크 브라운 블루 그레이',
        fragment: 'dark brown blue-gray hair-shell and accent palette',
      ),
    ],
  ),
];

String buildMaskCategoryPrompt(MaskPromptSelection selection) {
  final extraRequest = selection.extraRequest.trim();
  final traits = <String>[
    selection.gender.fragment,
    selection.style.fragment,
    selection.mood.fragment,
    selection.faceShape.fragment,
    selection.eyes.fragment,
    selection.expression.fragment,
    selection.outerSilhouette.fragment,
    selection.bangs.fragment,
    selection.colorTheme.fragment,
  ].join(', ');
  final prompt =
      '''
stylized cartoon full-face character mask, $traits. Neutral peach face surface; palette colors the hair shell and small accents. Wearable digital character shell, non-photorealistic, semi-matte cartoon surface, readable facial landmarks, moderate human-like eyes, no oversized/chibi eyes, cohesive hair-shell volume, closed back-of-head shell, solid rear exterior, 3D/AR tracking friendly.
${extraRequest.isEmpty ? '' : 'Extra design detail to preserve in every view: $extraRequest'}
''';
  return prompt.trim();
}

String buildGeminiMaskSheetPrompt(String userPrompt) {
  final trimmedPrompt = userPrompt.trim();
  return '''
Prompt template: $geminiMaskSheetPromptVersion

Create one square 2x2 orthographic product sheet for multiview-to-3D reconstruction.

Design:
$trimmedPrompt

Layout:
- top-left: front exterior view, exact 0-degree front view
- top-right: left-facing exterior side profile, exact 90-degree side view, nose points to the left edge
- bottom-left: right-facing exterior side profile, exact 90-degree side view, nose points to the right edge
- bottom-right: back exterior view, exact 180-degree rear view

Use matching mask design, proportions, material, color, and scale in every quadrant.
Apply the Design, including any Extra design detail, consistently in all four views.
If the Design includes a special eye detail, every visible eye in the side views keeps that same detail.
Side views must be true side profiles, not three-quarter views.
Back exterior view shows the closed rear head and hair shell surface.
Centered orthographic views, equal scale, plain white background, clean product sheet.
No divider lines, borders, frames, text, labels, watermarks, logos, or extra objects.
Single centered mask object in each quadrant, ready for 3D reconstruction.
''';
}

class GeminiGeneratedSheet {
  const GeminiGeneratedSheet({
    required this.model,
    required this.prompt,
    required this.imageSheetFile,
  });

  final String model;
  final String prompt;
  final File imageSheetFile;
}

class GeminiImageSheetException implements Exception {
  const GeminiImageSheetException(this.message);

  final String message;

  @override
  String toString() => message;
}

class GeminiImageSheetClient {
  GeminiImageSheetClient({
    Dio? dio,
    this.model = geminiMaskSheetModel,
    List<Duration>? retryDelays,
  }) : _dio =
           dio ??
           Dio(
             BaseOptions(
               baseUrl: 'https://generativelanguage.googleapis.com/v1beta',
               connectTimeout: const Duration(seconds: 20),
               receiveTimeout: const Duration(minutes: 10),
             ),
           ),
       _retryDelays =
           retryDelays ??
           const <Duration>[
             Duration(seconds: 2),
             Duration(seconds: 5),
             Duration(seconds: 10),
           ];

  final Dio _dio;
  final String model;
  final List<Duration> _retryDelays;

  Future<GeminiGeneratedSheet> generateMaskSheet({
    required String apiKey,
    required String userPrompt,
    required Directory outputDirectory,
    GeminiStatusChanged? onStatus,
  }) async {
    final totalWatch = Stopwatch()..start();
    final normalizedKey = apiKey.trim();
    if (normalizedKey.isEmpty) {
      throw const GeminiImageSheetException(
        'GEMINI_API_KEY가 비어 있습니다. .env에 API 키를 넣어주세요.',
      );
    }

    if (userPrompt.trim().isEmpty) {
      throw const GeminiImageSheetException('마스크 프롬프트를 입력해주세요.');
    }

    final prompt = buildGeminiMaskSheetPrompt(userPrompt);
    final response = await _postGenerateContent(
      apiKey: normalizedKey,
      prompt: prompt,
      onStatus: onStatus,
    );
    onStatus?.call('Gemini 응답 수신 (${_formatElapsed(totalWatch.elapsed)})');
    final extractWatch = Stopwatch()..start();
    onStatus?.call('Gemini 이미지 추출 중');
    final imageBytes = _extractImageBytes(response.data);
    onStatus?.call(
      'Gemini 이미지 추출 완료 ${_formatBytes(imageBytes.length)} (${_formatElapsed(extractWatch.elapsed)})',
    );

    final saveWatch = Stopwatch()..start();
    onStatus?.call('Gemini 이미지시트 저장 중');
    await outputDirectory.create(recursive: true);
    final imageSheetFile = File(
      p.join(
        outputDirectory.path,
        'gemini_mask_sheet_${DateTime.now().millisecondsSinceEpoch}.png',
      ),
    );
    await imageSheetFile.writeAsBytes(imageBytes, flush: true);
    onStatus?.call(
      'Gemini 이미지시트 저장 완료 (${_formatElapsed(saveWatch.elapsed)}, 전체 ${_formatElapsed(totalWatch.elapsed)})',
    );

    return GeminiGeneratedSheet(
      model: model,
      prompt: prompt,
      imageSheetFile: imageSheetFile,
    );
  }

  Future<Response<Object?>> _postGenerateContent({
    required String apiKey,
    required String prompt,
    GeminiStatusChanged? onStatus,
  }) async {
    var lastProgressUpdate = DateTime.fromMillisecondsSinceEpoch(0);
    for (var attempt = 0; attempt <= _retryDelays.length; attempt += 1) {
      try {
        final requestWatch = Stopwatch()..start();
        onStatus?.call(
          attempt == 0 ? 'Gemini 요청 전송' : 'Gemini 요청 재시도 ${attempt + 1}',
        );
        return await _dio.post<Object?>(
          '/models/$model:generateContent',
          data: <String, Object>{
            'contents': <Object>[
              <String, Object>{
                'parts': <Object>[
                  <String, String>{'text': prompt},
                ],
              },
            ],
            'generationConfig': <String, Object>{
              'responseModalities': <String>['TEXT', 'IMAGE'],
              'imageConfig': <String, String>{
                'aspectRatio': '1:1',
                'imageSize': '1K',
              },
            },
          },
          options: Options(
            headers: <String, String>{
              'x-goog-api-key': apiKey,
              Headers.contentTypeHeader: Headers.jsonContentType,
            },
          ),
          onReceiveProgress: (received, total) {
            if (received <= 0) return;
            final now = DateTime.now();
            if (now.difference(lastProgressUpdate) <
                    const Duration(milliseconds: 500) &&
                received != total) {
              return;
            }
            lastProgressUpdate = now;
            if (total > 0) {
              onStatus?.call(
                'Gemini 응답 다운로드 ${_formatBytes(received)} / ${_formatBytes(total)} (${_formatElapsed(requestWatch.elapsed)})',
              );
            } else {
              onStatus?.call(
                'Gemini 응답 다운로드 ${_formatBytes(received)} (${_formatElapsed(requestWatch.elapsed)})',
              );
            }
          },
        );
      } on DioException catch (error) {
        if (attempt == _retryDelays.length || !_isRetryable(error)) {
          throw GeminiImageSheetException(_formatDioError(error));
        }
        await Future<void>.delayed(_retryDelays[attempt]);
      }
    }

    throw const GeminiImageSheetException('Gemini 이미지 생성 요청에 실패했습니다.');
  }

  List<int> _extractImageBytes(Object? raw) {
    if (raw is String) {
      try {
        return _extractImageBytes(jsonDecode(raw));
      } on FormatException {
        throw const GeminiImageSheetException('Gemini 응답이 JSON 형식이 아닙니다.');
      }
    }

    if (raw is! Map) {
      throw const GeminiImageSheetException('Gemini 응답 형식이 올바르지 않습니다.');
    }

    final candidates = raw['candidates'];
    if (candidates is List) {
      for (final candidate in candidates) {
        if (candidate is! Map) continue;
        final content = candidate['content'];
        if (content is! Map) continue;
        final parts = content['parts'];
        if (parts is! List) continue;
        for (final part in parts) {
          if (part is! Map) continue;
          final inlineData = part['inlineData'] ?? part['inline_data'];
          if (inlineData is! Map) continue;
          final data = inlineData['data'];
          if (data is String && data.isNotEmpty) {
            try {
              return base64Decode(data);
            } on FormatException {
              throw const GeminiImageSheetException(
                'Gemini 이미지 데이터가 base64 형식이 아닙니다.',
              );
            }
          }
        }
      }
    }

    throw const GeminiImageSheetException('Gemini 응답에 생성된 이미지가 없습니다.');
  }

  String _formatBytes(int bytes) {
    if (bytes < 1024) return '$bytes B';
    if (bytes < 1024 * 1024) return '${(bytes / 1024).toStringAsFixed(1)} KB';
    return '${(bytes / 1024 / 1024).toStringAsFixed(2)} MB';
  }

  String _formatElapsed(Duration elapsed) {
    final milliseconds = elapsed.inMilliseconds;
    if (milliseconds < 1000) return '${milliseconds}ms';
    return '${(milliseconds / 1000).toStringAsFixed(1)}s';
  }

  String _formatDioError(DioException error) {
    final status = error.response?.statusCode;
    final data = error.response?.data;
    final detail = _extractErrorMessage(data);
    final detailSuffix = detail == null ? '' : ': $detail';
    if (status == 503) {
      return 'Gemini 서비스가 일시적으로 과부하이거나 사용할 수 없습니다. 잠시 후 다시 시도해주세요. (HTTP 503$detailSuffix)';
    }
    if (status != null) return 'Gemini HTTP 오류 $status: $data';
    return 'Gemini 네트워크 오류: ${error.message}';
  }

  bool _isRetryable(DioException error) {
    final status = error.response?.statusCode;
    return status == 500 || status == 502 || status == 503 || status == 504;
  }

  String? _extractErrorMessage(Object? data) {
    if (data is Map) {
      final error = data['error'];
      if (error is Map) {
        final message = error['message'];
        if (message is String && message.isNotEmpty) return message;
      }
      final message = data['message'];
      if (message is String && message.isNotEmpty) return message;
    }
    if (data is String && data.isNotEmpty) return data;
    return null;
  }
}
