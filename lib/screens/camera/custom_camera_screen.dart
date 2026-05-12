import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart' show PlatformException;
import 'package:maskon_core/maskon_core.dart';
import 'package:permission_handler/permission_handler.dart';

class CustomCameraScreen extends StatefulWidget {
  const CustomCameraScreen({super.key, this.useFront = true});

  final bool useFront;

  @override
  State<CustomCameraScreen> createState() => _CustomCameraScreenState();
}

class _CustomCameraScreenState extends State<CustomCameraScreen> {
  static const String _maskId = 'red_hair_mv_debug';

  final MaskTryOnPreviewController _previewController =
      MaskTryOnPreviewController();

  late String _currentFacing;
  bool _permissionChecked = false;
  bool _permissionGranted = false;
  bool _busy = false;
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
    final status = await Permission.camera.request();
    if (!mounted) return;
    setState(() {
      _permissionChecked = true;
      _permissionGranted = status.isGranted;
      _lastError = status.isGranted ? null : 'Camera permission is required.';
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
      Navigator.of(context).pop(File(path));
    } on PlatformException catch (e) {
      if (!mounted) return;
      setState(() => _lastError = e.message ?? e.code);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: Colors.black,
      body: SizedBox.expand(child: _buildBody()),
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
                _lastError ?? 'Camera permission is required.',
                textAlign: TextAlign.center,
                style: const TextStyle(color: Colors.white),
              ),
              const SizedBox(height: 16),
              FilledButton.icon(
                onPressed: _requestPermission,
                icon: const Icon(Icons.lock_open),
                label: const Text('Allow camera'),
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
        MaskTryOnPreview(
          controller: _previewController,
          cameraFacing: _currentFacing,
          maskId: _maskId,
        ),
        SafeArea(
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Align(
              alignment: Alignment.topLeft,
              child: IconButton.filledTonal(
                onPressed: () => Navigator.of(context).pop(),
                icon: const Icon(Icons.close),
                tooltip: 'Close',
              ),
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
                  onPressed: _busy ? null : _takePicture,
                  backgroundColor: Colors.white,
                  child: _busy
                      ? const SizedBox(
                          width: 22,
                          height: 22,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.camera_alt, color: Colors.black),
                ),
              ],
            ),
          ),
        ),
        if (_lastError != null)
          Positioned(
            left: 16,
            right: 16,
            bottom: 104,
            child: SafeArea(
              top: false,
              child: Container(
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
            ),
          ),
      ],
    );
  }
}
