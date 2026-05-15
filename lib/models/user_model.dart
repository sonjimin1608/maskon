import '../services/supabase_serialization.dart';

class ActiveFixedMask {
  final String userId;
  final String? identityId;
  final String maskId;
  final String name;
  final String bundleStoragePrefix;
  final String sourceImageStoragePath;
  final DateTime createdAt;
  final DateTime updatedAt;

  const ActiveFixedMask({
    required this.userId,
    this.identityId,
    required this.maskId,
    required this.name,
    required this.bundleStoragePrefix,
    this.sourceImageStoragePath = '',
    required this.createdAt,
    required this.updatedAt,
  });

  factory ActiveFixedMask.fromRow(Map<String, dynamic> row) {
    return ActiveFixedMask(
      userId: parseSupabaseString(
        row['user_id'] ?? row['userId'] ?? row['owner_user_id'],
      ),
      identityId: _parseOptionalString(row['identity_id'] ?? row['identityId']),
      maskId: parseSupabaseString(row['mask_id'] ?? row['maskId']),
      name: parseSupabaseString(row['name']),
      bundleStoragePrefix: parseSupabaseString(
        row['bundle_storage_prefix'] ?? row['bundleStoragePrefix'],
      ),
      sourceImageStoragePath: parseSupabaseString(
        row['source_image_storage_path'] ?? row['sourceImageStoragePath'],
      ),
      createdAt: parseSupabaseDateTime(row['created_at'] ?? row['createdAt']),
      updatedAt: parseSupabaseDateTime(row['updated_at'] ?? row['updatedAt']),
    );
  }

  Map<String, dynamic> toRow() {
    return {
      'user_id': userId,
      if (identityId != null && identityId!.isNotEmpty)
        'identity_id': identityId,
      'mask_id': maskId,
      'name': name,
      'bundle_storage_prefix': bundleStoragePrefix,
      'source_image_storage_path': sourceImageStoragePath,
      'created_at': createdAt.toIso8601String(),
      'updated_at': updatedAt.toIso8601String(),
    };
  }

  ActiveFixedMask copyWith({
    String? userId,
    String? identityId,
    String? maskId,
    String? name,
    String? bundleStoragePrefix,
    String? sourceImageStoragePath,
    DateTime? createdAt,
    DateTime? updatedAt,
  }) {
    return ActiveFixedMask(
      userId: userId ?? this.userId,
      identityId: identityId ?? this.identityId,
      maskId: maskId ?? this.maskId,
      name: name ?? this.name,
      bundleStoragePrefix: bundleStoragePrefix ?? this.bundleStoragePrefix,
      sourceImageStoragePath:
          sourceImageStoragePath ?? this.sourceImageStoragePath,
      createdAt: createdAt ?? this.createdAt,
      updatedAt: updatedAt ?? this.updatedAt,
    );
  }
}

class MaskIdentityModel {
  final String id;
  final String ownerUserId;
  final String handle;
  final String displayName;
  final String profileImageUrl;
  final String role;
  final int slotIndex;
  final DateTime createdAt;
  final DateTime updatedAt;
  final ActiveFixedMask? activeFixedMask;

  const MaskIdentityModel({
    required this.id,
    required this.ownerUserId,
    required this.handle,
    required this.displayName,
    this.profileImageUrl = '',
    required this.role,
    required this.slotIndex,
    required this.createdAt,
    required this.updatedAt,
    this.activeFixedMask,
  });

  bool get isPrimary => role == 'primary' || slotIndex == 0;
  String get displayHandle => handle.startsWith('@') ? handle : '@$handle';

  factory MaskIdentityModel.primaryFromProfileRow(
    Map<String, dynamic> row, {
    ActiveFixedMask? activeFixedMask,
  }) {
    final createdAt = parseSupabaseDateTime(
      row['created_at'] ?? row['createdAt'],
    );
    return MaskIdentityModel(
      id: parseSupabaseString(row['id'] ?? row['uid']),
      ownerUserId: parseSupabaseString(row['id'] ?? row['uid']),
      handle: parseSupabaseString(row['username']),
      displayName: parseSupabaseString(
        row['display_name'] ?? row['displayName'],
      ),
      profileImageUrl: parseSupabaseString(
        row['profile_image_url'] ?? row['profileImageUrl'],
      ),
      role: 'primary',
      slotIndex: 0,
      createdAt: createdAt,
      updatedAt: parseSupabaseDateTime(
        row['updated_at'] ?? row['updatedAt'],
        fallback: createdAt,
      ),
      activeFixedMask: activeFixedMask,
    );
  }

