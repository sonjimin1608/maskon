import 'dart:io';
import 'dart:async';
import 'dart:typed_data';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:permission_handler/permission_handler.dart';
import 'native_face_mesh.dart';
import 'face_mesh_painter.dart';

enum CameraRatio { ratio1_1, ratio3_4, ratio9_16, full }

extension CameraRatioExt on CameraRatio {
  String get label {
    switch (this) {
      case CameraRatio.ratio1_1: return "1:1";
      case CameraRatio.ratio3_4: return "3:4";
      case CameraRatio.ratio9_16: return "9:16";
      case CameraRatio.full: return "Full";
    }
  }

  double? get value {
    switch (this) {
      case CameraRatio.ratio1_1: return 1.0;
      case CameraRatio.ratio3_4: return 3.0 / 4.0;
      case CameraRatio.ratio9_16: return 9.0 / 16.0;
      case CameraRatio.full: return null;
    }
  }

  CameraRatio get next {
    switch (this) {
      case CameraRatio.ratio1_1: return CameraRatio.ratio3_4;
      case CameraRatio.ratio3_4: return CameraRatio.ratio9_16;
      case CameraRatio.ratio9_16: return CameraRatio.full;
      case CameraRatio.full: return CameraRatio.ratio1_1;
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

class _CameraScreenState extends State<CameraScreen> with WidgetsBindingObserver {
  static const MethodChannel _cameraChannel = MethodChannel('maskon/camera');
  static const EventChannel _meshChannel = EventChannel('maskon/faceMesh');

  int? _textureId;
  bool _isInit = false;
  bool _isFrontCamera = true;
  bool _isRecording = false;

  final ValueNotifier<List<NativeFaceMesh>> _facesNotifier = ValueNotifier([]);
  Size? _absoluteImageSize;
  StreamSubscription? _meshSubscription;

  CameraRatio _currentRatioMode = CameraRatio.ratio9_16;
  
  double get _currentAspectRatio => _currentRatioMode.value ?? MediaQuery.of(context).size.aspectRatio;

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
    _cameraChannel.invokeMethod('disposeCamera');
    _facesNotifier.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.inactive || state == AppLifecycleState.paused) {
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
      final int textureId = await _cameraChannel.invokeMethod('initCamera', {'isFront': _isFrontCamera});
      
      _meshSubscription?.cancel();
      _meshSubscription = _meshChannel.receiveBroadcastStream().listen(_onMeshReceived);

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
      
      bool isPortrait = rotation == 90 || rotation == 270;
      double uprightWidth = isPortrait ? (imgW < imgH ? imgW.toDouble() : imgH.toDouble()) : (imgW > imgH ? imgW.toDouble() : imgH.toDouble());
      double uprightHeight = isPortrait ? (imgW > imgH ? imgW.toDouble() : imgH.toDouble()) : (imgW < imgH ? imgW.toDouble() : imgH.toDouble());
      
      if (_absoluteImageSize == null || _absoluteImageSize!.width != uprightWidth) {
        _absoluteImageSize = Size(uprightWidth, uprightHeight);
      }

      final List<NativeFacePoint> pts = [];
      for (int i = 0; i < pointsArray.length; i += 3) {
        pts.add(NativeFacePoint(pointsArray[i], pointsArray[i + 1], pointsArray[i + 2]));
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

      final mesh = NativeFaceMesh(pts, tris);
      _facesNotifier.value = [mesh];
    } catch (e) {
       debugPrint("Mesh parse error: $e");
    }
  }

  void _switchCamera() async {
    _isFrontCamera = !_isFrontCamera;
    _meshSubscription?.cancel();
    await _cameraChannel.invokeMethod('disposeCamera');
    if (mounted) setState(() => _isInit = false);
    await _initCamera();
  }

  Future<void> _takePicture() async {
    if (!_isInit || _isRecording) return;
    try {
      final String? path = await _cameraChannel.invokeMethod('takePicture');
      if (path != null && mounted) {
        debugPrint('[Security] Photo securely saved: $path');
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('사진 저장됨:\n$path')),
        );
      }
    } catch (e) {
      debugPrint('Error taking picture: $e');
    }
  }

