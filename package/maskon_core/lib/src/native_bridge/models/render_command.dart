import 'package:meta/meta.dart';

enum RenderCommandKind {
  loadMask,
  unloadMask,
  applyHeadPose,
  applyBlendshapes,
  setLighting,
  flushFrame,
}

@immutable
class RenderCommand {
  const RenderCommand({
    required this.kind,
    required this.payload,
  });

  final RenderCommandKind kind;
  final Map<String, Object> payload;

  Map<String, Object> toMethodArguments() => <String, Object>{
        'kind': kind.name,
        'payload': payload,
      };
}
