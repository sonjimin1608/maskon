import 'package:supabase_flutter/supabase_flutter.dart';

import '../models/user_model.dart';

class AuthService {
  static const String authRedirectUrl = 'com.maskon.maskon://login-callback/';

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

    final activeMask = await getActiveFixedMask(uid);

    return UserModel.fromRow(
      Map<String, dynamic>.from(row),
      activeFixedMask: activeMask,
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

  Future<ActiveFixedMask> saveActiveFixedMask({
    required String userId,
    required String maskId,
    required String name,
    required String bundleStoragePrefix,
    required String sourceImageStoragePath,
  }) async {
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

    return ActiveFixedMask.fromRow(Map<String, dynamic>.from(row));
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
}