  Future<void> _startRecording() async {
    if (!_isInit || _isRecording) return;
    try {
      setState(() => _isRecording = true);
      await _cameraChannel.invokeMethod('startVideoRecording');
      debugPrint('Video recording started natively');
    } catch (e) {
      if (mounted) setState(() => _isRecording = false);
      debugPrint('Error starting record: $e');
    }
  }

  Future<void> _stopRecording() async {
    if (!_isRecording) return;
    try {
      final String? path = await _cameraChannel.invokeMethod('stopVideoRecording');
      if (mounted) setState(() => _isRecording = false);
      if (path != null && mounted) {
        debugPrint('[Security] Video securely saved: $path');
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('영상 저장됨:\n$path')),
        );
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

    final Size screenSize = MediaQuery.of(context).size;
    final double targetRatio = _currentRatioMode.value ?? screenSize.aspectRatio;

    // Native CameraX is bound to 16:9 natively via AspectRatio.RATIO_16_9
    double cameraRatio = 16 / 9;
    if (cameraRatio > 1) {
      cameraRatio = 1 / cameraRatio; // Portrait reverse
    }

    Widget previewArea = Container(
      color: Colors.black,
      alignment: Alignment.center,
      child: AspectRatio(
        aspectRatio: targetRatio,
        child: ClipRect(
          child: OverflowBox(
            alignment: Alignment.center,
            child: FittedBox(
              fit: BoxFit.cover,
              child: SizedBox(
                width: 100,
                height: 100 / cameraRatio,
                child: AspectRatio(
                  aspectRatio: cameraRatio,
                  child: Stack(
                    fit: StackFit.expand,
                    children: [
                      Texture(textureId: _textureId!),
                      if (_absoluteImageSize != null)
                        Positioned.fill(
                          child: ValueListenableBuilder<List<NativeFaceMesh>>(
                            valueListenable: _facesNotifier,
                            builder: (context, faces, child) {
                              return CustomPaint(
                                size: Size.infinite,
                                painter: FaceMeshPainter(
                                  faces: faces,
                                  absoluteImageSize: _absoluteImageSize!,
                                  isFrontCamera: _isFrontCamera,
                                ),
                              );
                            },
                          ),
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

    return Scaffold(
      backgroundColor: Colors.black,
      body: Stack(
        fit: StackFit.expand,
        children: [
          previewArea,
          Positioned.fill(
            child: IgnorePointer(
              child: Container(color: Colors.transparent),
            ),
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
                        onTap: () => setState(() => _currentRatioMode = _currentRatioMode.next),
                        child: Container(
                          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
                          decoration: BoxDecoration(
                            color: Colors.black54,
                            borderRadius: BorderRadius.circular(20),
                          ),
                          child: Row(
                            children: [
                              const Icon(Icons.aspect_ratio, color: Colors.white, size: 20),
                              const SizedBox(width: 8),
                              Text(
                                _currentRatioMode.label,
                                style: const TextStyle(color: Colors.white, fontWeight: FontWeight.bold, fontSize: 16),
                              ),
                            ],
                          ),
                        ),
                      ),
                      IconButton(
                        iconSize: 32,
                        icon: const Icon(Icons.cameraswitch, color: Colors.white),
                        onPressed: _switchCamera,
                      ),
                    ],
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
                              border: Border.all(color: Colors.white54, width: 4),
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
                            borderRadius: BorderRadius.circular(_isRecording ? 16 : 37.5),
                            border: Border.all(
                              color: _isRecording ? Colors.transparent : Colors.white54,
                              width: 4,
                            ),
                          ),
                          child: _isRecording
                              ? const Icon(Icons.stop, color: Colors.white, size: 40)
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
}
