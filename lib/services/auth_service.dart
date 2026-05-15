import 'package:supabase_flutter/supabase_flutter.dart';

import '../models/user_model.dart';

class AuthService {
  static const String authRedirectUrl = 'com.maskon.maskon://login-callback/';
  static const String _deleteAccountFunctionName = 'delete-account';

  final SupabaseClient _client = Supabase.instance.client;

  User? get currentUser => _client.auth.currentUser;

  String? get currentUserId => _client.auth.currentUser?.id;

  Stream<AuthState> get authStateChanges => _client.auth.onAuthStateChange;

  Future<UserModel> signUp({
    required String email,
    required String password,
    required String username,
    required String displayName,
  }) async {
    final normalizedEmail = email.trim().toLowerCase();
    final normalizedUsername = username.trim().toLowerCase();

    final existingUsername = await _client
        .from('profiles')
        .select('id')
        .eq('username', normalizedUsername)
        .maybeSingle();

    if (existingUsername != null) {
      throw Exception('이 사용자 이름은 이미 사용 중입니다.');
    }

    final response = await _client.auth.signUp(
      email: normalizedEmail,
      password: password,
      emailRedirectTo: authRedirectUrl,
      data: {
        'username': normalizedUsername,
        'display_name': displayName.trim(),
        'bio': '',
        'profile_image_url': '',
      },
    );

    final user = response.user;
    if (user == null) {
      throw Exception('회원가입에 실패했습니다.');
    }

    if (response.session == null && currentUserId == null) {
      throw Exception(
        'Supabase Email Confirm이 켜져 있습니다. Dashboard에서 Authentication > Providers > Email > Confirm email을 꺼주세요.',
      );
    }

    final fallbackProfile = UserModel(
      uid: user.id,
      username: normalizedUsername,
      displayName: displayName.trim(),
      email: normalizedEmail,
      createdAt: DateTime.now(),
    );

    if (currentUserId == user.id) {
      await _client.from('profiles').upsert(fallbackProfile.toRow());
    }

    final profile = await getUser(user.id);
    return profile ?? fallbackProfile;
  }

  Future<UserModel> signIn({
    required String email,
    required String password,
  }) async {
    final normalizedEmail = email.trim().toLowerCase();
    final response = await _client.auth.signInWithPassword(
      email: normalizedEmail,
      password: password,
    );

    final user = response.user;
    if (user == null) {
      throw Exception('사용자 데이터를 찾을 수 없습니다.');
    }

    final profile = await getUser(user.id);
    if (profile == null) {
      throw Exception('사용자 프로필을 찾을 수 없습니다.');
    }

    return profile;
  }

  Future<void> signOut() async {
    await _client.auth.signOut();
  }

  Future<void> deleteIdentity({required String identityId}) async {
    try {
      await _invokeDeleteAccount({
        'action': 'delete_identity',
        'identity_id': identityId,
        'confirmation': 'DELETE_IDENTITY',
      });
    } catch (error) {
      if (!_isMissingDeleteAccountFunction(error)) {
        rethrow;
      }
      await _deleteIdentityDirectly(identityId: identityId);
    }
  }

  Future<void> deleteCurrentUser() async {
    await _invokeDeleteAccount({
      'action': 'delete_current_user',
      'confirmation': 'DELETE_ACCOUNT',
    });
  }

  Future<void> resetPassword(String email) async {
    await _client.auth.resetPasswordForEmail(
      email.trim().toLowerCase(),
      redirectTo: authRedirectUrl,
    );
  }

  Future<UserModel?> getUser(String uid) async {
    final row = await _client
        .from('profiles')
        .select()
        .eq('id', uid)
        .maybeSingle();

    if (row == null) {
      return null;
    }

    final profile = Map<String, dynamic>.from(row);
    final identities = await getMaskIdentities(uid);
    final activeIdentityId = await getActiveIdentityId(uid);
    final activeIdentity = _resolveActiveIdentity(identities, activeIdentityId);
    final activeMask =
        activeIdentity?.activeFixedMask ??
        ((activeIdentity == null || activeIdentity.isPrimary)
            ? await getActiveFixedMask(uid)
            : null);

    return UserModel.fromRow(
      profile,
      activeFixedMask: activeMask,
      activeIdentityId: activeIdentityId,
      identities: identities,
    );
  }

