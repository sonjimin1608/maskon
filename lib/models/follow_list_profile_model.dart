import 'user_model.dart';

class FollowListProfileModel {
  const FollowListProfileModel({
    required this.userId,
    this.identityId,
    required this.username,
    required this.displayName,
    required this.profileImageUrl,
  });

  final String userId;
  final String? identityId;
  final String username;
  final String displayName;
  final String profileImageUrl;

  String get targetKey =>
      buildFollowTargetKey(userId: userId, identityId: identityId);

  factory FollowListProfileModel.fromUser(UserModel user) {
    return FollowListProfileModel(
      userId: user.uid,
      username: user.username,
      displayName: user.displayName,
      profileImageUrl: user.profileImageUrl,
    );
  }

  factory FollowListProfileModel.fromIdentity(
    MaskIdentityModel identity, {
    required String ownerUserId,
  }) {
    return FollowListProfileModel(
      userId: ownerUserId,
      identityId: identity.id,
      username: _stripHandlePrefix(identity.handle),
      displayName: identity.displayName,
      profileImageUrl: identity.profileImageUrl,
    );
  }
}

String buildFollowTargetKey({required String userId, String? identityId}) {
  final normalizedIdentityId = identityId?.trim();
  if (normalizedIdentityId == null || normalizedIdentityId.isEmpty) {
    return userId;
  }
  return '$userId::$normalizedIdentityId';
}

String _stripHandlePrefix(String handle) {
  return handle.trim().replaceFirst(RegExp(r'^@+'), '');
}
