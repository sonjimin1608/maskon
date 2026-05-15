import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:path/path.dart' as p;
import 'package:supabase_flutter/supabase_flutter.dart';

const String geminiFrontMaskModel = 'gpt-image-2';
const String geminiFrontMaskQuality = 'medium';
const String geminiFrontMaskPromptVersion =
    'front_portrait_v5_skin_tone_clean_face_texture';

typedef GeminiStatusChanged = void Function(String statusMessage);

typedef FrontMaskFunctionInvoker =
    Future<Object?> Function({
      required String functionName,
      required Map<String, Object> body,
    });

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
    required this.skinTone,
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
  final MaskPromptOption skinTone;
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
        fragment: '3D animated style',
      ),
      MaskPromptOption(
        id: 'webtoon',
        labelKo: '웹툰풍',
        fragment: 'webtoon style',
      ),
      MaskPromptOption(
        id: 'toyFigure',
        labelKo: '피규어/토이풍',
        fragment: 'toy figure style',
      ),
    ],
  ),
  MaskPromptCategory(
    id: 'mood',
    labelKo: '전체 감성',
    options: <MaskPromptOption>[
      MaskPromptOption(id: 'cute', labelKo: '밝고 귀여운', fragment: 'bright cute'),
      MaskPromptOption(id: 'chic', labelKo: '차분하고 시크한', fragment: 'calm chic'),
      MaskPromptOption(id: 'playful', labelKo: '장난기 있는', fragment: 'playful'),
      MaskPromptOption(
        id: 'mysterious',
        labelKo: '몽환적이고 신비로운',
        fragment: 'dreamy mysterious',
      ),
      MaskPromptOption(
        id: 'confident',
        labelKo: '자신감 넘치는',
        fragment: 'confident',
      ),
      MaskPromptOption(id: 'calm', labelKo: '잔잔하고 차분한', fragment: 'quiet calm'),
      MaskPromptOption(id: 'hip', labelKo: '트렌디하고 힙한', fragment: 'trendy hip'),
    ],
  ),
  MaskPromptCategory(
    id: 'faceShape',
    labelKo: '얼굴형',
    options: <MaskPromptOption>[
      MaskPromptOption(
        id: 'round',
        labelKo: '동그란 얼굴',
        fragment: 'round soft face',
      ),
      MaskPromptOption(
        id: 'oval',
        labelKo: '긴 달걀형 얼굴',
        fragment: 'oval balanced face',
      ),
      MaskPromptOption(
        id: 'slim',
        labelKo: '갸름한 얼굴',
        fragment: 'slim tapered face',
      ),
      MaskPromptOption(
        id: 'angular',
        labelKo: '각진 얼굴',
        fragment: 'angular jaw face',
      ),
      MaskPromptOption(
        id: 'chubby',
        labelKo: '볼살이 통통한 얼굴',
        fragment: 'chubby soft face',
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
        fragment: 'simple round eyes',
      ),
      MaskPromptOption(
        id: 'largeRound',
        labelKo: '현실적인 비율의 큰 눈',
        fragment: 'round clear-pupil eyes',
      ),
      MaskPromptOption(
        id: 'crescent',
        labelKo: '웃는 반달 눈',
        fragment: 'crescent eyelid eyes',
      ),
      MaskPromptOption(
        id: 'sharp',
        labelKo: '또렷하고 날카로운 눈',
        fragment: 'sharp clear-pupil eyes',
      ),
      MaskPromptOption(
        id: 'halfLidded',
        labelKo: '반쯤 감긴 나른한 눈',
        fragment: 'half-lidded eyes',
      ),
      MaskPromptOption(
        id: 'gentle',
        labelKo: '부드러운 인상의 눈',
        fragment: 'gentle clear-pupil eyes',
      ),
      MaskPromptOption(
        id: 'upward',
        labelKo: '살짝 올라간 눈',
        fragment: 'upward clear-pupil eyes',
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
        fragment: 'neutral closed-mouth expression',
      ),
      MaskPromptOption(
        id: 'blank',
        labelKo: '포커페이스',
        fragment: 'blank expression',
      ),
      MaskPromptOption(
        id: 'calm',
        labelKo: '차분한 표정',
        fragment: 'calm expression',
      ),
      MaskPromptOption(
        id: 'subtleSmile',
        labelKo: '살짝 미소 짓는 표정',
        fragment: 'very subtle closed-mouth smile',
      ),
      MaskPromptOption(
        id: 'confident',
        labelKo: '당당한 표정',
        fragment: 'confident expression',
      ),
    ],
  ),
  MaskPromptCategory(
    id: 'skinTone',
    labelKo: '피부톤',
    options: <MaskPromptOption>[
      MaskPromptOption(
        id: 'warmPeach',
        labelKo: '살구색',
        fragment: 'apricot peach',
      ),
      MaskPromptOption(
        id: 'porcelainIvory',
        labelKo: '흰색',
        fragment: 'porcelain white',
      ),
      MaskPromptOption(
        id: 'deepCocoa',
        labelKo: '검은색',
        fragment: 'deep black brown',
      ),
      MaskPromptOption(id: 'softBeige', labelKo: '베이지', fragment: 'soft beige'),
      MaskPromptOption(
        id: 'roseBeige',
        labelKo: '로즈 베이지',
        fragment: 'rosy beige',
      ),
      MaskPromptOption(
        id: 'honeyGold',
        labelKo: '허니 골드',
        fragment: 'honey golden',
      ),
      MaskPromptOption(
        id: 'oliveBeige',
        labelKo: '올리브 베이지',
        fragment: 'olive beige',
      ),
      MaskPromptOption(
        id: 'sunTan',
        labelKo: '선탠 브론즈',
        fragment: 'sun-kissed bronze',
      ),
      MaskPromptOption(
        id: 'caramelBrown',
        labelKo: '카라멜 브라운',
        fragment: 'caramel brown',
      ),
      MaskPromptOption(
        id: 'lavenderPorcelain',
        labelKo: '라벤더 포슬린',
        fragment: 'cool lavender porcelain',
      ),
      MaskPromptOption(
        id: 'pearlGray',
        labelKo: '펄 그레이',
        fragment: 'pearl gray',
      ),
      MaskPromptOption(
        id: 'mintPorcelain',
        labelKo: '민트 포슬린',
        fragment: 'mint porcelain',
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
        fragment: 'cream beige palette',
      ),
      MaskPromptOption(
        id: 'peachPink',
        labelKo: '피치/핑크',
        fragment: 'peach pink palette',
      ),
      MaskPromptOption(
        id: 'strawberryPink',
        labelKo: '스트로베리 핑크',
        fragment: 'strawberry pink palette',
      ),
      MaskPromptOption(
        id: 'lavenderPurple',
        labelKo: '라벤더/퍼플',
        fragment: 'lavender purple palette',
      ),
      MaskPromptOption(
        id: 'sodaBlue',
        labelKo: '소다 블루',
        fragment: 'soda blue palette',
      ),
      MaskPromptOption(
        id: 'mintGreen',
        labelKo: '민트 그린',
        fragment: 'mint green palette',
      ),
      MaskPromptOption(
        id: 'lemonYellow',
        labelKo: '레몬 옐로',
        fragment: 'lemon yellow palette',
      ),
      MaskPromptOption(
        id: 'orangeCoral',
        labelKo: '오렌지 코랄',
        fragment: 'orange coral palette',
      ),
      MaskPromptOption(
        id: 'cherryRed',
        labelKo: '체리 레드',
        fragment: 'cherry red palette',
      ),
      MaskPromptOption(
        id: 'blackWhite',
        labelKo: '블랙/화이트',
        fragment: 'black-white palette',
      ),
      MaskPromptOption(
        id: 'blackPurple',
        labelKo: '블랙/퍼플',
        fragment: 'black-purple palette',
      ),
      MaskPromptOption(
        id: 'blackMint',
        labelKo: '블랙/민트',
        fragment: 'black-mint palette',
      ),
      MaskPromptOption(
        id: 'darkBrownBlueGray',
        labelKo: '다크 브라운 + 블루 그레이',
        fragment: 'dark brown blue-gray palette',
      ),
    ],
  ),
];

