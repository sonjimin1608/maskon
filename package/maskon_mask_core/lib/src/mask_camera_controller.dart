import 'dart:async';

import 'package:flutter/services.dart';

import 'mask_debug_snapshot.dart';
import 'native_face_mesh.dart';

class MaskCameraInitResult {
  const MaskCameraInitResult({required this.cameraTextureId});

  final int cameraTextureId;

  factory MaskCameraInitResult.fromNative(dynamic response) {
    if (response is int) {
      return MaskCameraInitResult(cameraTextureId: response);
    }
    if (response is Map) {
      final textureId = response['cameraTextureId'] as int?;
      if (textureId != null) {
        return MaskCameraInitResult(cameraTextureId: textureId);
      }
    }
    throw StateError('Native camera init did not return a texture ID.');
  }
}

class MaskCameraController {
  MaskCameraController({
    MethodChannel? cameraChannel,
    EventChannel? faceMeshChannel,
    EventChannel? maskDebugChannel,
  }) : _cameraChannel = cameraChannel ?? const MethodChannel('maskon/camera'),
       _faceMeshChannel =
           faceMeshChannel ?? const EventChannel('maskon/faceMesh'),
       _maskDebugChannel =
           maskDebugChannel ?? const EventChannel('maskon/maskDebug');

  final MethodChannel _cameraChannel;
  final EventChannel _faceMeshChannel;
  final EventChannel _maskDebugChannel;

  Stream<NativeFaceMeshEvent?> get faceMeshEvents {
    return _faceMeshChannel.receiveBroadcastStream().map((event) {
      if (event == null) return null;
      return NativeFaceMeshEvent.fromEvent(event);
    });
  }

  Stream<MaskDebugSnapshot?> get maskDebugEvents {
    return _maskDebugChannel.receiveBroadcastStream().map((event) {
      if (event == null) return null;
      return MaskDebugSnapshot.fromEvent(event);
    });
  }

  Future<MaskCameraInitResult> initCamera({required bool isFront}) async {
    final response = await _cameraChannel.invokeMethod<Object?>('initCamera', {
      'isFront': isFront,
    });
    return MaskCameraInitResult.fromNative(response);
  }

  Future<void> disposeCamera() {
    return _cameraChannel.invokeMethod<void>('disposeCamera');
  }

  Future<void> startVideoRecording({required double targetAspectRatio}) {
    return _cameraChannel.invokeMethod<void>('startVideoRecording', {
      'targetAspectRatio': targetAspectRatio,
    });
  }

  Future<String?> stopVideoRecording() {
    return _cameraChannel.invokeMethod<String>('stopVideoRecording');
  }

  Future<String?> takePicture({required double targetAspectRatio}) {
    return _cameraChannel.invokeMethod<String>('takePicture', {
      'targetAspectRatio': targetAspectRatio,
    });
  }

  Future<void> setDebugMeshEnabled(bool enabled) {
    return _cameraChannel.invokeMethod<void>('setDebugMeshEnabled', {
      'enabled': enabled,
    });
  }

  Future<void> setMaskDebugOptions(MaskDebugOptions options) {
    return _cameraChannel.invokeMethod<void>(
      'setMaskDebugOptions',
      options.toMap(),
    );
  }

  Future<void> enableSkinMapping() {
    return _cameraChannel.invokeMethod<void>('enableSkinMapping');
  }

  Future<void> disableSkinMapping() {
    return _cameraChannel.invokeMethod<void>('disableSkinMapping');
  }
}
