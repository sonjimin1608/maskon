import 'dart:convert';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:path/path.dart' as p;

const String geminiFrontMaskModel = 'gemini-3.1-flash-image-preview';
const String geminiFrontMaskPromptVersion = 'front_portrait_v2_single_view';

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
    labelKo: '성별 감성',
    options: <MaskPromptOption>[
      MaskPromptOption(id: 'male', labelKo: '남성적', fragment: 'male-coded'),
      MaskPromptOption(id: 'female', labelKo: '여성적', fragment: 'female-coded'),
    ],
  ),
  MaskPromptCategory(
    id: 'style',
    labelKo: '아트 스타일',
    options: <MaskPromptOption>[
      MaskPromptOption(
        id: 'toon3d',
        labelKo: '3D 애니메이션풍',
        fragment: '3D animated character style',
      ),
      MaskPromptOption(
        id: 'webtoon',
        labelKo: '웹툰풍',
        fragment: 'webtoon style',
      ),
      MaskPromptOption(
        id: 'toyFigure',
        labelKo: '피규어/토이풍',
        fragment: 'designer toy figure style',
      ),
    ],
  ),
  MaskPromptCategory(
    id: 'mood',
    labelKo: '전체 감성',
    options: <MaskPromptOption>[
      MaskPromptOption(
        id: 'cute',
        labelKo: '밝고 귀여운',
        fragment: 'bright cute mood',
      ),
      MaskPromptOption(
        id: 'chic',
        labelKo: '차분하고 시크한',
        fragment: 'calm chic mood',
      ),
      MaskPromptOption(
        id: 'playful',
        labelKo: '장난기 있는',
        fragment: 'playful mood',
      ),
      MaskPromptOption(
        id: 'mysterious',
        labelKo: '몽환적이고 신비로운',
        fragment: 'dreamy mysterious mood',
      ),
      MaskPromptOption(
        id: 'confident',
        labelKo: '자신감 넘치는',
        fragment: 'confident mood',
      ),
      MaskPromptOption(
        id: 'calm',
        labelKo: '잔잔하고 차분한',
        fragment: 'quiet calm mood',
      ),
      MaskPromptOption(
        id: 'hip',
        labelKo: '트렌디하고 힙한',
        fragment: 'trendy hip mood',
      ),
    ],
  ),
  MaskPromptCategory(
    id: 'faceShape',
    labelKo: '얼굴형',
    options: <MaskPromptOption>[
      MaskPromptOption(
        id: 'round',
        labelKo: '동그란 얼굴',
        fragment: 'round face with soft cheeks and rounded jaw',
      ),
      MaskPromptOption(
        id: 'oval',
        labelKo: '긴 달걀형 얼굴',
        fragment: 'oval face with longer balanced proportions',
      ),
      MaskPromptOption(
        id: 'slim',
        labelKo: '갸름한 얼굴',
        fragment: 'slim narrow face with tapered chin',
      ),
      MaskPromptOption(
        id: 'angular',
        labelKo: '각진 얼굴',
        fragment: 'angular face with visible jaw corners',
      ),
      MaskPromptOption(
        id: 'chubby',
        labelKo: '볼살이 통통한 얼굴',
        fragment: 'chubby face with full cheeks and soft chin',
      ),
    ],
  ),
  MaskPromptCategory(
    id: 'eyes',
    labelKo: '눈 모양',
    options: <MaskPromptOption>[
      MaskPromptOption(
        id: 'simpleRound',
        labelKo: '기본 둥근 눈',
        fragment: 'simple round human-like eyes with clear pupils',
      ),
      MaskPromptOption(
        id: 'largeRound',
        labelKo: '현실적인 비율의 큰 눈',
        fragment: 'round human-like eyes with clear iris/pupil contrast',
      ),
      MaskPromptOption(
        id: 'crescent',
        labelKo: '웃는 반달 눈',
        fragment: 'crescent eyes with crisp eyelid lines',
      ),
      MaskPromptOption(
        id: 'sharp',
        labelKo: '또렷하고 날카로운 눈',
        fragment: 'sharp human-like eyes with visible pupils',
      ),
      MaskPromptOption(
        id: 'halfLidded',
        labelKo: '반쯤 감긴 나른한 눈',
        fragment: 'half-lidded eyes with visible pupils',
      ),
      MaskPromptOption(
        id: 'gentle',
        labelKo: '부드러운 인상의 눈',
        fragment: 'gentle human-like eyes with clear pupils',
      ),
      MaskPromptOption(
        id: 'upward',
        labelKo: '살짝 올라간 눈',
        fragment: 'upward human-like eyes with clear pupils',
      ),
    ],
  ),
  MaskPromptCategory(
    id: 'expression',
    labelKo: '표정',
    options: <MaskPromptOption>[
      MaskPromptOption(
        id: 'neutral',
        labelKo: '자연스러운 중립',
        fragment: 'neutral expression with a clear closed-mouth line',
      ),
      MaskPromptOption(
        id: 'blank',
        labelKo: '포커페이스',
        fragment: 'blank flat expression',
      ),
      MaskPromptOption(
        id: 'calm',
        labelKo: '차분한 표정',
        fragment: 'calm minimal expression',
      ),
      MaskPromptOption(
        id: 'subtleSmile',
        labelKo: '살짝 미소 짓는 표정',
        fragment: 'very subtle closed-mouth smile',
      ),
      MaskPromptOption(
        id: 'confident',
        labelKo: '당당한 표정',
        fragment: 'confident minimal expression',
      ),
    ],
  ),
  MaskPromptCategory(
    id: 'outerSilhouette',
    labelKo: '헤어 실루엣',
    options: <MaskPromptOption>[
      MaskPromptOption(
        id: 'basic',
        labelKo: '기본형',
        fragment: 'basic smooth outer silhouette',
      ),
      MaskPromptOption(
        id: 'longStraight',
        labelKo: '긴 생머리',
        fragment: 'long straight blocky hair-shell silhouette',
      ),
      MaskPromptOption(
        id: 'bob',
        labelKo: '단발',
        fragment: 'bob cut blocky hair-shell silhouette',
      ),
      MaskPromptOption(
        id: 'layered',
        labelKo: '레이어드컷',
        fragment: 'layered large-shape hair-shell silhouette',
      ),
      MaskPromptOption(
        id: 'sideVolume',
        labelKo: '양 옆이 풍성한 스타일',
        fragment: 'side-volume smooth hair-shell silhouette',
      ),
      MaskPromptOption(
        id: 'topVolume',
        labelKo: '위쪽 볼륨 스타일',
        fragment: 'top-volume smooth hair-shell silhouette',
      ),
      MaskPromptOption(
        id: 'slim',
        labelKo: '슬림한 스타일',
        fragment: 'slim smooth outer silhouette',
      ),
    ],
  ),
  MaskPromptCategory(
    id: 'bangs',
    labelKo: '앞머리 스타일',
    options: <MaskPromptOption>[
      MaskPromptOption(
        id: 'none',
        labelKo: '앞머리 없음 (이마 노출)',
        fragment: 'bare forehead',
      ),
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
        labelKo: '옆으로 흘린 앞머리',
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
    labelKo: '컬러 조합',
    options: <MaskPromptOption>[
      MaskPromptOption(
        id: 'creamBeige',
        labelKo: '크림/베이지',
        fragment: 'cream beige hair-shell and accent palette',
      ),
      MaskPromptOption(
        id: 'peachPink',
        labelKo: '피치/핑크',
        fragment: 'peach pink hair-shell and accent palette',
      ),
      MaskPromptOption(
        id: 'strawberryPink',
        labelKo: '스트로베리 핑크',
        fragment: 'strawberry pink hair-shell and accent palette',
      ),
      MaskPromptOption(
        id: 'lavenderPurple',
        labelKo: '라벤더/퍼플',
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
        labelKo: '블랙/화이트',
        fragment: 'black and white hair-shell and accent palette',
      ),
      MaskPromptOption(
        id: 'blackPurple',
        labelKo: '블랙/퍼플',
        fragment: 'black and purple hair-shell and accent palette',
      ),
      MaskPromptOption(
        id: 'blackMint',
        labelKo: '블랙/민트',
        fragment: 'black and mint hair-shell and accent palette',
      ),
      MaskPromptOption(
        id: 'darkBrownBlueGray',
        labelKo: '다크 브라운 + 블루 그레이',
        fragment: 'dark brown blue-gray hair-shell and accent palette',
      ),
    ],
  ),
];

