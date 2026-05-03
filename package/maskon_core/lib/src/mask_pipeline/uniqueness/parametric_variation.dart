import 'package:meta/meta.dart';

import '../models/mask_archetype.dart';

@immutable
class ParametricDimension {
  const ParametricDimension({
    required this.key,
    required this.values,
  });

  final String key;
  final List<Object> values;
}

abstract class ParametricVariationStrategy {
  Map<String, Object> sample({
    required MaskArchetype archetype,
    required Map<String, Object> userOverrides,
    required String seed,
  });
}

class StubParametricVariationStrategy implements ParametricVariationStrategy {
  const StubParametricVariationStrategy();

  @override
  Map<String, Object> sample({
    required MaskArchetype archetype,
    required Map<String, Object> userOverrides,
    required String seed,
  }) {
    return <String, Object>{
      'archetypeId': archetype.id,
      'seed': seed,
      ...userOverrides,
    };
  }
}
