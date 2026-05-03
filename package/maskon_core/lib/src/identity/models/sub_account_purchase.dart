import 'package:meta/meta.dart';

enum SubAccountPurchaseStatus {
  pending,
  paid,
  failed,
  refunded,
}

@immutable
class SubAccountPurchase {
  const SubAccountPurchase({
    required this.id,
    required this.userId,
    required this.priceKrw,
    required this.status,
    required this.createdAt,
    required this.targetSlotIndex,
    this.pgTransactionId,
    this.completedAt,
  });

  final String id;
  final String userId;
  final int priceKrw;
  final SubAccountPurchaseStatus status;
  final DateTime createdAt;
  final int targetSlotIndex;
  final String? pgTransactionId;
  final DateTime? completedAt;

  SubAccountPurchase copyWith({
    SubAccountPurchaseStatus? status,
    String? pgTransactionId,
    DateTime? completedAt,
  }) {
    return SubAccountPurchase(
      id: id,
      userId: userId,
      priceKrw: priceKrw,
      status: status ?? this.status,
      createdAt: createdAt,
      targetSlotIndex: targetSlotIndex,
      pgTransactionId: pgTransactionId ?? this.pgTransactionId,
      completedAt: completedAt ?? this.completedAt,
    );
  }
}
