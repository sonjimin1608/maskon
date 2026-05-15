import 'dart:async';

import 'package:flutter/material.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

import '../models/user_model.dart';
import '../services/auth_service.dart';

class AuthProvider extends ChangeNotifier {
  final AuthService _authService = AuthService();

  UserModel? _user;
  bool _isLoading = false;
  bool _isDeletingAccount = false;
  String? _errorMessage;

  StreamSubscription<AuthState>? _authSubscription;

  UserModel? get user => _user;
  bool get isLoading => _isLoading;
  bool get isDeletingAccount => _isDeletingAccount;
  bool get isAuthenticated => _user != null;
  String? get errorMessage => _errorMessage;
  String? get currentUserId => _authService.currentUserId;
  ActiveFixedMask? get activeFixedMask => _user?.activeFixedMask;
  MaskIdentityModel? get activeIdentity => _user?.activeIdentity;
  String? get activeIdentityId =>
      _user?.activeIdentity?.id ?? _user?.activeIdentityId;
  List<MaskIdentityModel> get identities => _user?.identities ?? const [];
  String get activeHandle => _user?.activeHandle ?? _user?.username ?? '';
  bool get hasActiveMask => _user?.hasActiveMask ?? false;

  AuthProvider() {
    _authSubscription = _authService.authStateChanges.listen(
      _onAuthChanged,
      onError: (error, stackTrace) {
        debugPrint('Auth stream error: $error');
      },
    );
  }

  Future<void> _onAuthChanged(AuthState state) async {
    final session = state.session;
    _errorMessage = null;

    if (session == null) {
      _user = null;
      _isLoading = false;
      notifyListeners();
      return;
    }

    _isLoading = true;
    notifyListeners();

    try {
      _user = await _authService.getUser(session.user.id);
      await _ensureActiveIdentityReady();
      if (_user == null) {
        _errorMessage = '회원 정보를 불러오지 못했습니다.';
      }
    } catch (error) {
      debugPrint('Error fetching user: $error');
      _user = null;
      _errorMessage = '회원 정보를 불러오지 못했습니다.';
    } finally {
      _isLoading = false;
      notifyListeners();
    }
  }

  Future<bool> signUp({
    required String email,
    required String password,
    required String username,
    required String displayName,
  }) async {
    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    try {
      await _authService.signUp(
        email: email,
        password: password,
        username: username,
        displayName: displayName,
      );

      final currentUserId = _authService.currentUserId;
      if (currentUserId != null) {
        _user = await _authService.getUser(currentUserId);
        await _ensureActiveIdentityReady();
      } else {
        _user = null;
      }

      if (_user == null && currentUserId != null) {
        _errorMessage = '회원 정보를 불러오지 못했습니다.';
        return false;
      }

      return true;
    } on AuthException catch (e) {
      _errorMessage = _getAuthErrorMessage(e);
      _user = null;
      return false;
    } on PostgrestException catch (e) {
      _errorMessage = _getPostgrestErrorMessage(e);
      _user = null;
      return false;
    } catch (e) {
      _errorMessage = _getUnexpectedErrorMessage(e);
      _user = null;
      return false;
    } finally {
      _isLoading = false;
      notifyListeners();
    }
  }

  Future<bool> signIn({required String email, required String password}) async {
    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    try {
      _user = await _authService.signIn(email: email, password: password);
      await _ensureActiveIdentityReady();

      if (_authService.currentUserId == null) {
        _errorMessage = '로그인 상태를 확인할 수 없습니다.';
        _user = null;
        return false;
      }

      return true;
    } on AuthException catch (e) {
      _errorMessage = _getAuthErrorMessage(e);
      _user = null;
      return false;
    } on PostgrestException catch (e) {
      _errorMessage = _getPostgrestErrorMessage(e);
      _user = null;
      return false;
    } catch (e) {
      _errorMessage = _getUnexpectedErrorMessage(e);
      _user = null;
      return false;
    } finally {
      _isLoading = false;
      notifyListeners();
    }
  }

  Future<void> signOut() async {
    // Flip auth state locally first so the app swaps to LoginScreen
    // immediately, even if the Supabase network call is slow or fails.
    _user = null;
    _errorMessage = null;
    _isLoading = false;
    notifyListeners();
    try {
      await _authService.signOut();
    } catch (error) {
      debugPrint('signOut error: $error');
    }
  }

