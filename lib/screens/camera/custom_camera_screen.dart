import 'dart:async';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart' show PlatformException;
import 'package:maskon_core/maskon_core.dart';
import 'package:permission_handler/permission_handler.dart';

enum CustomCameraMediaType { image, video }

class CustomCameraResult {
  const CustomCameraResult({required this.file, required this.mediaType});

  final File file;
  final CustomCameraMediaType mediaType;

  factory CustomCameraResult.image(File file) =>
      CustomCameraResult(file: file, mediaType: CustomCameraMediaType.image);

  factory CustomCameraResult.video(File file) =>
      CustomCameraResult(file: file, mediaType: CustomCameraMediaType.video);
}

class CustomCameraScreen extends StatefulWidget {
  const CustomCameraScreen({
    required this.maskId,
    required this.localBundleDir,
    super.key,
    this.useFront = true,
  });

  final String maskId;
  final String localBundleDir;
  final bool useFront;

  @override
  State<CustomCameraScreen> createState() => _CustomCameraScreenState();
}

class _CustomCameraScreenState extends State<CustomCameraScreen> {
  final MaskTryOnPreviewController _previewController =
      MaskTryOnPreviewController();

  late String _currentFacing;
  bool _permissionChecked = false;
  bool _permissionGranted = false;
  bool _busy = false;
  bool _recording = false;
  String? _lastError;

  @override
  void initState() {
    super.initState();
    _currentFacing = widget.useFront ? 'front' : 'back';
    _requestPermission();
  }

  @override
  void dispose() {
    _previewController.dispose();
    super.dispose();
  }

  Future<void> _requestPermission() async {
    final statuses = await [Permission.camera, Permission.microphone].request();
    final cameraGranted = statuses[Permission.camera]?.isGranted ?? false;
    final micGranted = statuses[Permission.microphone]?.isGranted ?? false;
    if (!mounted) return;
    setState(() {
      _permissionChecked = true;
      _permissionGranted = cameraGranted && micGranted;
      _lastError = _permissionGranted
          ? null
          : 'Camera and microphone permissions are required.';
    });
  }

