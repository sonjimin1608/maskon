import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';

import 'channels.dart';

class MaskTryOnPreviewController {
  MethodChannel? _channel;

  bool get isAttached => _channel != null;

  Future<String?> setMask(String maskId) {
    final channel = _channel;
    if (channel == null) return Future<String?>.value();
    return channel.invokeMethod<String>('setMask', <String, Object>{
      'maskId': maskId,
    });
  }

  Future<String?> setLocalMaskBundle({
    required String maskId,
    required String bundleDir,
  }) {
    final channel = _channel;
    if (channel == null) return Future<String?>.value();
    return channel.invokeMethod<String>('setLocalMaskBundle', <String, Object>{
      'maskId': maskId,
      'bundleDir': bundleDir,
    });
  }

  Future<String?> switchCamera() {
    final channel = _channel;
    if (channel == null) return Future<String?>.value();
    return channel.invokeMethod<String>('switchCamera');
  }

  Future<String?> getCurrentFacing() {
    final channel = _channel;
    if (channel == null) return Future<String?>.value();
    return channel.invokeMethod<String>('getCurrentFacing');
  }

  Future<String?> getCurrentMask() {
    final channel = _channel;
    if (channel == null) return Future<String?>.value();
    return channel.invokeMethod<String>('getCurrentMask');
  }

  Future<String?> capturePhoto() {
    final channel = _channel;
    if (channel == null) return Future<String?>.value();
    return channel.invokeMethod<String>('capturePhoto');
  }

  Future<bool> startRecording() async {
    final channel = _channel;
    if (channel == null) return false;
    return await channel.invokeMethod<bool>('startRecording') ?? false;
  }

  Future<String?> stopRecording() {
    final channel = _channel;
    if (channel == null) return Future<String?>.value();
    return channel.invokeMethod<String>('stopRecording');
  }

  void dispose() {
    _channel?.setMethodCallHandler(null);
    _channel = null;
  }

  void _attach(int viewId) {
    _channel = MethodChannel('${MaskonChannels.maskTryOnChannelBase}/$viewId');
  }
}

class MaskTryOnPreview extends StatelessWidget {
  const MaskTryOnPreview({
    required this.controller,
    required this.cameraFacing,
    required this.maskId,
    required this.localBundleDir,
    this.enableRecording = false,
    super.key,
  });

  final MaskTryOnPreviewController controller;
  final String cameraFacing;
  final String maskId;
  final String localBundleDir;
  final bool enableRecording;

  @override
  Widget build(BuildContext context) {
    return AndroidView(
      viewType: MaskonChannels.maskTryOnViewType,
      layoutDirection: TextDirection.ltr,
      creationParams: <String, Object?>{
        'cameraFacing': cameraFacing,
        'maskId': maskId,
        'enableFaceAnalysis': true,
        'enableRecording': enableRecording,
        'localBundleDir': localBundleDir,
      },
      creationParamsCodec: const StandardMessageCodec(),
      onPlatformViewCreated: (viewId) {
        controller._attach(viewId);
        controller.setLocalMaskBundle(
          maskId: maskId,
          bundleDir: localBundleDir,
        );
      },
    );
  }
}