  Future<bool> deleteActiveSecondaryIdentity() async {
    final user = _user;
    if (user == null) return false;
    final identity = user.activeIdentity;
    if (identity == null || identity.isPrimary) {
      _errorMessage = '삭제할 부계정으로 전환한 뒤 다시 시도해 주세요.';
      notifyListeners();
      return false;
    }

    _isDeletingAccount = true;
    _errorMessage = null;
    notifyListeners();
    try {
      await _authService.deleteIdentity(identityId: identity.id);
      final refreshedUser = await _authService.getUser(user.uid);
      _user = refreshedUser ?? user;
      await _ensureActiveIdentityReady();
      return true;
    } catch (error) {
      _errorMessage = _getUnexpectedErrorMessage(error);
      return false;
    } finally {
      _isDeletingAccount = false;
      notifyListeners();
    }
  }

  Future<bool> deleteCurrentAccount() async {
    if (_user == null) return false;

    _isDeletingAccount = true;
    _errorMessage = null;
    notifyListeners();
    try {
      await _authService.deleteCurrentUser();
      _user = null;
      _isLoading = false;
      try {
        await _authService.signOut();
      } catch (error) {
        debugPrint('signOut after delete error: $error');
      }
      return true;
    } catch (error) {
      _errorMessage = _getUnexpectedErrorMessage(error);
      return false;
    } finally {
      _isDeletingAccount = false;
      notifyListeners();
    }
  }

  Future<void> refreshUser() async {
    final currentUserId = _authService.currentUserId;
    if (currentUserId == null) {
      _user = null;
      notifyListeners();
      return;
    }

    _user = await _authService.getUser(currentUserId);
    await _ensureActiveIdentityReady();
    notifyListeners();
  }

  Future<ActiveFixedMask?> saveActiveFixedMask({
    String? identityId,
    required String maskId,
    required String name,
    required String bundleStoragePrefix,
    required String sourceImageStoragePath,
    required String profileImageUrl,
  }) async {
    if (_user == null) return null;

    var targetIdentityId = identityId ?? _user!.activeIdentityId;
    if (targetIdentityId == null || targetIdentityId.isEmpty) {
      final primaryIdentity = await _authService.ensurePrimaryIdentity(_user!);
      if (primaryIdentity != null) {
        targetIdentityId = primaryIdentity.id;
        _user = _user!.copyWith(
          activeIdentityId: primaryIdentity.id,
          identities: _mergeIdentity(_user!.identities, primaryIdentity),
        );
      }
    }

    final targetIdentity = _identityById(_user!.identities, targetIdentityId);
    final activeMask = await _authService.saveActiveFixedMask(
      userId: _user!.uid,
      identityId: targetIdentityId,
      maskId: maskId,
      name: name,
      bundleStoragePrefix: bundleStoragePrefix,
      sourceImageStoragePath: sourceImageStoragePath,
      profileImageUrl: profileImageUrl,
      saveLegacyActiveMask: targetIdentity == null || targetIdentity.isPrimary,
    );

    final activeTargetId = _user!.activeIdentity?.id;
    final isActiveTarget =
        targetIdentityId == null ||
        targetIdentityId.isEmpty ||
        targetIdentityId == activeTargetId;
    final updatesUserProfile =
        targetIdentity == null || targetIdentity.isPrimary;
    _user = _user!.copyWith(
      profileImageUrl: updatesUserProfile
          ? profileImageUrl
          : _user!.profileImageUrl,
      activeFixedMask: isActiveTarget ? activeMask : null,
      activeIdentityId: isActiveTarget
          ? targetIdentityId
          : _user!.activeIdentityId,
      identities: _mergeIdentityMask(
        _user!.identities,
        activeMask,
        profileImageUrl: profileImageUrl,
      ),
    );
    notifyListeners();

    return activeMask;
  }