String buildMaskCategoryPrompt(MaskPromptSelection selection) {
  final extraRequest = selection.extraRequest.trim();
  final styleDirective = _styleDirective(selection.style);
  final skinToneDirective = _skinToneDirective(selection.skinTone);
  final traits = <String>[
    selection.gender.fragment,
    selection.mood.fragment,
    selection.eyes.fragment,
    selection.expression.fragment,
    selection.bangs.fragment,
    selection.colorTheme.fragment,
  ].join(', ');
  final details = <String>[
    '$styleDirective Front portrait: ${selection.faceShape.fragment}; $traits.',
    '$skinToneDirective clear eyes/brows/nose/mouth/chin, uncovered lips, moderate eyes, minimal bangs/sideburns.',
    if (extraRequest.isNotEmpty) 'Extra detail: $extraRequest',
  ];
  return details.join(' ');
}

String _styleDirective(MaskPromptOption style) {
  switch (style.id) {
    case 'toon3d':
      return 'Style: polished 3D animated character render.';
    case 'webtoon':
      return 'Style: soft airbrushed webtoon-inspired facial texture, no ink line art, no contour strokes.';
    case 'toyFigure':
      return 'Style: designer toy figure portrait.';
    case 'semiRealToon':
      return 'Style: semi-realistic toon portrait.';
    case 'illustrationPortrait':
      return 'Style: painterly illustrated portrait.';
  }
  return 'Style: ${style.fragment}.';
}