  Future<ActiveFixedMask?> getActiveFixedMask(String uid) async {
    final row = await _client
        .from('active_fixed_masks')
        .select()
        .eq('user_id', uid)
        .maybeSingle();

    if (row == null) {
      return null;
    }

    return ActiveFixedMask.fromRow(Map<String, dynamic>.from(row));
  }

  Future<List<MaskIdentityModel>> getMaskIdentities(String userId) async {
    try {
      final rows = await _client
          .from('mask_identities')
          .select()
          .eq('owner_user_id', userId)
          .order('slot_index');
      final masks = await _getIdentityFixedMasks(userId);
      return rows
          .map((row) {
            final identityRow = Map<String, dynamic>.from(row);
            final identityId =
                identityRow['identity_id']?.toString() ??
                identityRow['id']?.toString() ??
                '';
            return MaskIdentityModel.fromRow(
              identityRow,
              activeFixedMask: masks[identityId],
            );
          })
          .toList(growable: false);
    } on PostgrestException catch (error) {
      if (_isMissingSchemaError(error)) {
        return const [];
      }
      rethrow;
    }
  }

  Future<String?> getActiveIdentityId(String userId) async {
    try {
      final row = await _client
          .from('active_mask_identities')
          .select('identity_id')
          .eq('user_id', userId)
          .maybeSingle();
      return _optionalString(row?['identity_id']);
    } on PostgrestException catch (error) {
      if (_isMissingSchemaError(error)) {
        return null;
      }
      rethrow;
    }
  }

  Future<MaskIdentityModel?> ensurePrimaryIdentity(UserModel user) async {
    for (final identity in user.identities) {
      if (identity.isPrimary && identity.id != user.uid) {
        return identity;
      }
    }
    try {
      final handle = _safePrimaryHandle(user);
      final row = await _client
          .from('mask_identities')
          .upsert({
            'owner_user_id': user.uid,
            'handle': handle,
            'display_name': user.displayName.trim(),
            'role': 'primary',
            'slot_index': 0,
          }, onConflict: 'owner_user_id,slot_index')
          .select()
          .single();
      return MaskIdentityModel.fromRow(Map<String, dynamic>.from(row));
    } on PostgrestException catch (error) {
      if (_isMissingSchemaError(error)) {
        return null;
      }
      rethrow;
    }
  }

  Future<MaskIdentityModel> createMaskIdentity({
    required String ownerUserId,
    required String handle,
    required int slotIndex,
  }) async {
    final normalizedHandle = normalizeIdentityHandle(handle);
    if (normalizedHandle.length < 3 ||
        normalizedHandle.length > 30 ||
        !RegExp(
          r'^[a-z0-9_][a-z0-9._]*[a-z0-9_]$',
        ).hasMatch(normalizedHandle)) {
      throw Exception('핸들은 영문 소문자, 숫자, 밑줄로 시작/끝나는 3-30자여야 합니다.');
    }
    final role = slotIndex == 0 ? 'primary' : 'secondary';
    try {
      final row = await _client
          .from('mask_identities')
          .insert({
            'owner_user_id': ownerUserId,
            'handle': normalizedHandle,
            'display_name': normalizedHandle,
            'role': role,
            'slot_index': slotIndex,
          })
          .select()
          .single();
      return MaskIdentityModel.fromRow(Map<String, dynamic>.from(row));
    } on PostgrestException catch (error) {
      if (_isDuplicateIdentityHandle(error)) {
        throw Exception('이미 사용 중인 이름입니다');
      }
      rethrow;
    }
  }