String buildMaskCategoryPrompt(MaskPromptSelection selection) {
  final extraRequest = selection.extraRequest.trim();
  final styleDirective = _styleDirective(selection.style);
  final faceSurfaceDirective = _faceSurfaceDirective(selection.colorTheme);
  final traits = <String>[
    selection.gender.fragment,
    selection.mood.fragment,
    selection.eyes.fragment,
    selection.expression.fragment,
    selection.outerSilhouette.fragment,
    selection.bangs.fragment,
    selection.colorTheme.fragment,
  ].join(', ');
  final prompt =
      '''
$styleDirective Face shape lock: ${selection.faceShape.fragment}. Front-facing character portrait, slightly attractive but natural, $traits. $faceSurfaceDirective clear eyes, brows, nose, visible mouth, chin for MediaPipe; uncovered lips, moderate eyes, no oversized/chibi eyes. Clear hair, 3D/AR friendly.
${extraRequest.isEmpty ? '' : 'Extra design detail to preserve in every view: $extraRequest'}
''';
  return prompt.trim();
}

String _styleDirective(MaskPromptOption style) {
  switch (style.id) {
    case 'toon3d':
      return 'Style lock: polished 3D animated character render, soft studio lighting, no flat ink-only style.';
    case 'webtoon':
      return 'Style lock: flat 2D webtoon art, ink outlines, cel shading, no plastic toy render.';
    case 'toyFigure':
      return 'Style lock: designer toy figure portrait, clean resin-like shapes, no paper illustration texture.';
    case 'semiRealToon':
      return 'Style lock: semi-realistic toon portrait, painted skin, soft highlights, no vinyl or clay.';
    case 'illustrationPortrait':
      return 'Style lock: painterly illustrated portrait, brush-like color texture, soft matte, no plastic or clay.';
  }
  return 'Style lock: ${style.fragment}.';
}

