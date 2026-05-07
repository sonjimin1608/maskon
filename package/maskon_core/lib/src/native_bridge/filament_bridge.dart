import 'package:flutter/services.dart';

import 'channels.dart';
import 'models/render_command.dart';

typedef FilamentMetrics = Map<String, Object?>;

abstract class FilamentBridge {
  Future<FilamentMetrics?> loadMaskFromGlb(String glbAssetPath);
  Future<FilamentMetrics?> loadMaskFromGlbFile(String glbFilePath);
  Future<void> dispatch(RenderCommand command);
  Future<void> reset();
}

class MethodChannelFilamentBridge implements FilamentBridge {
  MethodChannelFilamentBridge({MethodChannel? channel})
    : _channel = channel ?? const MethodChannel(MaskonChannels.filamentMethod);

  final MethodChannel _channel;

  @override
  Future<FilamentMetrics?> loadMaskFromGlb(String glbAssetPath) {
    return _invokeMetrics('loadMaskFromGlb', <String, Object>{
      'glbAssetPath': glbAssetPath,
    });
  }

  @override
  Future<FilamentMetrics?> loadMaskFromGlbFile(String glbFilePath) {
    return _invokeMetrics('loadMaskFromGlbFile', <String, Object>{
      'glbFilePath': glbFilePath,
    });
  }

  @override
  Future<void> dispatch(RenderCommand command) {
    return _channel.invokeMethod<void>('dispatch', command.toMethodArguments());
  }

  @override
  Future<void> reset() => _channel.invokeMethod<void>('reset');

  Future<FilamentMetrics?> _invokeMetrics(
    String method,
    Map<String, Object> arguments,
  ) async {
    final raw = await _channel.invokeMethod<dynamic>(method, arguments);
    if (raw is! Map) return null;
    return raw.map((key, value) => MapEntry(key.toString(), value as Object?));
  }
}
