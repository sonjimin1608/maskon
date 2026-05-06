import 'dart:convert';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:path/path.dart' as p;

const String geminiMaskSheetModel = 'gemini-3.1-flash-image-preview';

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
      MaskPromptOption(
        id: 'toon3d',
        labelKo: '3D 툰',
        fragment: '3D toon style',
      ),
      MaskPromptOption(id: 'webtoon', labelKo: '웹툰', fragment: 'webtoon style'),
      MaskPromptOption(
        id: 'vinylToy',
        labelKo: '비닐 토이',
        fragment: 'vinyl toy style',
      ),
      MaskPromptOption(
        id: 'miniCharacter',
        labelKo: '미니 캐릭터',
        fragment: 'mini character style',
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
        fragment: 'simple round eyes',
      ),
      MaskPromptOption(
        id: 'largeRound',
        labelKo: '큰 둥근 눈',
        fragment: 'large round eyes',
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
        fragment: 'neutral flat expression',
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
      MaskPromptOption(id: 'none', labelKo: '없음', fragment: 'no bangs'),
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
        fragment: 'cream beige color theme',
      ),
      MaskPromptOption(
        id: 'peachPink',
        labelKo: '피치 핑크',
        fragment: 'peach pink color theme',
      ),
      MaskPromptOption(
        id: 'strawberryPink',
        labelKo: '스트로베리 핑크',
        fragment: 'strawberry pink color theme',
      ),
      MaskPromptOption(
        id: 'lavenderPurple',
        labelKo: '라벤더 퍼플',
        fragment: 'lavender purple color theme',
      ),
      MaskPromptOption(
        id: 'sodaBlue',
        labelKo: '소다 블루',
        fragment: 'soda blue color theme',
      ),
      MaskPromptOption(
        id: 'mintGreen',
        labelKo: '민트 그린',
        fragment: 'mint green color theme',
      ),
      MaskPromptOption(
        id: 'lemonYellow',
        labelKo: '레몬 옐로',
        fragment: 'lemon yellow color theme',
      ),
      MaskPromptOption(
        id: 'orangeCoral',
        labelKo: '오렌지 코랄',
        fragment: 'orange coral color theme',
      ),
      MaskPromptOption(
        id: 'cherryRed',
        labelKo: '체리 레드',
        fragment: 'cherry red color theme',
      ),
      MaskPromptOption(
        id: 'blackWhite',
        labelKo: '블랙 화이트',
        fragment: 'black and white color theme',
      ),
      MaskPromptOption(
        id: 'blackPurple',
        labelKo: '블랙 퍼플',
        fragment: 'black and purple color theme',
      ),
      MaskPromptOption(
        id: 'blackMint',
        labelKo: '블랙 민트',
        fragment: 'black and mint color theme',
      ),
      MaskPromptOption(
        id: 'darkBrownBlueGray',
        labelKo: '다크 브라운 블루 그레이',
        fragment: 'dark brown blue-gray color theme',
      ),
    ],
  ),
];

String buildMaskCategoryPrompt(MaskPromptSelection selection) {
  final positivePromptFragment = <String>[
    'stylized cartoon full-face character mask',
    'wearable digital character shell',
    'not a real human face',
    'non-photorealistic',
    'suitable for 3D reconstruction and AR face tracking',
    selection.gender.fragment,
    selection.style.fragment,
    selection.mood.fragment,
    selection.faceShape.fragment,
    selection.eyes.fragment,
    selection.expression.fragment,
    selection.outerSilhouette.fragment,
    selection.bangs.fragment,
    selection.colorTheme.fragment,
    'smooth semi-matte cartoon surface',
    'clear facial landmarks',
    'simple clean forms',
    'no thin fragile parts',
  ].join(', ');

  const negativePromptFragment = '''
realistic human face, photorealistic skin, animal face, robot face, monster face, horror, gore, skull, zombie, half mask, partial mask, open-face mask, exposed real face area, face paint, exaggerated smile, open mouth, aggressive expression, accessories, glasses, earrings, necklace, stickers, hat, complex ornaments, thin hair strands, individual hair fibers, fragile protruding parts, asymmetrical broken structure, distorted eyes, distorted mouth, unclear facial landmarks, overly detailed surface
''';

  final extraRequest = selection.extraRequest.trim();
  return '''
Positive prompt fragment:
$positivePromptFragment

Negative prompt fragment:
$negativePromptFragment

The result must be a stylized cartoon human-like full-face front mask, not a generic mask.
It must feel like a non-photorealistic wearable digital shell for a character face.
Keep the expression mostly flat, neutral, and easy to deform later with mesh animation.
Hair must be represented as large smooth silhouette masses, not thin strands.
Keep the shape simple, smooth, clean, and suitable for 3D conversion and AR face tracking.
${extraRequest.isEmpty ? '' : '\nAdditional user request:\n$extraRequest'}
''';
}

String buildGeminiMaskSheetPrompt(String userPrompt) {
  final trimmedPrompt = userPrompt.trim();
  return '''
Create a single square 2x2 orthographic multiview image sheet for a 3D mask model.

User design prompt:
$trimmedPrompt

Sheet layout requirements:
- top-left quadrant: front view
- top-right quadrant: left view
- bottom-left quadrant: right view
- bottom-right quadrant: back view

Keep the same mask design, proportions, material, color, and scale in all four views.
Use a simple white or very light neutral background.
Use centered orthographic product views, not perspective camera angles.
Do not include any text, labels, arrows, borders, watermarks, face, head, mannequin, or extra objects.
Make the mask the only subject and keep it suitable for multiview-to-3D reconstruction.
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
  GeminiImageSheetClient({Dio? dio, this.model = geminiMaskSheetModel})
    : _dio =
          dio ??
          Dio(
            BaseOptions(
              baseUrl: 'https://generativelanguage.googleapis.com/v1beta',
              connectTimeout: const Duration(seconds: 20),
              receiveTimeout: const Duration(minutes: 3),
            ),
          );

  final Dio _dio;
  final String model;

  Future<GeminiGeneratedSheet> generateMaskSheet({
    required String apiKey,
    required String userPrompt,
    required Directory outputDirectory,
  }) async {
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
    );
    final imageBytes = _extractImageBytes(response.data);

    await outputDirectory.create(recursive: true);
    final imageSheetFile = File(
      p.join(
        outputDirectory.path,
        'gemini_mask_sheet_${DateTime.now().millisecondsSinceEpoch}.png',
      ),
    );
    await imageSheetFile.writeAsBytes(imageBytes, flush: true);

    return GeminiGeneratedSheet(
      model: model,
      prompt: prompt,
      imageSheetFile: imageSheetFile,
    );
  }

  Future<Response<Object?>> _postGenerateContent({
    required String apiKey,
    required String prompt,
  }) async {
    try {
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
            'responseModalities': <String>['Image'],
            'imageConfig': <String, String>{
              'aspectRatio': '1:1',
              'imageSize': '2K',
            },
          },
        },
        options: Options(
          headers: <String, String>{
            'x-goog-api-key': apiKey,
            Headers.contentTypeHeader: Headers.jsonContentType,
          },
        ),
      );
    } on DioException catch (error) {
      throw GeminiImageSheetException(_formatDioError(error));
    }
  }

  List<int> _extractImageBytes(Object? raw) {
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

  String _formatDioError(DioException error) {
    final status = error.response?.statusCode;
    final data = error.response?.data;
    if (status != null) return 'Gemini HTTP 오류 $status: $data';
    return 'Gemini 네트워크 오류: ${error.message}';
  }
}