  factory MaskIdentityModel.fromRow(
    Map<String, dynamic> row, {
    ActiveFixedMask? activeFixedMask,
  }) {
    final nestedMask = _parseActiveFixedMask(
      row['identity_fixed_mask'] ??
          row['identityFixedMask'] ??
          row['identity_fixed_masks'],
    );
    return MaskIdentityModel(
      id: parseSupabaseString(row['identity_id'] ?? row['id']),
      ownerUserId: parseSupabaseString(
        row['owner_user_id'] ?? row['ownerUserId'] ?? row['user_id'],
      ),
      handle: parseSupabaseString(row['handle']),
      displayName: parseSupabaseString(
        row['display_name'] ?? row['displayName'],
      ),
      profileImageUrl: parseSupabaseString(
        row['profile_image_url'] ?? row['profileImageUrl'],
      ),
      role: parseSupabaseString(row['role'], fallback: 'secondary'),
      slotIndex: parseSupabaseInt(row['slot_index'] ?? row['slotIndex']),
      createdAt: parseSupabaseDateTime(row['created_at'] ?? row['createdAt']),
      updatedAt: parseSupabaseDateTime(row['updated_at'] ?? row['updatedAt']),
      activeFixedMask: activeFixedMask ?? nestedMask,
    );
  }

  Map<String, dynamic> toRow() {
    return {
      'identity_id': id,
      'owner_user_id': ownerUserId,
      'handle': handle,
      'display_name': displayName,
      'profile_image_url': profileImageUrl,
      'role': role,
      'slot_index': slotIndex,
      'created_at': createdAt.toIso8601String(),
      'updated_at': updatedAt.toIso8601String(),
    };
  }

  MaskIdentityModel copyWith({
    String? id,
    String? ownerUserId,
    String? handle,
    String? displayName,
    String? profileImageUrl,
    String? role,
    int? slotIndex,
    DateTime? createdAt,
    DateTime? updatedAt,
    ActiveFixedMask? activeFixedMask,
  }) {
    return MaskIdentityModel(
      id: id ?? this.id,
      ownerUserId: ownerUserId ?? this.ownerUserId,
      handle: handle ?? this.handle,
      displayName: displayName ?? this.displayName,
      profileImageUrl: profileImageUrl ?? this.profileImageUrl,
      role: role ?? this.role,
      slotIndex: slotIndex ?? this.slotIndex,
      createdAt: createdAt ?? this.createdAt,
      updatedAt: updatedAt ?? this.updatedAt,
      activeFixedMask: activeFixedMask ?? this.activeFixedMask,
    );
  }
}

class UserModel {
  final String uid;
  final String username;
  final String displayName;
  final String email;
  final String bio;
  final String profileImageUrl;
  final int followers;
  final int following;
  final int postCount;
  final DateTime createdAt;
  final ActiveFixedMask? activeFixedMask;
  final String? activeIdentityId;
  final List<MaskIdentityModel> identities;

  const UserModel({
    required this.uid,
    required this.username,
    required this.displayName,
    required this.email,
    this.bio = '',
    this.profileImageUrl = '',
    this.followers = 0,
    this.following = 0,
    this.postCount = 0,
    required this.createdAt,
    this.activeFixedMask,
    this.activeIdentityId,
    this.identities = const [],
  });

  bool get hasActiveMask => activeFixedMask != null;
  MaskIdentityModel? get activeIdentity {
    if (identities.isEmpty) {
      return null;
    }
    final id = activeIdentityId;
    if (id != null && id.isNotEmpty) {
      for (final identity in identities) {
        if (identity.id == id) {
          return identity;
        }
      }
    }
    for (final identity in identities) {
      if (identity.isPrimary) {
        return identity;
      }
    }
    return identities.first;
  }

  String get activeHandle => activeIdentity?.displayHandle ?? '@$username';

  factory UserModel.fromRow(
    Map<String, dynamic> row, {
    ActiveFixedMask? activeFixedMask,
    String? activeIdentityId,
    List<MaskIdentityModel>? identities,
  }) {
    final parsedIdentities = _resolveMaskIdentities(
      row,
      identities ??
          _parseMaskIdentities(row['mask_identities'] ?? row['identities']),
    );
    final parsedActiveIdentityId = _resolveActiveIdentityId(
      activeIdentityId ??
          _parseOptionalString(
            row['active_identity_id'] ?? row['activeIdentityId'],
          ),
      parsedIdentities,
    );
    final identityActiveMask = _maskForActiveIdentity(
      parsedIdentities,
      parsedActiveIdentityId,
    );
    return UserModel(
      uid: parseSupabaseString(row['id'] ?? row['uid']),
      username: parseSupabaseString(row['username']),
      displayName: parseSupabaseString(
        row['display_name'] ?? row['displayName'],
      ),
      email: parseSupabaseString(row['email']),
      bio: parseSupabaseString(row['bio']),
      profileImageUrl: parseSupabaseString(
        row['profile_image_url'] ?? row['profileImageUrl'],
      ),
      followers: parseSupabaseInt(row['followers']),
      following: parseSupabaseInt(row['following']),
      postCount: parseSupabaseInt(row['post_count'] ?? row['postCount']),
      createdAt: parseSupabaseDateTime(row['created_at'] ?? row['createdAt']),
      activeFixedMask:
          activeFixedMask ??
          identityActiveMask ??
          _parseActiveFixedMask(
            row['active_fixed_mask'] ??
                row['activeFixedMask'] ??
                row['active_fixed_masks'],
          ),
      activeIdentityId: parsedActiveIdentityId,
      identities: parsedIdentities,
    );
  }

