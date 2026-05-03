import 'package:flutter/foundation.dart';

import 'identity_repository.dart';
import 'identity_switcher.dart';
import 'models/identity_slot.dart';
import 'models/mask_identity.dart';

class IdentityController extends ChangeNotifier {
  IdentityController({
    required IdentityRepository repository,
    IdentitySwitcher switcher = const IdentitySwitcher(),
  })  : _repository = repository,
        _switcher = switcher;

  final IdentityRepository _repository;
  final IdentitySwitcher _switcher;

  String? _userId;
  List<MaskIdentity> _identities = const <MaskIdentity>[];
  List<IdentitySlot> _slots = IdentitySlot.emptyLayout();
  String? _activeIdentityId;
  bool _isLoading = false;

  List<MaskIdentity> get identities => List.unmodifiable(_identities);
  List<IdentitySlot> get slots => List.unmodifiable(_slots);
  bool get isLoading => _isLoading;

  MaskIdentity? get activeIdentity {
    final id = _activeIdentityId;
    if (id == null) return null;
    for (final identity in _identities) {
      if (identity.id == id) return identity;
    }
    return null;
  }

  Future<void> loadFor(String userId) async {
    _userId = userId;
    _isLoading = true;
    notifyListeners();
    try {
      _identities = await _repository.listForUser(userId);
      _slots = _composeSlots(_identities);
      _activeIdentityId ??= _identities.isNotEmpty ? _identities.first.id : null;
    } finally {
      _isLoading = false;
      notifyListeners();
    }
  }

  Future<MaskIdentity> registerIdentity(MaskIdentity identity) async {
    _switcher.assertCanAddIdentity(existing: _identities);
    final created = await _repository.create(identity);
    _identities = <MaskIdentity>[..._identities, created];
    _slots = _composeSlots(_identities);
    _activeIdentityId ??= created.id;
    notifyListeners();
    return created;
  }

  void switchTo(String identityId) {
    final exists = _identities.any((i) => i.id == identityId);
    if (!exists) return;
    if (_activeIdentityId == identityId) return;
    _activeIdentityId = identityId;
    notifyListeners();
  }

  String? get currentUserId => _userId;

  List<IdentitySlot> _composeSlots(List<MaskIdentity> identities) {
    final layout = IdentitySlot.emptyLayout();
    return <IdentitySlot>[
      for (final slot in layout)
        IdentitySlot(
          index: slot.index,
          role: slot.role,
          maskIdentityId: identities
              .where((i) => i.slotIndex == slot.index)
              .map((i) => i.id)
              .firstOrNull,
        ),
    ];
  }
}

extension<T> on Iterable<T> {
  T? get firstOrNull {
    final iter = iterator;
    if (!iter.moveNext()) return null;
    return iter.current;
  }
}
