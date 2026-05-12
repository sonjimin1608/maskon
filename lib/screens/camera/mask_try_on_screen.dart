import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart' show PlatformException;
import 'package:maskon_core/maskon_core.dart';
import 'package:permission_handler/permission_handler.dart';

import '../../services/local_mask_library.dart';

class MaskTryOnScreen extends StatefulWidget {
  const MaskTryOnScreen({
    this.initialMaskId = _mvpMaskId,
    this.initialLocalBundleDir,
    super.key,
  });

  final String initialMaskId;
  final String? initialLocalBundleDir;

  @override
  State<MaskTryOnScreen> createState() => _MaskTryOnScreenState();

  static const String _mvpMaskId = 'red_hair_mv_debug';
}

class _MaskTryOnScreenState extends State<MaskTryOnScreen> {
  final MaskTryOnPreviewController _previewController =
      MaskTryOnPreviewController();
  final LocalMaskLibrary _localMaskLibrary = const LocalMaskLibrary();

  bool _permissionChecked = false;
  bool _permissionGranted = false;
  bool _busy = false;
  String _currentFacing = 'front';
  late String _currentMaskId;
  String? _currentLocalBundleDir;
  String? _lastError;
  List<LocalMaskEntry> _savedMasks = const <LocalMaskEntry>[];

  @override
  void initState() {
    super.initState();
    _currentMaskId = widget.initialMaskId;
    _currentLocalBundleDir = widget.initialLocalBundleDir;
    _requestPermission();
    _loadSavedMasks();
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

  Future<void> _loadSavedMasks() async {
    final masks = await _localMaskLibrary.listMasks();
    if (!mounted) return;
    setState(() => _savedMasks = masks);
  }

  Future<void> _selectPackagedMask() async {
    await _setMask(maskId: MaskTryOnScreen._mvpMaskId, bundleDir: null);
  }

  Future<void> _selectLocalMask(LocalMaskEntry entry) async {
    await _setMask(maskId: entry.maskId, bundleDir: entry.bundleDir);
  }

  Future<void> _setMask({
    required String maskId,
    required String? bundleDir,
  }) async {
    if (!_previewController.isAttached) {
      setState(() {
        _currentMaskId = maskId;
        _currentLocalBundleDir = bundleDir;
      });
      return;
    }
    setState(() {
      _busy = true;
      _lastError = null;
    });
    try {
      if (bundleDir == null) {
        await _previewController.setMask(maskId);
      } else {
        await _previewController.setLocalMaskBundle(
          maskId: maskId,
          bundleDir: bundleDir,
        );
      }
      if (!mounted) return;
      setState(() {
        _currentMaskId = maskId;
        _currentLocalBundleDir = bundleDir;
      });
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
              maskId: _currentMaskId,
              localBundleDir: _currentLocalBundleDir,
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
                PopupMenuButton<String>(
                  icon: const Icon(Icons.face_retouching_natural),
                  tooltip: 'Mask',
                  onSelected: (maskId) {
                    if (maskId == MaskTryOnScreen._mvpMaskId) {
                      _selectPackagedMask();
                      return;
                    }
                    final matches = _savedMasks.where(
                      (mask) => mask.maskId == maskId,
                    );
                    final entry = matches.isEmpty ? null : matches.first;
                    if (entry != null) _selectLocalMask(entry);
                  },
                  itemBuilder: (context) => <PopupMenuEntry<String>>[
                    const PopupMenuItem<String>(
                      value: MaskTryOnScreen._mvpMaskId,
                      child: Text('Default mask'),
                    ),
                    for (final mask in _savedMasks)
                      PopupMenuItem<String>(
                        value: mask.maskId,
                        child: Text(mask.name),
                      ),
                  ],
                ),
                const SizedBox(width: 8),
                IconButton.filledTonal(
                  onPressed: _busy ? null : _switchCamera,
                  icon: const Icon(Icons.cameraswitch),
                  tooltip: 'Switch camera',
                ),
              ],
            ),
          ),
        ),
        if (_lastError != null)
          Positioned(
            left: 16,
            right: 16,
            bottom: 28,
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