  Future<MaskIdentityModel?> createMaskIdentity({
    required String handle,
    required int slotIndex,
  }) async {
    if (_user == null) return null;

    if (slotIndex > 0 &&
        !_user!.identities.any(
          (identity) => identity.isPrimary && identity.id != _user!.uid,
        )) {
      final primaryIdentity = await _authService.ensurePrimaryIdentity(_user!);
      if (primaryIdentity != null) {
        _user = _user!.copyWith(
          activeIdentityId: _user!.activeIdentityId ?? primaryIdentity.id,
          identities: _mergeIdentity(_user!.identities, primaryIdentity),
        );
      }
    }

    final identity = await _authService.createMaskIdentity(
      ownerUserId: _user!.uid,
      handle: handle,
      slotIndex: slotIndex,
    );
    await _authService.switchActiveIdentity(
      userId: _user!.uid,
      identityId: identity.id,
    );
    _user = _user!.copyWith(
      activeIdentityId: identity.id,
      identities: _mergeIdentity(_user!.identities, identity),
      clearActiveFixedMask: identity.activeFixedMask == null,
      activeFixedMask: identity.activeFixedMask,
    );
    notifyListeners();
    return identity;
  }

  Future<void> switchActiveIdentity(String identityId) =>
      switchIdentity(identityId);

  Future<void> switchIdentity(String identityId) async {
    if (_user == null || identityId.isEmpty) return;
    var targetIdentityId = identityId;
    var localIdentity = _identityById(_user!.identities, targetIdentityId);
    if (localIdentity?.id == _user!.uid) {
      final primaryIdentity = await _authService.ensurePrimaryIdentity(_user!);
      if (primaryIdentity == null) return;
      targetIdentityId = primaryIdentity.id;
      localIdentity = primaryIdentity;
      _user = _user!.copyWith(
        identities: _mergeIdentity(_user!.identities, primaryIdentity),
      );
    }
    if (localIdentity == null) return;

    await _authService.switchActiveIdentity(
      userId: _user!.uid,
      identityId: targetIdentityId,
    );
    final refreshedUser = await _authService.getUser(_user!.uid);
    final baseUser = refreshedUser ?? _user!;
    final targetIdentity =
        _identityById(baseUser.identities, targetIdentityId) ?? localIdentity;
    final activeMask =
        targetIdentity.activeFixedMask ??
        (targetIdentity.isPrimary ? baseUser.activeFixedMask : null);
    _user = baseUser.copyWith(
      activeIdentityId: targetIdentityId,
      activeFixedMask: activeMask,
      clearActiveFixedMask: activeMask == null,
      identities: _mergeIdentity(baseUser.identities, targetIdentity),
    );
    notifyListeners();
  }

  Future<void> updateActiveIdentityHandle(String handle) async {
    if (_user == null) return;

    var targetIdentity = _user!.activeIdentity;
    if (targetIdentity == null || targetIdentity.id == _user!.uid) {
      final primaryIdentity = await _authService.ensurePrimaryIdentity(_user!);
      if (primaryIdentity == null) {
        throw Exception('닉네임을 변경할 프로필을 찾을 수 없습니다.');
      }
      targetIdentity = primaryIdentity;
      _user = _user!.copyWith(
        activeIdentityId: primaryIdentity.id,
        identities: _mergeIdentity(_user!.identities, primaryIdentity),
      );
    }

    final updatedIdentity = await _authService.updateIdentityHandle(
      ownerUserId: _user!.uid,
      identityId: targetIdentity.id,
      handle: handle,
    );
    final refreshedUser = await _authService.getUser(_user!.uid);
    if (refreshedUser != null) {
      _user = refreshedUser.copyWith(activeIdentityId: updatedIdentity.id);
    } else {
      final existingIdentity = _identityById(
        _user!.identities,
        updatedIdentity.id,
      );
      _user = _user!.copyWith(
        activeIdentityId: updatedIdentity.id,
        identities: _mergeIdentity(
          _user!.identities,
          updatedIdentity.copyWith(
            activeFixedMask: existingIdentity?.activeFixedMask,
          ),
        ),
      );
    }

    notifyListeners();
  }

  Future<void> updateProfile({
    String? displayName,
    String? bio,
    String? profileImageUrl,
  }) async {
    if (_user == null) return;

    await _authService.updateProfile(
      uid: _user!.uid,
      displayName: displayName,
      bio: bio,
      profileImageUrl: profileImageUrl,
    );

    final updatedUser = await _authService.getUser(_user!.uid);
    if (updatedUser != null) {
      _user = updatedUser;
    } else {
      _user = _user!.copyWith(
        displayName: displayName ?? _user!.displayName,
        bio: bio ?? _user!.bio,
        profileImageUrl: profileImageUrl ?? _user!.profileImageUrl,
      );
    }

    notifyListeners();
  }

