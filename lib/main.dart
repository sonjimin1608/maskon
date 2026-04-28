import 'dart:async';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:permission_handler/permission_handler.dart';
import 'mask_debug_overlay.dart';
import 'mask_camera_preview.dart';
import 'native_face_mesh.dart';

enum CameraRatio { ratio1_1, ratio3_4, ratio9_16, full }

enum MaskDebugViewMode { fitted, canonical, raw }

enum MaskPresetView {
  positiveZ,
  negativeZ,
  positiveX,
  negativeX,
  positiveY,
  negativeY,
}

extension CameraRatioExt on CameraRatio {
  String get label {
    switch (this) {
      case CameraRatio.ratio1_1:
        return "1:1";
      case CameraRatio.ratio3_4:
        return "3:4";
      case CameraRatio.ratio9_16:
        return "9:16";
      case CameraRatio.full:
        return "Full";
    }
  }

  double? get value {
    switch (this) {
      case CameraRatio.ratio1_1:
        return 1.0;
      case CameraRatio.ratio3_4:
        return 3.0 / 4.0;
      case CameraRatio.ratio9_16:
        return 9.0 / 16.0;
      case CameraRatio.full:
        return null;
    }
  }

  CameraRatio get next {
    switch (this) {
      case CameraRatio.ratio1_1:
        return CameraRatio.ratio3_4;
      case CameraRatio.ratio3_4:
        return CameraRatio.ratio9_16;
      case CameraRatio.ratio9_16:
        return CameraRatio.full;
      case CameraRatio.full:
        return CameraRatio.ratio1_1;
    }
  }
}

extension MaskDebugViewModeExt on MaskDebugViewMode {
  String get label {
    switch (this) {
      case MaskDebugViewMode.fitted:
        return 'Fitted';
      case MaskDebugViewMode.canonical:
        return 'Canonical';
      case MaskDebugViewMode.raw:
        return 'Raw';
    }
  }

  String get wireName {
    switch (this) {
      case MaskDebugViewMode.fitted:
        return 'fitted';
      case MaskDebugViewMode.canonical:
        return 'canonical';
      case MaskDebugViewMode.raw:
        return 'raw';
    }
  }
}

extension MaskPresetViewExt on MaskPresetView {
  String get label {
    switch (this) {
      case MaskPresetView.positiveZ:
        return '+Z';
      case MaskPresetView.negativeZ:
        return '-Z';
      case MaskPresetView.positiveX:
        return '+X';
      case MaskPresetView.negativeX:
        return '-X';
      case MaskPresetView.positiveY:
        return '+Y';
      case MaskPresetView.negativeY:
        return '-Y';
    }
  }

  String get wireName {
    switch (this) {
      case MaskPresetView.positiveZ:
        return 'positiveZ';
      case MaskPresetView.negativeZ:
        return 'negativeZ';
      case MaskPresetView.positiveX:
        return 'positiveX';
      case MaskPresetView.negativeX:
        return 'negativeX';
      case MaskPresetView.positiveY:
        return 'positiveY';
      case MaskPresetView.negativeY:
        return 'negativeY';
    }
  }
}

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const MaskOnApp());
}

class MaskOnApp extends StatelessWidget {
  const MaskOnApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      debugShowCheckedModeBanner: false,
      title: 'MaskOn Core',
      theme: ThemeData.dark(),
      home: const CameraScreen(),
    );
  }
}

class CameraScreen extends StatefulWidget {
  const CameraScreen({super.key});

  @override
  State<CameraScreen> createState() => _CameraScreenState();
}