String _skinToneDirective(MaskPromptOption skinTone) {
  return 'Skin tone: ${skinTone.fragment};';
}

String buildGeminiFrontMaskPrompt(String userPrompt) {
  final trimmedPrompt = userPrompt.trim();
  return '''
Prompt template: $geminiFrontMaskPromptVersion

Generate one square 1:1 front-facing portrait image for MediaPipe face landmark detection.
Design: $trimmedPrompt
Centered full face, exact 0-degree view, neutral pose, even light, plain white background.
Visible eyes, brows, nose, closed mouth, and chin. No text, logos, borders, side views, accessories, neck, or clothing.
This is not a finished portrait; this is a clean facial texture map for AR face-patch deformation.
Keep the full MediaPipe face oval from forehead to chin skin-toned and clean.
Do not draw dark outlines, ink lines, cel-shaded borders, rim shadows, or contour strokes on the face silhouette, jaw, cheeks, chin, temples, or forehead.
Do not generate a full hairstyle or hair volume.
Only allow small front bangs above the forehead and thin sideburns near the temples.
Hair must not cover the cheeks, jawline, chin, lips, mouth area, or lower face contour.
''';
}

class GeminiGeneratedFrontMask {
  const GeminiGeneratedFrontMask({
    required this.model,
    required this.prompt,
    required this.frontMaskFile,
    this.jobId,
    this.clientRequestId,
  });

  final String model;
  final String prompt;
  final File frontMaskFile;
  final String? jobId;
  final String? clientRequestId;
}

class GeminiFrontMaskException implements Exception {
  const GeminiFrontMaskException(this.message);

  final String message;

  @override
  String toString() => message;
}

class GeminiFrontMaskClient {
  GeminiFrontMaskClient({
    SupabaseClient? supabaseClient,
    FrontMaskFunctionInvoker? functionInvoker,
    this.model = geminiFrontMaskModel,
    this.pollInterval = const Duration(seconds: 2),
    this.maxPollAttempts = 120,
  }) : _supabaseClient = supabaseClient,
       _functionInvoker = functionInvoker;

  static const String _functionName = 'generate-front-mask';

  final SupabaseClient? _supabaseClient;
  final FrontMaskFunctionInvoker? _functionInvoker;
  final String model;
  final Duration pollInterval;
  final int maxPollAttempts;

