import 'package:flutter/services.dart';

import 'channels.dart';

class FacePatchBundleResult {
  const FacePatchBundleResult({
    required this.maskId,
    required this.bundleDir,
    required this.files,
  });

  final String maskId;
  final String bundleDir;
  final List<String> files;

  static FacePatchBundleResult fromMap(Map<Object?, Object?> map) {
    final rawFiles = map['files'];
    return FacePatchBundleResult(
      maskId: map['maskId'] as String,
      bundleDir: map['bundleDir'] as String,
      files: rawFiles is List
          ? rawFiles.map((value) => value.toString()).toList(growable: false)
          : const <String>[],
    );
  }
}

abstract class FacePatchBundleBridge {
  Future<FacePatchBundleResult> createFacePatchBundle({
    required String frontImagePath,
    required String outputDir,
    required String maskId,
  });
}

class MethodChannelFacePatchBundleBridge implements FacePatchBundleBridge {
  const MethodChannelFacePatchBundleBridge({MethodChannel? channel})
    : _channel =
          channel ?? const MethodChannel(MaskonChannels.facePatchBundleMethod);

  final MethodChannel _channel;

  @override
  Future<FacePatchBundleResult> createFacePatchBundle({
    required String frontImagePath,
    required String outputDir,
    required String maskId,
  }) async {
    final raw = await _channel.invokeMethod<Map<Object?, Object?>>(
      'createFacePatchBundle',
      <String, Object>{
        'frontImagePath': frontImagePath,
        'outputDir': outputDir,
        'maskId': maskId,
      },
    );
    if (raw == null) {
      throw StateError('Native face patch bundle result is null.');
    }
    return FacePatchBundleResult.fromMap(raw);
  }
}
