import 'identity_repository.dart';
import 'models/mask_identity.dart';
import 'models/sub_account_purchase.dart';

/// 메모리 기반 [IdentityRepository] 구현. Phase 0 §1.4 (DI 와이어링) 시점에
/// Supabase 구현이 아직 없는 상태에서 화면 컴파일·기본 동작을 가능하게 한다.
///
/// §8.2 (`SupabaseIdentityRepository` 등장) 시점에 이 클래스 + barrel export 는 삭제한다.
class InMemoryIdentityRepository implements IdentityRepository {
  InMemoryIdentityRepository({List<MaskIdentity>? seed})
      : _identities = <MaskIdentity>[...?seed],
        _purchases = <SubAccountPurchase>[];

  final List<MaskIdentity> _identities;
  final List<SubAccountPurchase> _purchases;

  @override
  Future<List<MaskIdentity>> listForUser(String userId) async {
    return _identities.where((i) => i.ownerUserId == userId).toList();
  }

  @override
  Future<MaskIdentity> create(MaskIdentity identity) async {
    _identities.add(identity);
    return identity;
  }

  @override
  Future<SubAccountPurchase> recordPurchase(SubAccountPurchase purchase) async {
    _purchases.add(purchase);
    return purchase;
  }

  @override
  Future<SubAccountPurchase> updatePurchaseStatus(
    SubAccountPurchase purchase,
  ) async {
    final index = _purchases.indexWhere((p) => p.id == purchase.id);
    if (index < 0) {
      _purchases.add(purchase);
    } else {
      _purchases[index] = purchase;
    }
    return purchase;
  }
}
