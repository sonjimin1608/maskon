import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:image_picker/image_picker.dart';
import 'package:maskon_core/maskon_core.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';
import 'package:provider/provider.dart';

import '../../services/gemini_image_sheet_client.dart';
import '../../services/image_sheet_splitter.dart';
import '../../services/tripo_client.dart';

typedef PromptOptionChanged =
    void Function(String categoryId, String? optionId);

/// Phase 0 §2.2 Filament 모바일 렌더링 prototype 검증 화면.
///
/// - `AndroidView` 로 [FilamentRenderer.PLATFORM_VIEW_TYPE] 호스팅
/// - 갤러리 이미지시트 1장을 2x2 quadrant 로 분할
/// - Tripo H3 multiview_to_model 로 GLB 생성 후 로컬 파일 로드
/// - 기존 샘플 GLB 로드 버튼은 회귀 확인용으로 유지
class FilamentTestScreen extends StatefulWidget {
  const FilamentTestScreen({super.key});

  static const String _platformViewType = 'maskon/filament/view';

  @override
  State<FilamentTestScreen> createState() => _FilamentTestScreenState();
}

class _FilamentTestScreenState extends State<FilamentTestScreen> {
  static const MethodChannel _channel = MethodChannel('maskon/filament/method');

  final FilamentBridge _bridge = MethodChannelFilamentBridge();
  final ImagePicker _picker = ImagePicker();
  final TextEditingController _extraRequestController = TextEditingController();
  final GeminiImageSheetClient _geminiClient = GeminiImageSheetClient();
  final ImageSheetSplitter _splitter = ImageSheetSplitter();
  final TripoClient _tripoClient = TripoClient();
  final Map<String, String?> _selectedPromptOptionIds = <String, String?>{};

  Map<String, Object?>? _lastMetrics;
  String? _lastError;
  String? _statusMessage;
  int? _progress;
  String? _loading;
  File? _selectedSheet;
  File? _generatedGlb;
  String? _lastTaskId;

  bool get _busy => _loading != null;
  bool get _blockingBusy => _loading == 'generation';

  @override
  void dispose() {
    _extraRequestController.dispose();
    super.dispose();
  }

  Future<void> _generateFromSelection() async {
    if (_busy) return;
    final selection = _buildPromptSelection();
    if (selection == null) {
      setState(() {
        _lastError =
            '선택하지 않은 카테고리: ${_missingPromptCategoryLabels().join(', ')}';
        _lastMetrics = null;
      });
      return;
    }

    final env = context.read<MaskonEnv>();
    setState(() {
      _loading = 'generation';
      _statusMessage = 'Gemini 이미지 생성 중';
      _progress = null;
      _lastError = null;
      _lastMetrics = null;
      _selectedSheet = null;
      _generatedGlb = null;
      _lastTaskId = null;
    });

    try {
      final tempRoot = await getTemporaryDirectory();
      final runDirectory = Directory(
        p.join(
          tempRoot.path,
          'maskon_gemini_tripo_${DateTime.now().millisecondsSinceEpoch}',
        ),
      );
      final generatedSheet = await _geminiClient.generateMaskSheet(
        apiKey: env.geminiApiKey,
        userPrompt: buildMaskCategoryPrompt(selection),
        outputDirectory: Directory(p.join(runDirectory.path, 'sheet')),
      );

      if (!mounted) return;
      setState(() {
        _selectedSheet = generatedSheet.imageSheetFile;
        _statusMessage = '이미지시트 저장';
      });

      await _generateTripoFromSheet(
        env: env,
        imageSheet: generatedSheet.imageSheetFile,
        runDirectory: runDirectory,
      );
    } catch (e, st) {
      if (!mounted) return;
      setState(() {
        _lastError = _errorDetails(e, st);
        _lastMetrics = null;
      });
    } finally {
      if (mounted) {
        setState(() => _loading = null);
      }
    }
  }

  MaskPromptSelection? _buildPromptSelection() {
    final gender = _selectedPromptOption('gender');
    final style = _selectedPromptOption('style');
    final mood = _selectedPromptOption('mood');
    final faceShape = _selectedPromptOption('faceShape');
    final eyes = _selectedPromptOption('eyes');
    final expression = _selectedPromptOption('expression');
    final outerSilhouette = _selectedPromptOption('outerSilhouette');
    final bangs = _selectedPromptOption('bangs');
    final colorTheme = _selectedPromptOption('colorTheme');

    if (gender == null ||
        style == null ||
        mood == null ||
        faceShape == null ||
        eyes == null ||
        expression == null ||
        outerSilhouette == null ||
        bangs == null ||
        colorTheme == null) {
      return null;
    }

    return MaskPromptSelection(
      gender: gender,
      style: style,
      mood: mood,
      faceShape: faceShape,
      eyes: eyes,
      expression: expression,
      outerSilhouette: outerSilhouette,
      bangs: bangs,
      colorTheme: colorTheme,
      extraRequest: _extraRequestController.text,
    );
  }

