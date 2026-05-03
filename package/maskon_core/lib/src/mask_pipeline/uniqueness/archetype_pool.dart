import '../models/mask_archetype.dart';

abstract class ArchetypePool {
  bool isAvailable(MaskArchetype archetype);
  double remainingCapacity(MaskArchetype archetype);
  Iterable<MaskArchetype> recommendVariants(MaskArchetype source);
}

class StubArchetypePool implements ArchetypePool {
  const StubArchetypePool();

  @override
  bool isAvailable(MaskArchetype archetype) => true;

  @override
  double remainingCapacity(MaskArchetype archetype) => 1;

  @override
  Iterable<MaskArchetype> recommendVariants(MaskArchetype source) =>
      const Iterable<MaskArchetype>.empty();
}
