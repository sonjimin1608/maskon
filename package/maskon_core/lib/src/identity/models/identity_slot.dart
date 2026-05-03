import 'package:meta/meta.dart';

import '../../shared/constants.dart';
import 'identity_role.dart';

@immutable
class IdentitySlot {
  const IdentitySlot({
    required this.index,
    required this.role,
    this.maskIdentityId,
  });

  final int index;
  final IdentityRole role;
  final String? maskIdentityId;

  bool get isOccupied => maskIdentityId != null;

  static List<IdentitySlot> emptyLayout() {
    return <IdentitySlot>[
      const IdentitySlot(index: 0, role: IdentityRole.primary),
      for (var i = 1; i < MaskonConstants.maxIdentitySlotCount; i++)
        IdentitySlot(index: i, role: IdentityRole.secondary),
    ];
  }
}
