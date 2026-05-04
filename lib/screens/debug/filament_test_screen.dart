import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:maskon_core/maskon_core.dart';

/// Phase 0 §2.2 Filament 모바일 렌더링 prototype 검증 화면.
///
/// - `AndroidView` 로 [FilamentRenderer.PLATFORM_VIEW_TYPE] 호스팅
/// - 두 샘플 GLB (`pink_hair`, `red_hair`) 로드 버튼
/// - 로드 메트릭 (file size, read/parse/resource ms, entity count, bounding radius) 표시
/// - 자동 회전 카메라는 native 측에서 동작
///
/// 비범위: blendshape / head pose / lighting → Build A·C 에서.
class FilamentTestScreen extends StatefulWidget {
  const FilamentTestScreen({super.key});

  static const String _platformViewType = 'maskon/filament/view';

  @override
  State<FilamentTestScreen> createState() => _FilamentTestScreenState();
}

class _FilamentTestScreenState extends State<FilamentTestScreen> {
  final FilamentBridge _bridge = MethodChannelFilamentBridge();
  Map<String, Object?>? _lastMetrics;
  String? _lastError;
  String? _loading;

  Future<void> _load(String name, String assetPath) async {
    setState(() {
      _loading = name;
      _lastError = null;
    });
    try {
      // FilamentBridge.loadMaskFromGlb 의 반환은 void (signature 상). 직접 채널을 한 번 더 호출해
      // metric map 을 받는다. 본 화면은 spike 검증용.
      const channel = MethodChannel('maskon/filament/method');
      final dynamic raw = await channel.invokeMethod<dynamic>(
        'loadMaskFromGlb',
        <String, Object>{'glbAssetPath': assetPath},
      );
      final Map<String, Object?>? metrics = raw is Map
          ? raw.map((k, v) => MapEntry(k.toString(), v as Object?))
          : null;
      setState(() {
        _lastMetrics = metrics;
        _loading = null;
      });
    } catch (e, st) {
      setState(() {
        _lastError = '$e\n$st';
        _lastMetrics = null;
        _loading = null;
      });
    }
  }

  Future<void> _reset() async {
    try {
      await _bridge.reset();
      setState(() {
        _lastMetrics = null;
        _lastError = null;
      });
    } catch (e) {
      setState(() => _lastError = '$e');
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Filament Spike §2.2')),
      body: Column(
        children: <Widget>[
          // ── PlatformView (Filament SurfaceView) ───────────────────────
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

          // ── 컨트롤 + 메트릭 ───────────────────────────────────────────
          Expanded(
            flex: 2,
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: <Widget>[
                  Row(
                    children: <Widget>[
                      Expanded(
                        child: ElevatedButton(
                          onPressed: _loading == null
                              ? () => _load('pink_hair', 'sample_masks/pink_hair.glb')
                              : null,
                          child: Text(_loading == 'pink_hair' ? '로딩 중…' : '핑크머리 로드'),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: ElevatedButton(
                          onPressed: _loading == null
                              ? () => _load('red_hair', 'sample_masks/red_hair.glb')
                              : null,
                          child: Text(_loading == 'red_hair' ? '로딩 중…' : '빨간머리 로드'),
                        ),
                      ),
                      const SizedBox(width: 8),
                      OutlinedButton(
                        onPressed: _loading == null ? _reset : null,
                        child: const Text('Reset'),
                      ),
                    ],
                  ),
                  const SizedBox(height: 12),
                  Expanded(child: _ResultPanel(metrics: _lastMetrics, error: _lastError)),
                ],
              ),
            ),
          ),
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
      return SingleChildScrollView(
        child: Text(
          'ERROR\n$error',
          style: const TextStyle(color: Colors.redAccent, fontFamily: 'monospace'),
        ),
      );
    }
    final m = metrics;
    if (m == null) {
      return const Center(
        child: Text(
          'GLB 로드 버튼을 눌러 prototype 검증을 시작하세요.',
          style: TextStyle(color: Colors.white70),
        ),
      );
    }
    final rows = <Widget>[
      _metric('파일 크기', _formatBytes(m['fileBytes'])),
      _metric('읽기 시간', _formatMs(m['readMillis'])),
      _metric('파싱 시간 (gltfio)', _formatMs(m['parseMillis'])),
      _metric('리소스 로딩 (텍스처)', _formatMs(m['resourceMillis'])),
      _metric('총 로딩 시간', _formatMs(m['totalMillis'])),
      _metric('Renderable Entity 수', '${m['renderableCount']}'),
      _metric('전체 Entity 수', '${m['entityCount']}'),
      _metric('Bounding Radius', '${m['boundingRadius']}'),
    ];
    return ListView(children: rows);
  }

  Widget _metric(String label, String value) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        children: <Widget>[
          SizedBox(
            width: 160,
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