  MaskPromptOption? _selectedPromptOption(String categoryId) {
    for (final category in maskPromptCategories) {
      if (category.id == categoryId) {
        return category.optionById(_selectedPromptOptionIds[categoryId]);
      }
    }
    return null;
  }

  List<String> _missingPromptCategoryLabels() {
    return <String>[
      for (final category in maskPromptCategories)
        if (category.optionById(_selectedPromptOptionIds[category.id]) == null)
          category.labelKo,
    ];
  }

  Future<void> _generateFromGallery() async {
    if (_busy) return;
    final env = context.read<MaskonEnv>();

    setState(() {
      _loading = 'generation';
      _statusMessage = '이미지시트 선택 대기';
      _progress = null;
      _lastError = null;
      _lastMetrics = null;
      _generatedGlb = null;
      _lastTaskId = null;
    });

    try {
      final picked = await _picker.pickImage(
        source: ImageSource.gallery,
        imageQuality: 100,
      );
      if (picked == null) {
        if (mounted) {
          setState(() {
            _loading = null;
            _statusMessage = null;
          });
        }
        return;
      }

      final selectedSheet = File(picked.path);
      final tempRoot = await getTemporaryDirectory();
      final runDirectory = Directory(
        p.join(
          tempRoot.path,
          'maskon_tripo_${DateTime.now().millisecondsSinceEpoch}',
        ),
      );

      await _generateTripoFromSheet(
        env: env,
        imageSheet: selectedSheet,
        runDirectory: runDirectory,
      );
    } catch (e, st) {
      if (!mounted) return;
      setState(() {
        _lastError = _errorDetails(e, st);
        _lastMetrics = null;
      });
    } finally {
      if (mounted) {
        setState(() => _loading = null);
      }
    }
  }

  Future<void> _generateTripoFromSheet({
    required MaskonEnv env,
    required File imageSheet,
    required Directory runDirectory,
  }) async {
    setState(() {
      _selectedSheet = imageSheet;
      _statusMessage = '분할 중';
    });

    final parts = await _splitter.splitForTripoOrder(
      imageSheet: imageSheet,
      outputDirectory: Directory(p.join(runDirectory.path, 'views')),
    );
    await _validateTripoFileSizes(parts);

    final generated = await _tripoClient.generateMaskFromViews(
      apiKey: env.tripoApiKey,
      parts: parts,
      outputDirectory: Directory(p.join(runDirectory.path, 'models')),
      onProgress: (progress) {
        if (!mounted) return;
        setState(() {
          _statusMessage = progress.message;
          _progress = progress.percent;
        });
      },
    );

    if (!mounted) return;
    setState(() {
      _generatedGlb = generated.glbFile;
      _lastTaskId = generated.taskId;
      _statusMessage = '렌더링 준비';
      _progress = 100;
    });
    await _loadFile('generation', generated.glbFile.path);
  }

  Future<void> _validateTripoFileSizes(List<MaskSheetPart> parts) async {
    for (final part in parts) {
      final length = await part.file.length();
      if (length > ImageSheetSplitter.maxTripoUploadBytes) {
        throw TripoException(
          '${part.view.koreanLabel} 분할 이미지가 20MB를 넘습니다. 더 작은 이미지시트를 사용해주세요.',
        );
      }
    }
  }

  Future<void> _loadAsset(String name, String assetPath) async {
    await _load(
      loadingName: name,
      method: 'loadMaskFromGlb',
      args: <String, Object>{'glbAssetPath': assetPath},
      statusOnSuccess: '샘플 렌더링 완료',
    );
  }

  Future<void> _loadFile(String name, String glbFilePath) async {
    await _load(
      loadingName: name,
      method: 'loadMaskFromGlbFile',
      args: <String, Object>{'glbFilePath': glbFilePath},
      statusOnSuccess: '렌더링 완료',
    );
  }