String _faceSurfaceDirective(MaskPromptOption colorTheme) {
  switch (colorTheme.id) {
    case 'creamBeige':
    case 'blackWhite':
      return 'Face material: porcelain-matte ivory skin, not peach-only;';
    case 'peachPink':
    case 'strawberryPink':
    case 'orangeCoral':
    case 'cherryRed':
      return 'Face material: natural skin, subtle blush, fine texture;';
    case 'lavenderPurple':
    case 'sodaBlue':
    case 'mintGreen':
      return 'Face material: satin painted face surface, soft grain;';
    case 'lemonYellow':
    case 'blackPurple':
    case 'blackMint':
    case 'darkBrownBlueGray':
      return 'Face material: smooth resin face, gentle tone variation;';
  }
  return 'Face material: varied face tone and texture;';
}

String buildGeminiFrontMaskPrompt(String userPrompt) {
  final trimmedPrompt = userPrompt.trim();
  return '''
Prompt template: $geminiFrontMaskPromptVersion

Create one square front-facing portrait image for MediaPipe face landmark detection.

Design:
$trimmedPrompt

Layout:
- single centered front portrait view, exact 0-degree front view
- full face visible, symmetrical, neutral head pose, looking straight ahead
- even lighting across the full face; no facial shadows, cast shadows, or dark edges along the facial outline

Plain white background, clean portrait image.
No divider lines, borders, frames, text, labels, watermarks, logos, side views, back views, or extra objects.
Single centered face and head portrait, ready for MediaPipe face landmark detection.
''';
}

class GeminiGeneratedFrontMask {
  const GeminiGeneratedFrontMask({
    required this.model,
    required this.prompt,
    required this.frontMaskFile,
  });

  final String model;
  final String prompt;
  final File frontMaskFile;
}

class GeminiFrontMaskException implements Exception {
  const GeminiFrontMaskException(this.message);

  final String message;

  @override
  String toString() => message;
}

class GeminiFrontMaskClient {
  GeminiFrontMaskClient({Dio? dio, this.model = geminiFrontMaskModel})
    : _dio =
          dio ??
          Dio(
            BaseOptions(
              baseUrl: 'https://generativelanguage.googleapis.com/v1beta',
              connectTimeout: _connectTimeout,
              sendTimeout: _sendTimeout,
              receiveTimeout: _receiveTimeout,
            ),
          );

