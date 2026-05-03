import 'package:meta/meta.dart';

import 'mask_archetype.dart';

@immutable
class MaskGenerationRequest {
  const MaskGenerationRequest({
    required this.archetype,
    required this.userPrompt,
    required this.ownerUserId,
    required this.identitySlotIndex,
    this.parametricOverrides = const <String, Object>{},
  });

  final MaskArchetype archetype;
  final String userPrompt;
  final String ownerUserId;
  final int identitySlotIndex;
  final Map<String, Object> parametricOverrides;
}