  Future<GeminiGeneratedFrontMask> generateFrontMask({
    required String userPrompt,
    required Directory outputDirectory,
    GeminiStatusChanged? onStatus,
    String? clientRequestId,
    String? identityId,
    String? identityHandle,
  }) async {
    final totalWatch = Stopwatch()..start();
    if (userPrompt.trim().isEmpty) {
      throw const GeminiFrontMaskException('이미지 프롬프트를 입력해주세요.');
    }

    final prompt = buildGeminiFrontMaskPrompt(userPrompt);
    final startedAt = DateTime.now();
    debugPrint(
      '[GPT Image] generation start ${_formatTimestamp(startedAt)} '
      'model=$model quality=$geminiFrontMaskQuality promptChars=${prompt.length}',
    );
    final startData = await _invokeGenerateFrontMask(
      body: _jobRequestBody(
        action: 'start',
        prompt: prompt,
        clientRequestId: clientRequestId,
        identityId: identityId,
        identityHandle: identityHandle,
      ),
      onStatus: onStatus,
    );
    if (_hasInlineImage(startData)) {
      final imageBytes = _extractImageBytes(startData);
      return _saveGeneratedFrontMask(
        imageBytes: imageBytes,
        prompt: prompt,
        outputDirectory: outputDirectory,
        totalWatch: totalWatch,
        modelName: model,
        onStatus: onStatus,
      );
    }

    final completedJob = await _waitForCompletedJob(
      _asMap(startData),
      prompt: prompt,
      onStatus: onStatus,
    );
    final imageBytes = await _extractJobImageBytes(completedJob);
    onStatus?.call('GPT Image 응답 수신 (${_formatElapsed(totalWatch.elapsed)})');
    return _saveGeneratedFrontMask(
      imageBytes: imageBytes,
      prompt: _stringValue(completedJob['prompt']) ?? prompt,
      outputDirectory: outputDirectory,
      totalWatch: totalWatch,
      modelName: _stringValue(completedJob['model']) ?? model,
      jobId: _jobId(completedJob),
      clientRequestId: _clientRequestId(completedJob),
      onStatus: onStatus,
    );
  }

  Future<GeminiGeneratedFrontMask?> resumeLatestFrontMask({
    required Directory outputDirectory,
    GeminiStatusChanged? onStatus,
    String? identityId,
  }) async {
    final totalWatch = Stopwatch()..start();
    final latestData = await _invokeGenerateFrontMask(
      body: <String, Object>{
        'action': 'latest',
        if (identityId != null && identityId.isNotEmpty)
          'identity_id': identityId,
      },
      onStatus: onStatus,
    );
    final latestJob = _asMap(latestData);
    final latestStatus = _stringValue(latestJob['status']);
    if (latestStatus == 'none' || latestStatus == 'failed') {
      return null;
    }

    final completedJob = await _waitForCompletedJob(
      latestJob,
      prompt: _stringValue(latestJob['prompt']) ?? '',
      onStatus: onStatus,
    );
    final imageBytes = await _extractJobImageBytes(completedJob);
    return _saveGeneratedFrontMask(
      imageBytes: imageBytes,
      prompt: _stringValue(completedJob['prompt']) ?? '',
      outputDirectory: outputDirectory,
      totalWatch: totalWatch,
      modelName: _stringValue(completedJob['model']) ?? model,
      jobId: _jobId(completedJob),
      clientRequestId: _clientRequestId(completedJob),
      onStatus: onStatus,
    );
  }

  Future<GeminiGeneratedFrontMask> _saveGeneratedFrontMask({
    required List<int> imageBytes,
    required String prompt,
    required Directory outputDirectory,
    required Stopwatch totalWatch,
    required String modelName,
    String? jobId,
    String? clientRequestId,
    GeminiStatusChanged? onStatus,
  }) async {
    final saveWatch = Stopwatch()..start();
    onStatus?.call('GPT Image 정면 이미지 저장 중');
    await outputDirectory.create(recursive: true);
    final frontMaskFile = File(
      p.join(
        outputDirectory.path,
        'gpt_image_front_mask_${DateTime.now().millisecondsSinceEpoch}.png',
      ),
    );
    await frontMaskFile.writeAsBytes(imageBytes, flush: true);
    final endedAt = DateTime.now();
    debugPrint(
      '[GPT Image] generation end ${_formatTimestamp(endedAt)} '
      'elapsed=${_formatElapsed(totalWatch.elapsed)} bytes=${imageBytes.length}',
    );
    onStatus?.call(
      'GPT Image 정면 이미지 저장 완료 ${_formatBytes(imageBytes.length)} (${_formatElapsed(saveWatch.elapsed)}, 전체 ${_formatElapsed(totalWatch.elapsed)})',
    );

    return GeminiGeneratedFrontMask(
      model: modelName,
      prompt: prompt,
      frontMaskFile: frontMaskFile,
      jobId: jobId,
      clientRequestId: clientRequestId,
    );
  }

