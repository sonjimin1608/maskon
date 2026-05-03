import 'package:flutter/services.dart';

import 'channels.dart';
import 'models/face_blendshape_frame.dart';
import 'models/head_pose_frame.dart';

abstract class MediapipeBridge {
  Future<void> startTracking();
  Future<void> stopTracking();
  Stream<FaceBlendshapeFrame> get blendshapeStream;
  Stream<HeadPoseFrame> get headPoseStream;
}

class MethodChannelMediapipeBridge implements MediapipeBridge {
  MethodChannelMediapipeBridge({
    MethodChannel? methodChannel,
    EventChannel? blendshapeChannel,
    EventChannel? headPoseChannel,
  })  : _method = methodChannel ??
            const MethodChannel(MaskonChannels.mediapipeMethod),
        _blendshape = blendshapeChannel ??
            const EventChannel(MaskonChannels.mediapipeBlendshapeEvent),
        _headPose = headPoseChannel ??
            const EventChannel(MaskonChannels.mediapipeHeadPoseEvent);

  final MethodChannel _method;
  final EventChannel _blendshape;
  final EventChannel _headPose;

  @override
  Future<void> startTracking() => _method.invokeMethod<void>('start');

  @override
  Future<void> stopTracking() => _method.invokeMethod<void>('stop');

  @override
  Stream<FaceBlendshapeFrame> get blendshapeStream =>
      _blendshape.receiveBroadcastStream().map((event) {
        return FaceBlendshapeFrame.fromMap(_asMap(event));
      });

  @override
  Stream<HeadPoseFrame> get headPoseStream =>
      _headPose.receiveBroadcastStream().map((event) {
        return HeadPoseFrame.fromMap(_asMap(event));
      });

  Map<Object?, Object?> _asMap(Object? event) {
    if (event is Map) return event.cast<Object?, Object?>();
    return const <Object?, Object?>{};
  }
}
