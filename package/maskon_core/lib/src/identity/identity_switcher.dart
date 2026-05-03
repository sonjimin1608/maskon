import '../shared/constants.dart';
import 'models/identity_slot.dart';
import 'models/mask_identity.dart';

class IdentityPolicyError implements Exception {
  IdentityPolicyError(this.message);
  final String message;
  @override
  String toString() => 'IdentityPolicyError: $message';
}

class IdentitySwitcher {
  const IdentitySwitcher();

  void assertCanAddIdentity({
    required List<MaskIdentity> existing,
  }) {
    if (existing.length >= MaskonConstants.maxIdentitySlotCount) {
      throw IdentityPolicyError(
        '정체성 슬롯 한도(${MaskonConstants.maxIdentitySlotCount})를 초과했습니다.',
      );
    }
  }

  void assertImmutability({
    required MaskIdentity existing,
    required String requestedMaskAssetId,
  }) {
    if (existing.maskAssetId != requestedMaskAssetId) {
      throw IdentityPolicyError(
        '마스크는 변경 불가 자산입니다. 부계정으로 새 정체성을 발급하세요.',
      );
    }
  }

  IdentitySlot resolveTargetSlot({
    required List<IdentitySlot> layout,
    required int requestedIndex,
  }) {
    final slot = layout.firstWhere(
      (s) => s.index == requestedIndex,
      orElse: () =>
          throw IdentityPolicyError('유효하지 않은 슬롯 인덱스: $requestedIndex'),
    );
    if (slot.isOccupied) {
      throw IdentityPolicyError('슬롯 $requestedIndex 은 이미 사용 중입니다.');
    }
    return slot;
  }
}
