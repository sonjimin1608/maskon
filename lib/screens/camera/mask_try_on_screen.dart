import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart' show PlatformException;
import 'package:maskon_core/maskon_core.dart';
import 'package:permission_handler/permission_handler.dart';

class MaskTryOnScreen extends StatefulWidget {
  const MaskTryOnScreen({super.key});

  @override
  State<MaskTryOnScreen> createState() => _MaskTryOnScreenState();
}

class _MaskTryOnScreenState extends State<MaskTryOnScreen> {
  final MaskTryOnPreviewController _previewController =
      MaskTryOnPreviewController();
  bool _permissionChecked = false;
  bool _permissionGranted = false;
  bool _busy = false;
  String _currentFacing = 'front';
  String _selectedMask = 'red_hair_mv_debug';
  String? _lastError;

  @override
  void initState() {
    super.initState();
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

  Future<void> _setMask(String maskId) async {
    setState(() {
      _selectedMask = maskId;
      _busy = true;
      _lastError = null;
    });
    try {
      await _previewController.setMask(maskId);
    } on PlatformException catch (e) {
      if (!mounted) return;
      setState(() => _lastError = e.message ?? e.code);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _switchCamera() async {
    if (!_previewController.isAttached) return;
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

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: Colors.black,
      resizeToAvoidBottomInset: false,
      body: SizedBox.expand(child: _buildBody()),
    );
  }

  Widget _buildBody() {
    if (defaultTargetPlatform != TargetPlatform.android ||
        !Platform.isAndroid) {
      return const Center(
        child: Text(
          'AR mask preview is Android-only.',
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
        SizedBox.expand(
          child: ColoredBox(
            color: Colors.black,
            child: MaskTryOnPreview(
              controller: _previewController,
              cameraFacing: _currentFacing,
              maskId: _selectedMask,
            ),
          ),
        ),
        SafeArea(
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Row(
              children: <Widget>[
                IconButton.filledTonal(
                  onPressed: () => Navigator.of(context).pop(),
                  icon: const Icon(Icons.close),
                  tooltip: 'Close',
                ),
                const Spacer(),
                IconButton.filledTonal(
                  onPressed: _busy ? null : _switchCamera,
                  icon: const Icon(Icons.cameraswitch),
                  tooltip: 'Switch camera',
                ),
              ],
            ),
          ),
        ),
        Positioned(
          left: 16,
          right: 16,
          bottom: 28,
          child: SafeArea(
            top: false,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                if (_lastError != null) ...<Widget>[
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
                  const SizedBox(height: 10),
                ],
                SegmentedButton<String>(
                  segments: const <ButtonSegment<String>>[
                    ButtonSegment<String>(
                      value: 'pink_hair',
                      icon: Icon(Icons.face_retouching_natural),
                      label: Text('Pink'),
                    ),
                    ButtonSegment<String>(
                      value: 'red_hair',
                      icon: Icon(Icons.face),
                      label: Text('Red'),
                    ),
                    ButtonSegment<String>(
                      value: 'red_hair_mv_debug',
                      icon: Icon(Icons.view_in_ar),
                      label: Text('Debug'),
                    ),
                  ],
                  selected: <String>{_selectedMask},
                  onSelectionChanged: _busy
                      ? null
                      : (Set<String> selected) {
                          final next = selected.first;
                          if (next != _selectedMask) _setMask(next);
                        },
                ),
              ],
            ),
          ),
        ),
        if (_busy)
          const Positioned(
            left: 0,
            right: 0,
            top: 0,
            child: LinearProgressIndicator(minHeight: 2),
          ),
      ],
    );
  }
}