  Future<void> _load({
    required String loadingName,
    required String method,
    required Map<String, Object> args,
    required String statusOnSuccess,
  }) async {
    setState(() {
      _loading = loadingName;
      _lastError = null;
    });
    try {
      final dynamic raw = await _channel.invokeMethod<dynamic>(method, args);
      final Map<String, Object?>? metrics = raw is Map
          ? raw.map((key, value) => MapEntry(key.toString(), value as Object?))
          : null;
      setState(() {
        _lastMetrics = metrics;
        _statusMessage = statusOnSuccess;
      });
    } catch (e, st) {
      setState(() {
        _lastError = _errorDetails(e, st);
        _lastMetrics = null;
      });
    } finally {
      if (mounted && _loading == loadingName) {
        setState(() => _loading = null);
      }
    }
  }

  Future<void> _reset() async {
    try {
      await _bridge.reset();
      setState(() {
        _lastMetrics = null;
        _lastError = null;
        _statusMessage = null;
        _progress = null;
      });
    } catch (e) {
      setState(() => _lastError = _friendlyError(e));
    }
  }

  String _friendlyError(Object error) {
    if (error is GeminiImageSheetException) return error.message;
    if (error is TripoException) return error.message;
    if (error is DioException) {
      final status = error.response?.statusCode;
      final data = error.response?.data;
      if (status != null) return 'Tripo HTTP 오류 $status: $data';
      return 'Tripo 네트워크 오류: ${error.message}';
    }
    if (error is PlatformException) return '${error.code}: ${error.message}';
    return '$error';
  }

  String _errorDetails(Object error, StackTrace stackTrace) {
    if (error is GeminiImageSheetException ||
        error is TripoException ||
        error is DioException ||
        error is PlatformException) {
      return _friendlyError(error);
    }
    return '${_friendlyError(error)}\n$stackTrace';
  }

  @override
  Widget build(BuildContext context) {
    return PopScope(
      canPop: !_blockingBusy,
      onPopInvokedWithResult: (didPop, result) {
        if (!didPop && _blockingBusy) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('3D 마스크 생성 중에는 화면을 나갈 수 없습니다.')),
          );
        }
      },
      child: Scaffold(
        appBar: AppBar(title: const Text('Tripo Mask Preview')),
        body: Stack(
          children: <Widget>[
            Column(
              children: <Widget>[
                Expanded(
                  flex: 3,
                  child: Container(
                    color: Colors.black,
                    child: const AndroidView(
                      viewType: FilamentTestScreen._platformViewType,
                      layoutDirection: TextDirection.ltr,
                    ),
                  ),
                ),
                Expanded(
                  flex: 2,
                  child: ListView(
                    padding: const EdgeInsets.all(12),
                    children: <Widget>[
                      _PrimaryControls(
                        busy: _busy,
                        loading: _loading,
                        selectedOptionIds: _selectedPromptOptionIds,
                        extraRequestController: _extraRequestController,
                        onOptionChanged: (categoryId, optionId) {
                          setState(() {
                            _selectedPromptOptionIds[categoryId] = optionId;
                          });
                        },
                        onGeneratePrompt: _generateFromSelection,
                        onGenerateGallery: _generateFromGallery,
                        onReset: _reset,
                      ),
                      const SizedBox(height: 10),
                      _StatusPanel(
                        statusMessage: _statusMessage,
                        progress: _progress,
                        selectedSheet: _selectedSheet,
                        generatedGlb: _generatedGlb,
                        taskId: _lastTaskId,
                      ),
                      const SizedBox(height: 10),
                      _SampleControls(
                        busy: _busy,
                        loading: _loading,
                        onLoadPink: () => _loadAsset(
                          'pink_hair',
                          'sample_masks/pink_hair.glb',
                        ),
                        onLoadRed: () =>
                            _loadAsset('red_hair', 'sample_masks/red_hair.glb'),
                      ),
                      const SizedBox(height: 10),
                      _ResultPanel(metrics: _lastMetrics, error: _lastError),
                    ],
                  ),
                ),
              ],
            ),
            if (_blockingBusy)
              _BlockingLoadingOverlay(
                statusMessage: _statusMessage ?? '3D 마스크 생성 중',
                progress: _progress,
              ),
          ],
        ),
      ),
    );
  }
}

class _BlockingLoadingOverlay extends StatelessWidget {
  const _BlockingLoadingOverlay({
    required this.statusMessage,
    required this.progress,
  });

  final String statusMessage;
  final int? progress;

