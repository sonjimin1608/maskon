import 'package:flutter/services.dart';

import 'channels.dart';
import 'models/render_command.dart';

abstract class FilamentBridge {
  Future<void> loadMaskFromGlb(String glbAssetPath);
  Future<void> dispatch(RenderCommand command);
  Future<void> reset();
}

class MethodChannelFilamentBridge implements FilamentBridge {
  MethodChannelFilamentBridge({MethodChannel? channel})
      : _channel = channel ?? const MethodChannel(MaskonChannels.filamentMethod);

  final MethodChannel _channel;

  @override
  Future<void> loadMaskFromGlb(String glbAssetPath) {
    return _channel.invokeMethod<void>('loadMaskFromGlb', <String, Object>{
      'glbAssetPath': glbAssetPath,
    });
  }

  @override
  Future<void> dispatch(RenderCommand command) {
    return _channel.invokeMethod<void>(
      'dispatch',
      command.toMethodArguments(),
    );
  }

  @override
  Future<void> reset() => _channel.invokeMethod<void>('reset');
}