class _CameraScreenState extends State<CameraScreen>
    with WidgetsBindingObserver {
  static const MethodChannel _cameraChannel = MethodChannel('maskon/camera');
  static const EventChannel _meshChannel = EventChannel('maskon/faceMesh');
  static const EventChannel _maskDebugChannel = EventChannel(
    'maskon/maskDebug',
  );
  static const bool _inspectorEnabled = kDebugMode;

  int? _textureId;
  bool _isInit = false;
  bool _isFrontCamera = true;
  bool _isRecording = false;
  bool _skinMappingActive = false;
  bool _showDebugMesh = false;
  bool _showDebugPanel = false;
  bool _showAxes = false;
  bool _showAnchors = false;
  bool _backfaceCulling = true;
  MaskDebugViewMode _maskDebugViewMode = MaskDebugViewMode.fitted;
  MaskPresetView _maskPresetView = MaskPresetView.positiveZ;
  List<bool> _primitiveVisibility = const [true, true];

  final ValueNotifier<List<NativeFaceMesh>> _facesNotifier = ValueNotifier([]);
  final ValueNotifier<MaskDebugSnapshot?> _maskDebugNotifier = ValueNotifier(
    null,
  );
  Size? _absoluteImageSize;
  Size? _previewTextureSize;
  StreamSubscription? _meshSubscription;
  StreamSubscription? _maskDebugSubscription;

  CameraRatio _currentRatioMode = CameraRatio.ratio9_16;

  double get _targetAspectRatio =>
      _currentRatioMode.value ?? MediaQuery.of(context).size.aspectRatio;

  double get _previewAspectRatio {
    final previewSize = _previewTextureSize;
    if (previewSize != null && previewSize.height != 0) {
      return previewSize.aspectRatio;
    }

    final imageSize = _absoluteImageSize;
    if (imageSize != null && imageSize.height != 0) {
      return imageSize.aspectRatio;
    }
    return CameraRatio.ratio9_16.value!;
  }

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _initializeCameraSetup();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _meshSubscription?.cancel();
    _maskDebugSubscription?.cancel();
    _cameraChannel.invokeMethod('disposeCamera');
    _facesNotifier.dispose();
    _maskDebugNotifier.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.inactive ||
        state == AppLifecycleState.paused) {
      if (_isInit) {
        if (_isRecording) {
          _abortRecordingAndDestroy();
        } else {
          _cameraChannel.invokeMethod('disposeCamera');
          if (mounted) setState(() => _isInit = false);
        }
      }
    } else if (state == AppLifecycleState.resumed) {
      if (!_isInit) {
        _initCamera();
      }
    }
  }

  Future<void> _abortRecordingAndDestroy() async {
    try {
      await _cameraChannel.invokeMethod('stopVideoRecording');
      if (mounted) setState(() => _isRecording = false);
    } catch (e) {
      debugPrint('Lifecycle abort error: $e');
    } finally {
      _cameraChannel.invokeMethod('disposeCamera');
      if (mounted) setState(() => _isInit = false);
    }
  }

  Future<void> _initializeCameraSetup() async {
    final Map<Permission, PermissionStatus> statuses = await [
      Permission.camera,
      Permission.microphone,
    ].request();

    if (statuses[Permission.camera] == PermissionStatus.granted &&
        statuses[Permission.microphone] == PermissionStatus.granted) {
      await _initCamera();
    } else {
      debugPrint('Required permissions not granted.');
    }
  }

  Future<void> _initCamera() async {
    try {
      final dynamic response = await _cameraChannel.invokeMethod('initCamera', {
        'isFront': _isFrontCamera,
      });

      int? textureId;

      if (response is int) {
        textureId = response;
      } else if (response is Map) {
        textureId = response['cameraTextureId'] as int?;
      }

      if (textureId == null) {
        throw StateError('Native camera init did not return a texture ID.');
      }

      _meshSubscription?.cancel();
      _meshSubscription = _meshChannel.receiveBroadcastStream().listen(
        _onMeshReceived,
      );
      if (_inspectorEnabled) {
        _maskDebugSubscription?.cancel();
        _maskDebugSubscription = _maskDebugChannel
            .receiveBroadcastStream()
            .listen(_onMaskDebugReceived);
      }
      await _syncDebugState();
      try {
        await _syncSkinMappingState();
      } catch (e) {
        debugPrint('Skin mapping sync failed during init: $e');
      }

      if (mounted) {
        setState(() {
          _textureId = textureId;
          _isInit = true;
        });
      }
    } catch (e) {
      debugPrint("Camera init failed: $e");
    }
  }

  Future<void> _syncDebugState() async {
    await _cameraChannel.invokeMethod('setDebugMeshEnabled', {
      'enabled': _showDebugMesh,
    });
    if (!_inspectorEnabled) return;

    await _cameraChannel.invokeMethod('setMaskDebugOptions', {
      'viewMode': _maskDebugViewMode.wireName,
      'presetView': _maskPresetView.wireName,
      'showAxes': _showAxes,
      'showAnchors': _showAnchors,
      'backfaceCulling': _backfaceCulling,
      'primitiveVisibility': _primitiveVisibility,
    });
  }

  Future<void> _syncSkinMappingState() async {
    if (_skinMappingActive) {
      await _cameraChannel.invokeMethod('enableSkinMapping');
      return;
    }

    await _cameraChannel.invokeMethod('disableSkinMapping');
  }

  Future<void> _toggleSkinMapping() async {
    final bool nextState = !_skinMappingActive;
    setState(() => _skinMappingActive = nextState);
    try {
      await _syncSkinMappingState();
    } catch (e) {
      if (mounted) {
        setState(() => _skinMappingActive = !nextState);
      }
      debugPrint('Skin mapping toggle failed: $e');
    }
  }

  void _onMeshReceived(dynamic event) {
    if (event == null) {
      _facesNotifier.value = [];
      return;
    }

    try {
      final Map<dynamic, dynamic> map = event;
      final Float32List pointsArray = map['points'] as Float32List;
      final Int32List triArray = map['triangles'] as Int32List;
      final int imgW = map['imageWidth'];
      final int imgH = map['imageHeight'];
      final int rotation = map['rotation'];
      final int previewW = map['previewWidth'] ?? 0;
      final int previewH = map['previewHeight'] ?? 0;
      final int displayW = map['displayWidth'] ?? 0;
      final int displayH = map['displayHeight'] ?? 0;

      bool isPortrait = rotation == 90 || rotation == 270;
      double uprightWidth = isPortrait
          ? (imgW < imgH ? imgW.toDouble() : imgH.toDouble())
          : (imgW > imgH ? imgW.toDouble() : imgH.toDouble());
      double uprightHeight = isPortrait
          ? (imgW > imgH ? imgW.toDouble() : imgH.toDouble())
          : (imgW < imgH ? imgW.toDouble() : imgH.toDouble());

      if (_absoluteImageSize == null ||
          _absoluteImageSize!.width != uprightWidth ||
          _absoluteImageSize!.height != uprightHeight) {
        _absoluteImageSize = Size(uprightWidth, uprightHeight);
      }

      final double uprightPreviewWidth = isPortrait
          ? (previewW < previewH ? previewW.toDouble() : previewH.toDouble())
          : (previewW > previewH ? previewW.toDouble() : previewH.toDouble());
      final double uprightPreviewHeight = isPortrait
          ? (previewW > previewH ? previewW.toDouble() : previewH.toDouble())
          : (previewW < previewH ? previewW.toDouble() : previewH.toDouble());

      if (previewW > 0 &&
          previewH > 0 &&
          displayW <= 0 &&
          displayH <= 0 &&
          (_previewTextureSize == null ||
              _previewTextureSize!.width != uprightPreviewWidth ||
              _previewTextureSize!.height != uprightPreviewHeight)) {
        _previewTextureSize = Size(
          uprightPreviewWidth,
          uprightPreviewHeight,
        );
      }

      if (displayW > 0 &&
          displayH > 0 &&
          (_previewTextureSize == null ||
              _previewTextureSize!.width != displayW.toDouble() ||
              _previewTextureSize!.height != displayH.toDouble())) {
        _previewTextureSize = Size(displayW.toDouble(), displayH.toDouble());
      }

      final List<NativeFacePoint> pts = [];
      for (int i = 0; i < pointsArray.length; i += 3) {
        pts.add(
          NativeFacePoint(
            pointsArray[i],
            pointsArray[i + 1],
            pointsArray[i + 2],
          ),
        );
      }

      final List<NativeFaceTriangle> tris = [];
      for (int i = 0; i < triArray.length; i += 3) {
        int idx1 = triArray[i];
        int idx2 = triArray[i + 1];
        int idx3 = triArray[i + 2];
        if (idx1 < pts.length && idx2 < pts.length && idx3 < pts.length) {
          tris.add(NativeFaceTriangle(pts[idx1], pts[idx2], pts[idx3]));
        }
      }

      if (pts.isEmpty) {
        _facesNotifier.value = [];
        return;
      }

      final mesh = NativeFaceMesh(pts, tris);
      _facesNotifier.value = [mesh];
    } catch (e) {
      debugPrint("Mesh parse error: $e");
    }
  }

  void _onMaskDebugReceived(dynamic event) {
    if (event == null) {
      _maskDebugNotifier.value = null;
      return;
    }

    try {
      final snapshot = MaskDebugSnapshot.fromEvent(event);
      _maskDebugNotifier.value = snapshot;

      final visibility = snapshot.primitiveVisibility;
      if (!listEquals(visibility, _primitiveVisibility) && mounted) {
        setState(() {
          _primitiveVisibility = visibility;
          _backfaceCulling = snapshot.backfaceCulling;
        });
      }
    } catch (e) {
      debugPrint('Mask debug parse error: $e');
    }
  }

  void _switchCamera() async {
    _isFrontCamera = !_isFrontCamera;
    _meshSubscription?.cancel();
    await _cameraChannel.invokeMethod('disposeCamera');
    if (mounted) {
      setState(() {
        _isInit = false;
        _textureId = null;
      });
    }
    _maskDebugNotifier.value = null;
    await _initCamera();
  }

  Future<void> _takePicture() async {
    if (!_isInit || _isRecording) return;
    try {
      final String? path = await _cameraChannel.invokeMethod('takePicture', {
        'targetAspectRatio': _targetAspectRatio,
      });
      if (path != null && mounted) {
        debugPrint('[Security] Photo securely saved: $path');
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text('사진 저장됨:\n$path')));
      }
    } catch (e) {
      debugPrint('Error taking picture: $e');
    }
  }

  Future<void> _startRecording() async {
    if (!_isInit || _isRecording) return;
    try {
      setState(() => _isRecording = true);
      await _cameraChannel.invokeMethod('startVideoRecording', {
        'targetAspectRatio': _targetAspectRatio,
      });
      debugPrint('Video recording started natively');
    } catch (e) {
      if (mounted) setState(() => _isRecording = false);
      debugPrint('Error starting record: $e');
    }
  }

  Future<void> _stopRecording() async {
    if (!_isRecording) return;
    try {
      final String? path = await _cameraChannel.invokeMethod(
        'stopVideoRecording',
      );
      if (mounted) setState(() => _isRecording = false);
      if (path != null && mounted) {
        debugPrint('[Security] Video securely saved: $path');
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text('영상 저장됨:\n$path')));
      }
    } catch (e) {
      debugPrint('Error stopping record: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    if (!_isInit || _textureId == null) {
      return const Scaffold(
        backgroundColor: Colors.black,
        body: Center(child: CircularProgressIndicator(color: Colors.white)),
      );
    }

    final double targetRatio = _targetAspectRatio;
    final double cameraRatio = _previewAspectRatio;
    Widget previewArea = ValueListenableBuilder<MaskDebugSnapshot?>(
      valueListenable: _maskDebugNotifier,
      builder: (context, debugSnapshot, child) {
        return MaskCameraPreview(
          cameraTextureId: _textureId!,
          targetAspectRatio: targetRatio,
          cameraAspectRatio: cameraRatio,
          faces: _facesNotifier,
          analysisImageSize: _absoluteImageSize,
          isFrontCamera: _isFrontCamera,
          showDebugMesh: _showDebugMesh,
          maskDebugSnapshot: debugSnapshot,
        );
      },
    );

    return Scaffold(
      backgroundColor: Colors.black,
      body: Stack(
        fit: StackFit.expand,
        children: [
          previewArea,
          Positioned.fill(
            child: IgnorePointer(child: Container(color: Colors.transparent)),
          ),
          SafeArea(
            child: Column(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Padding(
                  padding: const EdgeInsets.all(16.0),
                  child: Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      GestureDetector(
                        onTap: () => setState(
                          () => _currentRatioMode = _currentRatioMode.next,
                        ),
                        child: Container(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 16,
                            vertical: 8,
                          ),
                          decoration: BoxDecoration(
                            color: Colors.black54,
                            borderRadius: BorderRadius.circular(20),
                          ),
                          child: Row(
                            children: [
                              const Icon(
                                Icons.aspect_ratio,
                                color: Colors.white,
                                size: 20,
                              ),
                              const SizedBox(width: 8),
                              Text(
                                _currentRatioMode.label,
                                style: const TextStyle(
                                  color: Colors.white,
                                  fontWeight: FontWeight.bold,
                                  fontSize: 16,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                      IconButton(
                        iconSize: 32,
                        icon: const Icon(
                          Icons.cameraswitch,
                          color: Colors.white,
                        ),
                        onPressed: _switchCamera,
                      ),
                      if (_inspectorEnabled)
                        IconButton(
                          iconSize: 28,
                          icon: Icon(
                            _showDebugPanel ? Icons.tune : Icons.tune_outlined,
                            color: Colors.white,
                          ),
                          onPressed: () {
                            setState(() => _showDebugPanel = !_showDebugPanel);
                          },
                        ),
                      IconButton(
                        iconSize: 28,
                        icon: Icon(
                          Icons.color_lens,
                          color: _skinMappingActive
                              ? Colors.greenAccent
                              : Colors.white,
                        ),
                        onPressed: () {
                          unawaited(_toggleSkinMapping());
                        },
                      ),
                    ],
                  ),
                ),
                if (_inspectorEnabled && _showDebugPanel)
                  Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 16.0),
                    child: ValueListenableBuilder<MaskDebugSnapshot?>(
                      valueListenable: _maskDebugNotifier,
                      builder: (context, debugSnapshot, child) {
                        return _buildDebugPanel(debugSnapshot);
                      },
                    ),
                  ),
                Padding(
                  padding: const EdgeInsets.only(bottom: 32.0),
                  child: Row(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      if (!_isRecording) ...[
                        GestureDetector(
                          onTap: _takePicture,
                          child: Container(
                            width: 75,
                            height: 75,
                            decoration: BoxDecoration(
                              shape: BoxShape.circle,
                              color: Colors.white,
                              border: Border.all(
                                color: Colors.white54,
                                width: 4,
                              ),
                            ),
                          ),
                        ),
                        const SizedBox(width: 40),
                      ],
                      GestureDetector(
                        onTap: () {
                          if (_isRecording) {
                            _stopRecording();
                          } else {
                            _startRecording();
                          }
                        },
                        child: AnimatedContainer(
                          duration: const Duration(milliseconds: 200),
                          width: 75,
                          height: 75,
                          decoration: BoxDecoration(
                            color: Colors.red,
                            borderRadius: BorderRadius.circular(
                              _isRecording ? 16 : 37.5,
                            ),
                            border: Border.all(
                              color: _isRecording
                                  ? Colors.transparent
                                  : Colors.white54,
                              width: 4,
                            ),
                          ),
                          child: _isRecording
                              ? const Icon(
                                  Icons.stop,
                                  color: Colors.white,
                                  size: 40,
                                )
                              : null,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildDebugPanel(MaskDebugSnapshot? debugSnapshot) {
    final scaleMetrics = debugSnapshot?.scaleMetrics;
    final edgeScales = scaleMetrics?.edgeScales;

    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: Colors.black87,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: Colors.white12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text(
            'Mask Inspector',
            style: TextStyle(fontWeight: FontWeight.w700, fontSize: 15),
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: MaskDebugViewMode.values.map((mode) {
              return ChoiceChip(
                label: Text(mode.label),
                selected: _maskDebugViewMode == mode,
                onSelected: (_) async {
                  setState(() => _maskDebugViewMode = mode);
                  await _syncDebugState();
                },
              );
            }).toList(),
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: MaskPresetView.values.map((preset) {
              return ChoiceChip(
                label: Text(preset.label),
                selected: _maskPresetView == preset,
                onSelected: (_) async {
                  setState(() => _maskPresetView = preset);
                  await _syncDebugState();
                },
              );
            }).toList(),
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              FilterChip(
                label: const Text('Axes'),
                selected: _showAxes,
                onSelected: (value) async {
                  setState(() => _showAxes = value);
                  await _syncDebugState();
                },
              ),
              FilterChip(
                label: const Text('Anchors'),
                selected: _showAnchors,
                onSelected: (value) async {
                  setState(() => _showAnchors = value);
                  await _syncDebugState();
                },
              ),
              FilterChip(
                label: const Text('Mesh'),
                selected: _showDebugMesh,
                onSelected: (value) async {
                  setState(() => _showDebugMesh = value);
                  await _syncDebugState();
                },
              ),
              FilterChip(
                label: const Text('Backface Cull'),
                selected: _backfaceCulling,
                onSelected: (value) async {
                  setState(() => _backfaceCulling = value);
                  await _syncDebugState();
                },
              ),
            ],
          ),
          if (_primitiveVisibility.isNotEmpty) ...[
            const SizedBox(height: 10),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: List.generate(_primitiveVisibility.length, (index) {
                return FilterChip(
                  label: Text('Primitive $index'),
                  selected: _primitiveVisibility[index],
                  onSelected: (value) async {
                    final nextVisibility = List<bool>.from(
                      _primitiveVisibility,
                    );
                    nextVisibility[index] = value;
                    setState(() => _primitiveVisibility = nextVisibility);
                    await _syncDebugState();
                  },
                );
              }),
            ),
          ],
          if (scaleMetrics != null) ...[
            const SizedBox(height: 10),
            Text(
              'Scale  anchor ${scaleMetrics.anchorScale.toStringAsFixed(3)}'
              '  outline ${scaleMetrics.outlineScale?.toStringAsFixed(3) ?? '--'}'
              '  uniform ${scaleMetrics.uniformScale.toStringAsFixed(3)}',
              style: const TextStyle(
                color: Colors.white70,
                fontSize: 12,
                fontFeatures: [FontFeature.tabularFigures()],
              ),
            ),
            Text(
              'Axis  X ${scaleMetrics.scaleX.toStringAsFixed(3)}'
              '  Y ${scaleMetrics.scaleY.toStringAsFixed(3)}'
              '  Z ${scaleMetrics.scaleZ.toStringAsFixed(3)}',
              style: const TextStyle(
                color: Colors.white70,
                fontSize: 12,
                fontFeatures: [FontFeature.tabularFigures()],
              ),
            ),
            Text(
              'Correction  W ${scaleMetrics.widthCorrectionRatio.toStringAsFixed(3)}'
              '  H ${scaleMetrics.heightCorrectionRatio.toStringAsFixed(3)}'
              '  final ${scaleMetrics.finalScale.toStringAsFixed(3)}',
              style: const TextStyle(
                color: Colors.white70,
                fontSize: 12,
                fontFeatures: [FontFeature.tabularFigures()],
              ),
            ),
            if (edgeScales != null)
              Text(
                'Edges  L ${edgeScales.left.toStringAsFixed(3)}'
                '  R ${edgeScales.right.toStringAsFixed(3)}'
                '  T ${edgeScales.top.toStringAsFixed(3)}'
                '  B ${edgeScales.bottom.toStringAsFixed(3)}',
                style: const TextStyle(
                  color: Colors.white60,
                  fontSize: 12,
                  fontFeatures: [FontFeature.tabularFigures()],
                ),
              ),
          ],
        ],
      ),
    );
  }
}
