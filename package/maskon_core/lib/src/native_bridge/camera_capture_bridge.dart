import 'package:flutter/services.dart';
import 'package:meta/meta.dart';

import 'channels.dart';

@immutable
class CaptureSpec {
  const CaptureSpec({
    required this.maxDuration,
    required this.targetWidth,
    required this.targetHeight,
    required this.frameRate,
  });

  final Duration maxDuration;
  final int targetWidth;
  final int targetHeight;
  final int frameRate;

  Map<String, Object> toMap() => <String, Object>{
        'maxDurationMs': maxDuration.inMilliseconds,
        'targetWidth': targetWidth,
        'targetHeight': targetHeight,
        'frameRate': frameRate,
      };
}

@immutable
class CapturedClip {
  const CapturedClip({
    required this.localPath,
    required this.duration,
  });

  final String localPath;
  final Duration duration;

  factory CapturedClip.fromMap(Map<Object?, Object?> map) {
    return CapturedClip(
      localPath: (map['localPath'] as String?) ?? '',
      duration: Duration(
        milliseconds: (map['durationMs'] as num?)?.toInt() ?? 0,
      ),
    );
  }
}

abstract class CameraCaptureBridge {
  Future<void> prepare(CaptureSpec spec);
  Future<void> startCapture();
  Future<CapturedClip> stopCapture();
  Future<void> dispose();
}

class MethodChannelCameraCaptureBridge implements CameraCaptureBridge {
  MethodChannelCameraCaptureBridge({MethodChannel? channel})
      : _channel =
            channel ?? const MethodChannel(MaskonChannels.cameraCaptureMethod);

  final MethodChannel _channel;

  @override
  Future<void> prepare(CaptureSpec spec) =>
      _channel.invokeMethod<void>('prepare', spec.toMap());

  @override
  Future<void> startCapture() => _channel.invokeMethod<void>('start');

  @override
  Future<CapturedClip> stopCapture() async {
    final result = await _channel.invokeMethod<Map<Object?, Object?>>('stop');
    return CapturedClip.fromMap(result ?? const <Object?, Object?>{});
  }

  @override
  Future<void> dispose() => _channel.invokeMethod<void>('dispose');
}