  Future<void> _takePicture() async {
    if (!_previewController.isAttached || _busy) return;
    setState(() {
      _busy = true;
      _lastError = null;
    });
    try {
      final path = await _previewController.capturePhoto();
      if (!mounted || path == null) return;
      Navigator.of(context).pop(CustomCameraResult.image(File(path)));
    } on PlatformException catch (e) {
      if (!mounted) return;
      setState(() => _lastError = e.message ?? e.code);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _switchCamera() async {
    if (!_previewController.isAttached || _busy || _recording) return;
    setState(() {
      _busy = true;
      _lastError = null;
    });
    try {
      final result = await _previewController.switchCamera();
      if (!mounted) return;
      setState(() => _currentFacing = result ?? _currentFacing);
    } on PlatformException catch (e) {
      if (!mounted) return;
      setState(() => _lastError = e.message ?? e.code);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _toggleRecording() async {
    if (!_previewController.isAttached || _busy) return;
    if (_recording) {
      await _stopRecording(returnResult: true);
    } else {
      await _startRecording();
    }
  }

  Future<void> _startRecording() async {
    setState(() {
      _busy = true;
      _lastError = null;
    });
    try {
      final started = await _previewController.startRecording();
      if (!mounted) return;
      setState(() {
        _recording = started;
        _lastError = started ? null : 'Recording could not start.';
      });
    } on PlatformException catch (e) {
      if (!mounted) return;
      setState(() => _lastError = e.message ?? e.code);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<bool> _stopRecording({required bool returnResult}) async {
    if (!_recording) return true;
    setState(() {
      _busy = true;
      _lastError = null;
    });
    try {
      final path = await _previewController.stopRecording();
      if (!mounted) return false;
      setState(() => _recording = false);
      if (path == null) {
        setState(() => _lastError = 'Recording could not be saved.');
        return false;
      }
      if (!returnResult) {
        await _deleteDiscardedRecording(File(path));
        if (mounted) Navigator.of(context).pop();
        return true;
      }
      Navigator.of(context).pop(CustomCameraResult.video(File(path)));
      return true;
    } on PlatformException catch (e) {
      if (!mounted) return false;
      setState(() => _lastError = e.message ?? e.code);
      return false;
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _close() async {
    if (_busy) return;
    if (_recording) {
      await _stopRecording(returnResult: false);
      return;
    }
    if (mounted) Navigator.of(context).pop();
  }

  Future<void> _deleteDiscardedRecording(File file) async {
    final name = file.path.split(Platform.pathSeparator).last;
    if (!name.startsWith('maskon_record_')) return;
    try {
      if (await file.exists()) {
        await file.delete();
      }
    } catch (e) {
      debugPrint('Unable to delete discarded recording: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    return PopScope<CustomCameraResult>(
      canPop: !_busy && !_recording,
      onPopInvokedWithResult: (didPop, result) {
        if (didPop) return;
        unawaited(_close());
      },
      child: Scaffold(
        backgroundColor: Colors.black,
        body: SizedBox.expand(child: _buildBody()),
      ),
    );
  }

  Widget _buildBody() {
    if (defaultTargetPlatform != TargetPlatform.android ||
        !Platform.isAndroid) {
      return const Center(
        child: Text(
          'Masked camera capture is Android-only.',
          style: TextStyle(color: Colors.white),
        ),
      );
    }

    if (!_permissionChecked) {
      return const Center(child: CircularProgressIndicator());
    }

    if (!_permissionGranted) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              const Icon(Icons.no_photography, color: Colors.white70, size: 64),
              const SizedBox(height: 16),
              Text(
                _lastError ?? 'Camera and microphone permissions are required.',
                textAlign: TextAlign.center,
                style: const TextStyle(color: Colors.white),
              ),
              const SizedBox(height: 16),
              FilledButton.icon(
                onPressed: _requestPermission,
                icon: const Icon(Icons.lock_open),
                label: const Text('Allow camera and mic'),
              ),
              const SizedBox(height: 8),
              OutlinedButton.icon(
                onPressed: openAppSettings,
                icon: const Icon(Icons.settings),
                label: const Text('Open settings'),
              ),
            ],
          ),
        ),
      );
    }

    return Stack(
      fit: StackFit.expand,
      children: <Widget>[
        Center(
          child: AspectRatio(
            aspectRatio: 4 / 5,
            child: MaskTryOnPreview(
              controller: _previewController,
              cameraFacing: _currentFacing,
              maskId: widget.maskId,
              localBundleDir: widget.localBundleDir,
              enableRecording: true,
            ),
          ),
        ),
        SafeArea(
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Row(
              children: <Widget>[
                IconButton.filledTonal(
                  onPressed: _busy ? null : _close,
                  icon: const Icon(Icons.close),
                  tooltip: 'Close',
                ),
                const Spacer(),
                IconButton.filledTonal(
                  onPressed: (_busy || _recording) ? null : _switchCamera,
                  icon: const Icon(Icons.cameraswitch),
                  tooltip: 'Switch camera',
                ),
              ],
            ),
          ),
        ),
        Positioned(
          left: 0,
          right: 0,
          bottom: 28,
          child: SafeArea(
            top: false,
            child: Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: <Widget>[
                FloatingActionButton(
                  heroTag: 'takePicture',
                  onPressed: (_busy || _recording) ? null : _takePicture,
                  backgroundColor: Colors.white,
                  child: _busy
                      ? const SizedBox(
                          width: 22,
                          height: 22,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.camera_alt, color: Colors.black),
                ),
                const SizedBox(width: 24),
                FloatingActionButton(
                  heroTag: 'toggleRecording',
                  onPressed: _busy ? null : _toggleRecording,
                  backgroundColor: _recording
                      ? Colors.redAccent
                      : Colors.white24,
                  child: _busy
                      ? const SizedBox(
                          width: 22,
                          height: 22,
                          child: CircularProgressIndicator(
                            strokeWidth: 2,
                            color: Colors.white,
                          ),
                        )
                      : Icon(
                          _recording ? Icons.stop : Icons.fiber_manual_record,
                          color: Colors.white,
                        ),
                ),
              ],
            ),
          ),
        ),
        if (_recording || _lastError != null)
          Positioned(
            left: 16,
            right: 16,
            bottom: 104,
            child: SafeArea(
              top: false,
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  if (_recording)
                    Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 8,
                      ),
                      decoration: BoxDecoration(
                        color: Colors.black.withValues(alpha: 0.72),
                        borderRadius: BorderRadius.circular(8),
                      ),
                      child: const Text(
                        'Recording...',
                        textAlign: TextAlign.center,
                        style: TextStyle(color: Colors.white),
                      ),
                    ),
                  if (_recording && _lastError != null)
                    const SizedBox(height: 8),
                  if (_lastError != null)
                    Container(
                      width: double.infinity,
                      padding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 10,
                      ),
                      decoration: BoxDecoration(
                        color: Colors.redAccent.withValues(alpha: 0.9),
                        borderRadius: BorderRadius.circular(8),
                      ),
                      child: Text(
                        _lastError!,
                        textAlign: TextAlign.center,
                        style: const TextStyle(color: Colors.white),
                      ),
                    ),
                ],
              ),
            ),
          ),
      ],
    );
  }
}
