import '../services/supabase_serialization.dart';

class ActiveFixedMask {
  final String userId;
  final String maskId;
  final String name;
  final String bundleStoragePrefix;
  final String sourceImageStoragePath;
  final DateTime createdAt;
  final DateTime updatedAt;

  const ActiveFixedMask({
    required this.userId,
    required this.maskId,
    required this.name,
    required this.bundleStoragePrefix,
    this.sourceImageStoragePath = '',
    required this.createdAt,
    required this.updatedAt,
  });

  factory ActiveFixedMask.fromRow(Map<String, dynamic> row) {
    return ActiveFixedMask(
      userId: parseSupabaseString(row['user_id'] ?? row['userId']),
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
    String? maskId,
    String? name,
    String? bundleStoragePrefix,
    String? sourceImageStoragePath,
    DateTime? createdAt,
    DateTime? updatedAt,
  }) {
    return ActiveFixedMask(
      userId: userId ?? this.userId,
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
  });

  bool get hasActiveMask => activeFixedMask != null;

  factory UserModel.fromRow(
    Map<String, dynamic> row, {
    ActiveFixedMask? activeFixedMask,
  }) {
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
          _parseActiveFixedMask(
            row['active_fixed_mask'] ??
                row['activeFixedMask'] ??
                row['active_fixed_masks'],
          ),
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
  }) {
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
      activeFixedMask: activeFixedMask ?? this.activeFixedMask,
    );
  }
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