  @override
  Widget build(BuildContext context) {
    final normalizedProgress = progress == null
        ? null
        : progress!.clamp(0, 100) / 100;
    return Positioned.fill(
      child: AbsorbPointer(
        child: ColoredBox(
          color: Colors.black.withValues(alpha: 0.78),
          child: SafeArea(
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 340),
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: <Widget>[
                      const SizedBox(
                        width: 44,
                        height: 44,
                        child: CircularProgressIndicator(strokeWidth: 3),
                      ),
                      const SizedBox(height: 24),
                      const Text(
                        '3D 마스크 생성 중',
                        style: TextStyle(
                          fontSize: 20,
                          fontWeight: FontWeight.w700,
                        ),
                        textAlign: TextAlign.center,
                      ),
                      const SizedBox(height: 10),
                      Text(
                        statusMessage,
                        style: const TextStyle(color: Colors.white70),
                        textAlign: TextAlign.center,
                      ),
                      const SizedBox(height: 18),
                      LinearProgressIndicator(value: normalizedProgress),
                      const SizedBox(height: 10),
                      Text(
                        progress == null ? '잠시만 기다려주세요.' : '$progress%',
                        style: const TextStyle(
                          color: Colors.white60,
                          fontFeatures: <FontFeature>[
                            FontFeature.tabularFigures(),
                          ],
                        ),
                      ),
                      const SizedBox(height: 18),
                      const Text(
                        '완료되면 자동으로 Filament 미리보기에 불러옵니다.',
                        style: TextStyle(color: Colors.white54, fontSize: 13),
                        textAlign: TextAlign.center,
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _PrimaryControls extends StatelessWidget {
  const _PrimaryControls({
    required this.busy,
    required this.loading,
    required this.selectedOptionIds,
    required this.extraRequestController,
    required this.onOptionChanged,
    required this.onGeneratePrompt,
    required this.onGenerateGallery,
    required this.onReset,
  });

  final bool busy;
  final String? loading;
  final Map<String, String?> selectedOptionIds;
  final TextEditingController extraRequestController;
  final PromptOptionChanged onOptionChanged;
  final VoidCallback onGeneratePrompt;
  final VoidCallback onGenerateGallery;
  final VoidCallback onReset;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        for (final category in maskPromptCategories) ...[
          _PromptCategoryDropdown(
            category: category,
            value: selectedOptionIds[category.id],
            enabled: !busy,
            onChanged: (optionId) => onOptionChanged(category.id, optionId),
          ),
          const SizedBox(height: 8),
        ],
        TextField(
          controller: extraRequestController,
          enabled: !busy,
          minLines: 1,
          maxLines: 2,
          decoration: const InputDecoration(
            labelText: '추가 요청 (선택)',
            border: OutlineInputBorder(),
          ),
        ),
        const SizedBox(height: 8),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: <Widget>[
            FilledButton.icon(
              onPressed: busy ? null : onGeneratePrompt,
              icon: loading == 'generation'
                  ? const SizedBox(
                      width: 18,
                      height: 18,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Icon(Icons.auto_awesome),
              label: Text(
                loading == 'generation' ? '생성 중' : 'Gemini로 3D 마스크 생성',
              ),
            ),
            OutlinedButton.icon(
              onPressed: busy ? null : onGenerateGallery,
              icon: const Icon(Icons.photo_library_outlined),
              label: const Text('이미지시트 선택'),
            ),
            OutlinedButton.icon(
              onPressed: busy ? null : onReset,
              icon: const Icon(Icons.refresh),
              label: const Text('Reset'),
            ),
          ],
        ),
      ],
    );
  }
}

class _PromptCategoryDropdown extends StatelessWidget {
  const _PromptCategoryDropdown({
    required this.category,
    required this.value,
    required this.enabled,
    required this.onChanged,
  });

  final MaskPromptCategory category;
  final String? value;
  final bool enabled;
  final ValueChanged<String?> onChanged;

  @override
  Widget build(BuildContext context) {
    return DropdownButtonFormField<String>(
      initialValue: value,
      isExpanded: true,
      decoration: InputDecoration(
        labelText: category.labelKo,
        border: const OutlineInputBorder(),
        isDense: true,
      ),
      items: <DropdownMenuItem<String>>[
        for (final option in category.options)
          DropdownMenuItem<String>(
            value: option.id,
            child: Text(option.labelKo, overflow: TextOverflow.ellipsis),
          ),
      ],
      onChanged: enabled ? onChanged : null,
    );
  }
}

class _SampleControls extends StatelessWidget {
  const _SampleControls({
    required this.busy,
    required this.loading,
    required this.onLoadPink,
    required this.onLoadRed,
  });

  final bool busy;
  final String? loading;
  final VoidCallback onLoadPink;
  final VoidCallback onLoadRed;

  @override
  Widget build(BuildContext context) {
    return Wrap(
      spacing: 8,
      runSpacing: 8,
      children: <Widget>[
        OutlinedButton.icon(
          onPressed: busy ? null : onLoadPink,
          icon: const Icon(Icons.view_in_ar),
          label: Text(loading == 'pink_hair' ? '로딩 중' : '샘플 pink_hair'),
        ),
        OutlinedButton.icon(
          onPressed: busy ? null : onLoadRed,
          icon: const Icon(Icons.view_in_ar),
          label: Text(loading == 'red_hair' ? '로딩 중' : '샘플 red_hair'),
        ),
      ],
    );
  }
}

class _StatusPanel extends StatelessWidget {
  const _StatusPanel({
    required this.statusMessage,
    required this.progress,
    required this.selectedSheet,
    required this.generatedGlb,
    required this.taskId,
  });

  final String? statusMessage;
  final int? progress;
  final File? selectedSheet;
  final File? generatedGlb;
  final String? taskId;

  @override
  Widget build(BuildContext context) {
    final rows = <Widget>[
      if (statusMessage != null)
        Text(
          statusMessage!,
          style: const TextStyle(fontWeight: FontWeight.w600),
        ),
      if (progress != null) ...[
        const SizedBox(height: 6),
        LinearProgressIndicator(value: progress!.clamp(0, 100) / 100),
      ],
      if (selectedSheet != null) _pathRow('이미지시트', selectedSheet!.path),
      if (generatedGlb != null) _pathRow('GLB', generatedGlb!.path),
      if (taskId != null) _textRow('Task', taskId!),
    ];
    if (rows.isEmpty) {
      return const Text(
        '프롬프트를 입력하면 Gemini 이미지시트 생성, Tripo 3D 생성, Filament 렌더링까지 자동으로 이어집니다.',
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: rows,
    );
  }

  Widget _pathRow(String label, String path) =>
      _textRow(label, p.basename(path));

  Widget _textRow(String label, String value) {
    return Padding(
      padding: const EdgeInsets.only(top: 6),
      child: Row(
        children: <Widget>[
          SizedBox(
            width: 76,
            child: Text(label, style: const TextStyle(color: Colors.white60)),
          ),
          Expanded(child: Text(value, overflow: TextOverflow.ellipsis)),
        ],
      ),
    );
  }
}

class _ResultPanel extends StatelessWidget {
  const _ResultPanel({required this.metrics, required this.error});

  final Map<String, Object?>? metrics;
  final String? error;

  @override
  Widget build(BuildContext context) {
    if (error != null) {
      return Text(
        'ERROR\n$error',
        style: const TextStyle(
          color: Colors.redAccent,
          fontFamily: 'monospace',
        ),
      );
    }
    final m = metrics;
    if (m == null) {
      return const Text(
        'GLB가 로드되면 렌더링 metric이 표시됩니다.',
        style: TextStyle(color: Colors.white70),
      );
    }
    final rows = <Widget>[
      _metric('파일 크기', _formatBytes(m['fileBytes'])),
      _metric('읽기 시간', _formatMs(m['readMillis'])),
      _metric('파싱 시간', _formatMs(m['parseMillis'])),
      _metric('리소스 로딩', _formatMs(m['resourceMillis'])),
      _metric('총 로딩 시간', _formatMs(m['totalMillis'])),
      _metric('Renderable 수', '${m['renderableCount']}'),
      _metric('Entity 수', '${m['entityCount']}'),
      _metric('Bounding Radius', '${m['boundingRadius']}'),
    ];
    return Column(children: rows);
  }

  Widget _metric(String label, String value) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(
        children: <Widget>[
          SizedBox(
            width: 132,
            child: Text(label, style: const TextStyle(color: Colors.white60)),
          ),
          Expanded(
            child: Text(value, style: const TextStyle(fontFamily: 'monospace')),
          ),
        ],
      ),
    );
  }

  String _formatBytes(Object? raw) {
    final n = (raw as num?)?.toInt() ?? 0;
    if (n < 1024) return '$n B';
    if (n < 1024 * 1024) return '${(n / 1024).toStringAsFixed(1)} KB';
    return '${(n / 1024 / 1024).toStringAsFixed(2)} MB';
  }

  String _formatMs(Object? raw) {
    final v = (raw as num?)?.toDouble() ?? 0.0;
    return '${v.toStringAsFixed(1)} ms';
  }
}