  Future<MaskIdentityModel> updateIdentityHandle({
    required String ownerUserId,
    required String identityId,
    required String handle,
  }) async {
    final normalizedHandle = normalizeIdentityHandle(handle);
    if (normalizedHandle.length < 3 ||
        normalizedHandle.length > 30 ||
        !RegExp(
          r'^[a-z0-9_][a-z0-9._]*[a-z0-9_]$',
        ).hasMatch(normalizedHandle)) {
      throw Exception('닉네임은 영문 소문자, 숫자, 마침표, 밑줄만 사용한 3-30자여야 합니다.');
    }

    try {
      final row = await _client
          .from('mask_identities')
          .update({
            'handle': normalizedHandle,
            'display_name': normalizedHandle,
          })
          .eq('owner_user_id', ownerUserId)
          .eq('identity_id', identityId)
          .select()
          .single();
      return MaskIdentityModel.fromRow(Map<String, dynamic>.from(row));
    } on PostgrestException catch (error) {
      if (_isDuplicateIdentityHandle(error)) {
        throw Exception('이미 사용 중인 닉네임입니다');
      }
      rethrow;
    }
  }

  Future<void> switchActiveIdentity({
    required String userId,
    required String identityId,
  }) async {
    try {
      await _client.from('active_mask_identities').upsert({
        'user_id': userId,
        'identity_id': identityId,
      }, onConflict: 'user_id');
    } on PostgrestException catch (error) {
      if (_isMissingSchemaError(error)) {
        return;
      }
      rethrow;
    }
  }

  Future<ActiveFixedMask> saveActiveFixedMask({
    required String userId,
    String? identityId,
    required String maskId,
    required String name,
    required String bundleStoragePrefix,
    required String sourceImageStoragePath,
    required String profileImageUrl,
    bool saveLegacyActiveMask = true,
  }) async {
    ActiveFixedMask? identityMask;
    if (identityId != null && identityId.isNotEmpty) {
      try {
        final row = await _client
            .from('identity_fixed_masks')
            .upsert({
              'identity_id': identityId,
              'owner_user_id': userId,
              'mask_id': maskId,
              'name': name,
              'bundle_storage_prefix': bundleStoragePrefix,
              'source_image_storage_path': sourceImageStoragePath,
            }, onConflict: 'identity_id')
            .select()
            .single();
        await _client
            .from('mask_identities')
            .update({'profile_image_url': profileImageUrl})
            .eq('owner_user_id', userId)
            .eq('identity_id', identityId);
        identityMask = ActiveFixedMask.fromRow(Map<String, dynamic>.from(row));
      } on PostgrestException catch (error) {
        if (!_isMissingSchemaError(error)) {
          rethrow;
        }
      }
    }

    if (identityMask != null && !saveLegacyActiveMask) {
      return identityMask;
    }

    if (!saveLegacyActiveMask) {
      throw Exception('target identity mask storage is not available.');
    }

    final row = await _client
        .from('active_fixed_masks')
        .upsert({
          'user_id': userId,
          'mask_id': maskId,
          'name': name,
          'bundle_storage_prefix': bundleStoragePrefix,
          'source_image_storage_path': sourceImageStoragePath,
        }, onConflict: 'user_id')
        .select()
        .single();
    await _client
        .from('profiles')
        .update({'profile_image_url': profileImageUrl})
        .eq('id', userId);

    final legacyMask = ActiveFixedMask.fromRow(Map<String, dynamic>.from(row));
    return identityMask ?? legacyMask.copyWith(identityId: identityId);
  }

  Future<void> updateProfile({
    required String uid,
    String? displayName,
    String? bio,
    String? profileImageUrl,
  }) async {
    final data = <String, dynamic>{};
    if (displayName != null) {
      data['display_name'] = displayName.trim();
    }
    if (bio != null) {
      data['bio'] = bio;
    }
    if (profileImageUrl != null) {
      data['profile_image_url'] = profileImageUrl;
    }

    if (data.isNotEmpty) {
      await _client.from('profiles').update(data).eq('id', uid);
    }
  }

  Future<void> _invokeDeleteAccount(Map<String, Object?> body) async {
    try {
      await _client.functions.invoke(_deleteAccountFunctionName, body: body);
    } on FunctionException catch (error) {
      throw Exception(_functionErrorMessage(error));
    }
  }

  String _functionErrorMessage(FunctionException error) {
    final details = error.details;
    if (details is Map) {
      final errorBody = details['error'];
      if (errorBody is Map && errorBody['message'] != null) {
        return errorBody['message'].toString();
      }
      if (details['message'] != null) {
        return details['message'].toString();
      }
    }
    return error.reasonPhrase ?? '계정 삭제에 실패했습니다.';
  }

