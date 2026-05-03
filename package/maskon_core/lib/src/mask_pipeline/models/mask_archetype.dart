import 'package:meta/meta.dart';

enum ArchetypeFamily {
  humanoid,
  anthroAnimal,
  // Phase 1+ 확장 예정 — robot, alien, abstract
}

@immutable
class MaskArchetype {
  const MaskArchetype({
    required this.id,
    required this.family,
    required this.displayName,
    required this.basePromptTemplate,
    required this.chiralitySafe,
  });

  final String id;
  final ArchetypeFamily family;
  final String displayName;
  final String basePromptTemplate;
  final bool chiralitySafe;
}

class ArchetypeLibrary {
  const ArchetypeLibrary._(this.entries);

  final List<MaskArchetype> entries;

  static const ArchetypeLibrary phase0 = ArchetypeLibrary._(<MaskArchetype>[]);

  MaskArchetype? byId(String id) {
    for (final entry in entries) {
      if (entry.id == id) return entry;
    }
    return null;
  }

  Iterable<MaskArchetype> byFamily(ArchetypeFamily family) =>
      entries.where((e) => e.family == family);
}