  Map<String, dynamic> toRow() {
    return {
      'id': uid,
      'username': username,
      'display_name': displayName,
      'email': email,
      'bio': bio,
      'profile_image_url': profileImageUrl,
      'followers': followers,
      'following': following,
      'post_count': postCount,
      'created_at': createdAt.toIso8601String(),
    };
  }

  UserModel copyWith({
    String? uid,
    String? username,
    String? displayName,
    String? email,
    String? bio,
    String? profileImageUrl,
    int? followers,
    int? following,
    int? postCount,
    DateTime? createdAt,
    ActiveFixedMask? activeFixedMask,
    String? activeIdentityId,
    List<MaskIdentityModel>? identities,
    bool clearActiveFixedMask = false,
  }) {
    final nextIdentities = identities ?? this.identities;
    return UserModel(
      uid: uid ?? this.uid,
      username: username ?? this.username,
      displayName: displayName ?? this.displayName,
      email: email ?? this.email,
      bio: bio ?? this.bio,
      profileImageUrl: profileImageUrl ?? this.profileImageUrl,
      followers: followers ?? this.followers,
      following: following ?? this.following,
      postCount: postCount ?? this.postCount,
      createdAt: createdAt ?? this.createdAt,
      activeFixedMask: clearActiveFixedMask
          ? null
          : activeFixedMask ?? this.activeFixedMask,
      activeIdentityId: _resolveActiveIdentityId(
        activeIdentityId ?? this.activeIdentityId,
        nextIdentities,
      ),
      identities: nextIdentities,
    );
  }
}

String? _parseOptionalString(Object? value) {
  final parsed = parseSupabaseString(value);
  return parsed.isEmpty ? null : parsed;
}

ActiveFixedMask? _parseActiveFixedMask(Object? value) {
  if (value == null) {
    return null;
  }

  if (value is Map<String, dynamic>) {
    return ActiveFixedMask.fromRow(value);
  }

  if (value is Map) {
    return ActiveFixedMask.fromRow(Map<String, dynamic>.from(value));
  }

  if (value is Iterable && value.isNotEmpty) {
    return _parseActiveFixedMask(value.first);
  }

  return null;
}

List<MaskIdentityModel> _parseMaskIdentities(Object? value) {
  if (value is Iterable) {
    return [
      for (final item in value)
        if (item is Map<String, dynamic>)
          MaskIdentityModel.fromRow(item)
        else if (item is Map)
          MaskIdentityModel.fromRow(Map<String, dynamic>.from(item)),
    ];
  }
  return const [];
}

List<MaskIdentityModel> _resolveMaskIdentities(
  Map<String, dynamic> row,
  List<MaskIdentityModel> identities,
) {
  final primary = MaskIdentityModel.primaryFromProfileRow(row);
  final mergedById = <String, MaskIdentityModel>{};
  for (final identity in identities) {
    if (identity.id.isNotEmpty) {
      mergedById[identity.id] = identity;
    }
  }
  if (!mergedById.values.any((identity) => identity.isPrimary) &&
      primary.id.isNotEmpty) {
    mergedById[primary.id] = primary;
  }

  final merged = mergedById.values.toList()
    ..sort((a, b) {
      final slotCompare = a.slotIndex.compareTo(b.slotIndex);
      if (slotCompare != 0) {
        return slotCompare;
      }
      return a.createdAt.compareTo(b.createdAt);
    });
  return List<MaskIdentityModel>.unmodifiable(merged);
}

String? _resolveActiveIdentityId(
  String? activeIdentityId,
  List<MaskIdentityModel> identities,
) {
  final requested = activeIdentityId?.trim();
  if (requested != null &&
      requested.isNotEmpty &&
      identities.any((identity) => identity.id == requested)) {
    return requested;
  }
  for (final identity in identities) {
    if (identity.isPrimary) {
      return identity.id;
    }
  }
  return identities.isEmpty ? null : identities.first.id;
}

ActiveFixedMask? _maskForActiveIdentity(
  List<MaskIdentityModel> identities,
  String? activeIdentityId,
) {
  if (identities.isEmpty) {
    return null;
  }
  if (activeIdentityId != null && activeIdentityId.isNotEmpty) {
    for (final identity in identities) {
      if (identity.id == activeIdentityId) {
        return identity.activeFixedMask;
      }
    }
  }
  for (final identity in identities) {
    if (identity.isPrimary && identity.activeFixedMask != null) {
      return identity.activeFixedMask;
    }
  }
  return null;
}