  Future<void> _deleteIdentityDirectly({required String identityId}) async {
    final userId = currentUserId;
    if (userId == null || userId.isEmpty) {
      throw Exception('Login is required.');
    }

    final identityRow = await _client
        .from('mask_identities')
        .select('identity_id, owner_user_id, slot_index, role')
        .eq('owner_user_id', userId)
        .eq('identity_id', identityId)
        .maybeSingle();
    if (identityRow == null) {
      throw Exception('Identity not found.');
    }

    final identity = Map<String, dynamic>.from(identityRow);
    final slotIndex =
        int.tryParse(identity['slot_index']?.toString() ?? '') ?? -1;
    final role = identity['role']?.toString() ?? '';
    if (slotIndex == 0 || role == 'primary') {
      throw Exception('Primary identity cannot be deleted here.');
    }

    await _client
        .from('comments')
        .delete()
        .eq('user_id', userId)
        .eq('author_identity_id', identityId);
    await _client
        .from('posts')
        .delete()
        .eq('user_id', userId)
        .eq('author_identity_id', identityId);
    await _client
        .from('mask_identities')
        .delete()
        .eq('owner_user_id', userId)
        .eq('identity_id', identityId);
  }

  bool _isMissingDeleteAccountFunction(Object error) {
    final message = error.toString().toLowerCase();
    return message.contains('requested function was not found') ||
        message.contains('function not found') ||
        (message.contains(_deleteAccountFunctionName) &&
            message.contains('not found'));
  }

  String normalizeIdentityHandle(String handle) {
    return handle.trim().replaceFirst(RegExp(r'^@+'), '').toLowerCase();
  }

  String _safePrimaryHandle(UserModel user) {
    final normalized = normalizeIdentityHandle(user.username);
    if (normalized.length >= 3 &&
        normalized.length <= 30 &&
        RegExp(r'^[a-z0-9_][a-z0-9._]*[a-z0-9_]$').hasMatch(normalized)) {
      return normalized;
    }
    final compactUserId = user.uid.replaceAll('-', '');
    final suffix = compactUserId.length >= 8
        ? compactUserId.substring(0, 8)
        : compactUserId;
    return 'user_$suffix';
  }

  Future<Map<String, ActiveFixedMask>> _getIdentityFixedMasks(
    String userId,
  ) async {
    try {
      final rows = await _client
          .from('identity_fixed_masks')
          .select()
          .eq('owner_user_id', userId);
      final masks = <String, ActiveFixedMask>{};
      for (final row in rows) {
        final mask = ActiveFixedMask.fromRow(Map<String, dynamic>.from(row));
        final identityId = mask.identityId;
        if (identityId != null && identityId.isNotEmpty) {
          masks[identityId] = mask;
        }
      }
      return masks;
    } on PostgrestException catch (error) {
      if (_isMissingSchemaError(error)) {
        return const {};
      }
      rethrow;
    }
  }

  MaskIdentityModel? _resolveActiveIdentity(
    List<MaskIdentityModel> identities,
    String? activeIdentityId,
  ) {
    if (identities.isEmpty) {
      return null;
    }
    if (activeIdentityId != null && activeIdentityId.isNotEmpty) {
      for (final identity in identities) {
        if (identity.id == activeIdentityId) {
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

  String? _optionalString(Object? value) {
    final string = value?.toString() ?? '';
    return string.isEmpty ? null : string;
  }

  bool _isDuplicateIdentityHandle(PostgrestException error) {
    if (error.code != '23505') {
      return false;
    }
    final details = error.details?.toString().toLowerCase() ?? '';
    final message = error.message.toLowerCase();
    return message.contains('mask_identities_handle_key') ||
        details.contains('mask_identities_handle_key') ||
        details.contains('key (handle)');
  }

  bool _isMissingSchemaError(PostgrestException error) {
    final message = error.message.toLowerCase();
    return error.code == 'PGRST204' ||
        error.code == 'PGRST205' ||
        error.code == '42P01' ||
        error.code == '42703' ||
        message.contains('active_identity_id') ||
        message.contains('active_mask_identities') ||
        message.contains('mask_identities') ||
        message.contains('identity_fixed_masks') ||
        message.contains('schema cache');
  }
}