  Future<Object?> _invokeGenerateFrontMask({
    required Map<String, Object> body,
    GeminiStatusChanged? onStatus,
  }) async {
    try {
      onStatus?.call('GPT Image request sent');
      debugPrint(
        '[GPT Image] Supabase function request sent '
        '${_formatTimestamp(DateTime.now())}',
      );

      final invoker = _functionInvoker;
      if (invoker != null) {
        return await invoker(functionName: _functionName, body: body);
      }

      final response = await (_supabaseClient ?? Supabase.instance.client)
          .functions
          .invoke(_functionName, body: body);
      return response.data;
    } on FunctionException catch (error) {
      debugPrint(
        '[GPT Image] Supabase function failed '
        '${_formatTimestamp(DateTime.now())} status=${error.status}',
      );
      throw GeminiFrontMaskException(_formatFunctionError(error));
    } catch (error) {
      debugPrint(
        '[GPT Image] Supabase function request failed '
        '${_formatTimestamp(DateTime.now())} error=$error',
      );
      throw const GeminiFrontMaskException(
        'GPT Image request failed. Please try again.',
      );
    }
  }

  Map<String, Object> _jobRequestBody({
    required String action,
    required String prompt,
    String? clientRequestId,
    String? identityId,
    String? identityHandle,
  }) {
    return <String, Object>{
      'action': action,
      'model': model,
      'prompt': prompt,
      'n': 1,
      'size': '1024x1024',
      'quality': geminiFrontMaskQuality,
      'output_format': 'png',
      if (clientRequestId != null && clientRequestId.isNotEmpty)
        'client_request_id': clientRequestId,
      if (identityId != null && identityId.isNotEmpty)
        'identity_id': identityId,
      if (identityHandle != null && identityHandle.isNotEmpty)
        'identity_handle': identityHandle,
    };
  }

  Future<Map<Object?, Object?>> _waitForCompletedJob(
    Map<Object?, Object?> initialJob, {
    required String prompt,
    GeminiStatusChanged? onStatus,
  }) async {
    var job = initialJob;
    final jobId = _jobId(job);
    if (jobId == null || jobId.isEmpty) {
      throw const GeminiFrontMaskException('GPT Image job id가 없습니다.');
    }

    for (var attempt = 0; attempt < maxPollAttempts; attempt++) {
      final status = _stringValue(job['status']);
      if (status == 'succeeded') return job;
      if (status == 'failed') {
        throw GeminiFrontMaskException(_jobErrorMessage(job));
      }
      if (status != 'queued' && status != 'running') {
        throw GeminiFrontMaskException('GPT Image job 상태가 올바르지 않습니다: $status');
      }

      onStatus?.call(
        'GPT Image job 확인 중 (${attempt + 1}/$maxPollAttempts, $status)',
      );
      if (pollInterval > Duration.zero) {
        await Future<void>.delayed(pollInterval);
      }
      final statusData = await _invokeGenerateFrontMask(
        body: <String, Object>{'action': 'status', 'job_id': jobId},
        onStatus: onStatus,
      );
      job = _asMap(statusData);
    }

    throw GeminiFrontMaskException(
      'GPT Image job이 제한 시간 안에 완료되지 않았습니다. 잠시 후 다시 확인해주세요.',
    );
  }

  Future<List<int>> _extractJobImageBytes(Map<Object?, Object?> job) async {
    if (_hasInlineImage(job)) return _extractImageBytes(job);

    final result = job['result'];
    if (result is Map) {
      if (_hasInlineImage(result)) return _extractImageBytes(result);
      final b64 =
          _stringValue(result['imageBase64']) ??
          _stringValue(result['image_base64']) ??
          _stringValue(result['b64_json']);
      if (b64 != null && b64.isNotEmpty) return base64Decode(b64);

      final storagePath =
          _stringValue(result['imageStoragePath']) ??
          _stringValue(result['image_storage_path']);
      if (storagePath != null && storagePath.isNotEmpty) {
        final bytes = await (_supabaseClient ?? Supabase.instance.client)
            .storage
            .from('mask-bundles')
            .download(storagePath);
        return bytes;
      }

      final imageUrl =
          _stringValue(result['imageUrl']) ?? _stringValue(result['image_url']);
      if (imageUrl != null && imageUrl.isNotEmpty) {
        return _downloadImageUrl(imageUrl);
      }
    }

    throw const GeminiFrontMaskException('GPT Image job 결과에 생성된 이미지가 없습니다.');
  }