  static const Duration _connectTimeout = Duration(seconds: 20);
  static const Duration _sendTimeout = Duration(seconds: 20);
  static const Duration _receiveTimeout = Duration(minutes: 2);

  final Dio _dio;
  final String model;

  Future<GeminiGeneratedFrontMask> generateFrontMask({
    required String apiKey,
    required String userPrompt,
    required Directory outputDirectory,
    GeminiStatusChanged? onStatus,
  }) async {
    final totalWatch = Stopwatch()..start();
    final normalizedKey = apiKey.trim();
    if (normalizedKey.isEmpty) {
      throw const GeminiFrontMaskException(
        'GEMINI_API_KEY가 비어 있습니다. .env에 API 키를 넣어주세요.',
      );
    }

    if (userPrompt.trim().isEmpty) {
      throw const GeminiFrontMaskException('이미지 프롬프트를 입력해주세요.');
    }

    final prompt = buildGeminiFrontMaskPrompt(userPrompt);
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
    onStatus?.call('Gemini 정면 이미지 저장 중');
    await outputDirectory.create(recursive: true);
    final frontMaskFile = File(
      p.join(
        outputDirectory.path,
        'gemini_front_mask_${DateTime.now().millisecondsSinceEpoch}.png',
      ),
    );
    await frontMaskFile.writeAsBytes(imageBytes, flush: true);
    onStatus?.call(
      'Gemini 정면 이미지 저장 완료 (${_formatElapsed(saveWatch.elapsed)}, 전체 ${_formatElapsed(totalWatch.elapsed)})',
    );

    return GeminiGeneratedFrontMask(
      model: model,
      prompt: prompt,
      frontMaskFile: frontMaskFile,
    );
  }

  Future<Response<Object?>> _postGenerateContent({
    required String apiKey,
    required String prompt,
    GeminiStatusChanged? onStatus,
  }) async {
    var lastProgressUpdate = DateTime.fromMillisecondsSinceEpoch(0);
    try {
      final requestWatch = Stopwatch()..start();
      onStatus?.call('Gemini 요청 전송');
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
            'responseModalities': <String>['IMAGE'],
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
      throw GeminiFrontMaskException(_formatDioError(error));
    }
  }

  List<int> _extractImageBytes(Object? raw) {
    if (raw is String) {
      try {
        return _extractImageBytes(jsonDecode(raw));
      } on FormatException {
        throw const GeminiFrontMaskException('Gemini 응답이 JSON 형식이 아닙니다.');
      }
    }

    if (raw is! Map) {
      throw const GeminiFrontMaskException('Gemini 응답 형식이 올바르지 않습니다.');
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
              throw const GeminiFrontMaskException(
                'Gemini 이미지 데이터가 base64 형식이 아닙니다.',
              );
            }
          }
        }
      }
    }

    throw const GeminiFrontMaskException('Gemini 응답에 생성된 이미지가 없습니다.');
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
    const retryHint = '잠시 뒤 다시 시도해주세요.';

    switch (error.type) {
      case DioExceptionType.connectionTimeout:
      case DioExceptionType.sendTimeout:
      case DioExceptionType.receiveTimeout:
        return 'Gemini 응답 시간이 초과되었습니다. $retryHint';
      case DioExceptionType.connectionError:
        return 'Gemini 네트워크 연결에 실패했습니다. 인터넷 연결을 확인한 뒤 $retryHint';
      case DioExceptionType.cancel:
        return 'Gemini 요청이 취소되었습니다. $retryHint';
      case DioExceptionType.badResponse:
      case DioExceptionType.badCertificate:
      case DioExceptionType.unknown:
        break;
    }

    if (status == 503) {
      return 'Gemini 서비스가 과부하 상태입니다. 요청이 복잡한 경우에도 발생할 수 있습니다. $retryHint (HTTP 503$detailSuffix)';
    }
    if (status != null) {
      return 'Gemini 요청에 실패했습니다. $retryHint (HTTP $status$detailSuffix)';
    }
    final message = error.message;
    final messageSuffix = message == null || message.isEmpty
        ? ''
        : ' ($message)';
    return 'Gemini 요청에 실패했습니다. $retryHint$messageSuffix';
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