  void clearError() {
    _errorMessage = null;
    notifyListeners();
  }

  List<MaskIdentityModel> _mergeIdentity(
    List<MaskIdentityModel> identities,
    MaskIdentityModel identity,
  ) {
    var replaced = false;
    final merged = <MaskIdentityModel>[];
    for (final existing in identities) {
      if (existing.id == identity.id ||
          existing.slotIndex == identity.slotIndex) {
        merged.add(identity);
        replaced = true;
      } else {
        merged.add(existing);
      }
    }
    if (!replaced) {
      merged.add(identity);
    }
    merged.sort((a, b) => a.slotIndex.compareTo(b.slotIndex));
    return merged;
  }

  List<MaskIdentityModel> _mergeIdentityMask(
    List<MaskIdentityModel> identities,
    ActiveFixedMask activeMask, {
    String? profileImageUrl,
  }) {
    final identityId = activeMask.identityId;
    if (identityId == null || identityId.isEmpty) {
      return identities;
    }
    return [
      for (final identity in identities)
        if (identity.id == identityId)
          identity.copyWith(
            activeFixedMask: activeMask,
            profileImageUrl: profileImageUrl ?? identity.profileImageUrl,
          )
        else
          identity,
    ];
  }

  MaskIdentityModel? _identityById(
    List<MaskIdentityModel> identities,
    String? identityId,
  ) {
    if (identityId == null || identityId.isEmpty) {
      return null;
    }
    for (final identity in identities) {
      if (identity.id == identityId) {
        return identity;
      }
    }
    return null;
  }

  Future<void> _ensureActiveIdentityReady() async {
    final user = _user;
    if (user == null) {
      return;
    }

    final activeIdentity = user.activeIdentity;
    if (activeIdentity != null && activeIdentity.id != user.uid) {
      return;
    }

    final primaryIdentity = await _authService.ensurePrimaryIdentity(user);
    if (primaryIdentity == null) {
      return;
    }

    await _authService.switchActiveIdentity(
      userId: user.uid,
      identityId: primaryIdentity.id,
    );

    final refreshedUser = await _authService.getUser(user.uid);
    final baseUser = refreshedUser ?? user;
    _user = baseUser.copyWith(
      activeIdentityId: primaryIdentity.id,
      identities: _mergeIdentity(baseUser.identities, primaryIdentity),
    );
  }

  String _getAuthErrorMessage(AuthException error) {
    switch (error.code) {
      case 'invalid_credentials':
      case 'user_not_found':
        return '이메일 또는 비밀번호가 올바르지 않습니다.';
      case 'email_not_confirmed':
        return '이메일 인증 후 다시 로그인해주세요.';
      case 'weak_password':
        return '비밀번호가 너무 약합니다.';
      case 'email_address_invalid':
        return '유효하지 않은 이메일입니다.';
      case 'email_exists':
      case 'user_already_exists':
        return '이미 사용 중인 이메일입니다.';
      case 'over_email_send_rate_limit':
        return '너무 많은 요청입니다. 잠시 후 다시 시도해주세요.';
      case 'signup_disabled':
        return '회원가입이 비활성화되어 있습니다.';
      default:
        return error.message;
    }
  }

  String _getUnexpectedErrorMessage(Object error) {
    final message = error.toString().replaceAll('Exception: ', '');
    if (message.contains('SocketFailed') ||
        message.contains('Failed host lookup') ||
        message.contains('No address associated with hostname')) {
      return 'Supabase 서버에 연결할 수 없습니다. .env의 SUPABASE_URL을 확인해주세요.';
    }

    return message;
  }

  String _getPostgrestErrorMessage(PostgrestException error) {
    if (error.code == 'PGRST205' || error.message.contains('public.profiles')) {
      return 'Supabase에 profiles 테이블이 없습니다. supabase/schema.sql을 SQL Editor에서 먼저 실행해주세요.';
    }

    return error.message;
  }

  @override
  void dispose() {
    _authSubscription?.cancel();
    super.dispose();
  }
}
