import 'dart:io';
import 'package:camera/camera.dart';
import 'package:flutter/material.dart';
import 'package:path_provider/path_provider.dart';

class CustomCameraScreen extends StatefulWidget {
  const CustomCameraScreen({super.key, this.useFront = true});

  final bool useFront;

  @override
  State<CustomCameraScreen> createState() => _CustomCameraScreenState();
}

class _CustomCameraScreenState extends State<CustomCameraScreen> {
  CameraController? _controller;
  List<CameraDescription>? _cameras;
  bool _initializing = true;

  @override
  void initState() {
    super.initState();
    _initCamera();
  }

  Future<void> _initCamera() async {
    try {
      _cameras = await availableCameras();
      final desired = widget.useFront ? CameraLensDirection.front : CameraLensDirection.back;
      CameraDescription camera = _cameras!.firstWhere((c) => c.lensDirection == desired, orElse: () => _cameras!.first);
      _controller = CameraController(camera, ResolutionPreset.high, enableAudio: false);
      await _controller!.initialize();
    } catch (e) {
      // ignore errors for now
    }
    if (mounted) setState(() => _initializing = false);
  }

  @override
  void dispose() {
    _controller?.dispose();
    super.dispose();
  }

  Future<void> _takePicture() async {
    if (_controller == null || !_controller!.value.isInitialized) return;
    try {
      final XFile raw = await _controller!.takePicture();
      final dir = await getTemporaryDirectory();
      final String filePath = '${dir.path}/${DateTime.now().millisecondsSinceEpoch}.jpg';
      final saved = await File(raw.path).copy(filePath);
      if (mounted) Navigator.of(context).pop(saved);
    } catch (e) {
      // ignore
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_initializing) return const Scaffold(body: Center(child: CircularProgressIndicator()));
    if (_controller == null || !_controller!.value.isInitialized) {
      return Scaffold(appBar: AppBar(title: const Text('카메라')), body: const Center(child: Text('카메라를 초기화할 수 없습니다.')));
    }

    return Scaffold(
      backgroundColor: Colors.black,
      body: SafeArea(
        child: Stack(children: [
          CameraPreview(_controller!),
          // Simple mask overlay placeholder - adjust as needed
          Center(child: IgnorePointer(
            child: Container(
              width: double.infinity,
              height: double.infinity,
              decoration: BoxDecoration(
                border: Border.all(color: Colors.transparent),
              ),
            ),
          )),
          // Capture button
          Positioned(bottom: 28, left: 0, right: 0, child: Row(mainAxisAlignment: MainAxisAlignment.center, children: [
            FloatingActionButton(
              onPressed: _takePicture,
              backgroundColor: Colors.white,
              child: const Icon(Icons.camera_alt, color: Colors.black),
            ),
          ])),
          Positioned(top: 12, left: 12, child: IconButton(icon: const Icon(Icons.close, color: Colors.white), onPressed: () => Navigator.of(context).pop())),
        ]),
      ),
    );
  }
}
