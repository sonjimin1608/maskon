import 'package:meta/meta.dart';

import 'identity_role.dart';

@immutable
class MaskIdentity {
  const MaskIdentity({
    required this.id,
    required this.ownerUserId,
    required this.role,
    required this.slotIndex,
    required this.maskAssetId,
    required this.handle,
    required this.createdAt,
  });

  final String id;
  final String ownerUserId;
  final IdentityRole role;
  final int slotIndex;
  final String maskAssetId;
  final String handle;
  final DateTime createdAt;
}
