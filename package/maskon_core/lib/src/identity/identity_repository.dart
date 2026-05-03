import 'models/mask_identity.dart';
import 'models/sub_account_purchase.dart';

abstract class IdentityRepository {
  Future<List<MaskIdentity>> listForUser(String userId);
  Future<MaskIdentity> create(MaskIdentity identity);
  Future<SubAccountPurchase> recordPurchase(SubAccountPurchase purchase);
  Future<SubAccountPurchase> updatePurchaseStatus(
    SubAccountPurchase purchase,
  );
}