  Future<List<int>> _downloadImageUrl(String imageUrl) async {
    final client = HttpClient();
    try {
      final request = await client.getUrl(Uri.parse(imageUrl));
      final response = await request.close();
      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw GeminiFrontMaskException(
          'GPT Image 결과 다운로드에 실패했습니다. HTTP ${response.statusCode}',
        );
      }
      final chunks = <int>[];
      await for (final chunk in response) {
        chunks.addAll(chunk);
      }
      return chunks;
    } finally {
      client.close(force: true);
    }
  }

  Map<Object?, Object?> _asMap(Object? raw) {
    if (raw is String) {
      try {
        return _asMap(jsonDecode(raw));
      } on FormatException {
        throw const GeminiFrontMaskException(
          'GPT Image job 응답이 JSON 형식이 아닙니다.',
        );
      }
    }
    if (raw is Map) return raw;
    throw const GeminiFrontMaskException('GPT Image job 응답 형식이 올바르지 않습니다.');
  }

  bool _hasInlineImage(Object? raw) {
    if (raw is! Map) return false;
    final data = raw['data'];
    if (data is List && data.isNotEmpty) return true;
    final candidates = raw['candidates'];
    return candidates is List && candidates.isNotEmpty;
  }

  String? _jobId(Map<Object?, Object?> job) =>
      _stringValue(job['jobId']) ?? _stringValue(job['job_id']);

  String? _clientRequestId(Map<Object?, Object?> job) =>
      _stringValue(job['clientRequestId']) ??
      _stringValue(job['client_request_id']);

  String _jobErrorMessage(Map<Object?, Object?> job) {
    final error = job['error'];
    if (error is Map) {
      final message = _stringValue(error['message']);
      if (message != null && message.isNotEmpty) return message;
    }
    return 'GPT Image job이 실패했습니다. 잠시 후 다시 시도해주세요.';
  }

  String? _stringValue(Object? value) {
    if (value is String && value.isNotEmpty) return value;
    return null;
  }

  List<int> _extractImageBytes(Object? raw) {
    if (raw is String) {
      try {
        return _extractImageBytes(jsonDecode(raw));
      } on FormatException {
        throw const GeminiFrontMaskException('GPT Image 응답이 JSON 형식이 아닙니다.');
      }
    }

    if (raw is! Map) {
      throw const GeminiFrontMaskException('GPT Image 응답 형식이 올바르지 않습니다.');
    }

    final data = raw['data'];
    if (data is List) {
      for (final image in data) {
        if (image is! Map) continue;
        final b64Json = image['b64_json'];
        if (b64Json is String && b64Json.isNotEmpty) {
          try {
            return base64Decode(b64Json);
          } on FormatException {
            throw const GeminiFrontMaskException(
              'GPT Image 이미지 데이터가 base64 형식이 아닙니다.',
            );
          }
        }
      }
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
                'GPT Image 이미지 데이터가 base64 형식이 아닙니다.',
              );
            }
          }
        }
      }
    }

    throw const GeminiFrontMaskException('GPT Image 응답에 생성된 이미지가 없습니다.');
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

  String _formatTimestamp(DateTime timestamp) {
    final local = timestamp.toLocal();
    String two(int value) => value.toString().padLeft(2, '0');
    String three(int value) => value.toString().padLeft(3, '0');
    return '${local.year}-${two(local.month)}-${two(local.day)} '
        '${two(local.hour)}:${two(local.minute)}:${two(local.second)}.'
        '${three(local.millisecond)}';
  }

  String _formatFunctionError(FunctionException error) {
    final status = error.status;
    final data = error.details;
    final detail = _extractErrorMessage(data);
    final detailSuffix = detail == null ? '' : ': $detail';
    const retryHint = 'Please try again shortly.';

    if (status == 401 || status == 403) {
      return 'Mask generation requires a valid Supabase session. $retryHint (HTTP $status$detailSuffix)';
    }

    if (status == 503) {
      return 'GPT Image service is overloaded. $retryHint (HTTP 503$detailSuffix)';
    }
    return 'GPT Image request failed. $retryHint (HTTP $status$detailSuffix)';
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
