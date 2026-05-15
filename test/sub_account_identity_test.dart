import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:maskon/models/follow_list_profile_model.dart';
import 'package:maskon/models/user_model.dart';
import 'package:maskon_core/maskon_core.dart';

void main() {
  group('sub-account identity serialization', () {
    test('MaskIdentityModel keeps handle separate from the identity mask', () {
      final identity = MaskIdentityModel.fromRow({
        'identity_id': 'identity-secondary',
        'owner_user_id': 'user-1',
        'handle': 'artist.alt',
        'display_name': 'Artist Alt',
        'profile_image_url': 'https://example.com/identity.jpg',
        'role': 'secondary',
        'slot_index': 1,
        'created_at': '2026-05-13T03:30:00+00:00',
        'updated_at': '2026-05-13T04:30:00+00:00',
        'identity_fixed_mask': {
          'owner_user_id': 'user-1',
          'identity_id': 'identity-secondary',
          'mask_id': 'mask-secondary',
          'name': 'Secondary Mask',
          'bundle_storage_prefix': 'user-1/identity-secondary/mask',
          'source_image_storage_path': 'user-1/identity-secondary/source.jpg',
          'created_at': '2026-05-13T03:30:00+00:00',
          'updated_at': '2026-05-13T04:30:00+00:00',
        },
      });

      expect(identity.id, 'identity-secondary');
      expect(identity.ownerUserId, 'user-1');
      expect(identity.handle, 'artist.alt');
      expect(identity.displayHandle, '@artist.alt');
      expect(identity.profileImageUrl, 'https://example.com/identity.jpg');
      expect(
        FollowListProfileModel.fromIdentity(
          identity,
          ownerUserId: identity.ownerUserId,
        ).profileImageUrl,
        'https://example.com/identity.jpg',
      );
      expect(identity.activeFixedMask?.identityId, identity.id);
      expect(identity.activeFixedMask?.maskId, 'mask-secondary');
      expect(identity.toRow().containsKey('identity_fixed_mask'), isFalse);
    });

    test('UserModel resolves the active identity mask independently', () {
      final user = UserModel.fromRow({
        'id': 'user-1',
        'username': 'owner',
        'display_name': 'Owner',
        'email': 'owner@example.com',
        'created_at': '2026-05-13T03:30:00+00:00',
        'active_identity_id': 'identity-secondary',
        'mask_identities': [
          _identityRow(
            identityId: 'identity-primary',
            handle: 'owner',
            role: 'primary',
            slotIndex: 0,
            maskId: 'mask-primary',
          ),
          _identityRow(
            identityId: 'identity-secondary',
            handle: 'owner.alt',
            role: 'secondary',
            slotIndex: 1,
            maskId: 'mask-secondary',
          ),
        ],
      });

      expect(user.activeIdentity?.id, 'identity-secondary');
      expect(user.activeHandle, '@owner.alt');
      expect(
        user.activeIdentity?.profileImageUrl,
        'https://example.com/identity-secondary.jpg',
      );
      expect(user.activeFixedMask?.identityId, 'identity-secondary');
      expect(user.activeFixedMask?.maskId, 'mask-secondary');
      expect(user.toRow().containsKey('active_identity_id'), isFalse);
      expect(user.toRow().containsKey('mask_identities'), isFalse);
    });

    test(
      'profile surfaces prefer active identity handles over display names',
      () {
        final profileScreen = File(
          'lib/screens/profile/profile_screen.dart',
        ).readAsStringSync();
        final identityProfileScreen = File(
          'lib/screens/profile/identity_profile_screen.dart',
        ).readAsStringSync();
        final feedScreen = File(
          'lib/screens/feed/feed_screen.dart',
        ).readAsStringSync();
        final postDetailScreen = File(
          'lib/screens/post_detail/post_detail_screen.dart',
        ).readAsStringSync();

        expect(profileScreen, contains('activeIdentity?.handle.trim()'));
        expect(profileScreen, contains('profileIdentity?.handle.trim()'));
        expect(profileScreen, contains('handle: profileHandle'));
        expect(
          profileScreen,
          isNot(
            contains(
              'user.displayName.isEmpty ? user.username : user.displayName',
            ),
          ),
        );
        expect(profileScreen, isNot(contains("'@\${user.username}'")));
        expect(identityProfileScreen, contains('ownerUserId'));
        expect(identityProfileScreen, contains('userId: ownerUserId'));
        expect(identityProfileScreen, contains('identityId: identityId'));
        expect(feedScreen, contains('ownerUserId: post.userId'));
        expect(postDetailScreen, contains('ownerUserId: _post.userId'));
        expect(
          identityProfileScreen,
          isNot(contains('data.identity?.displayName')),
        );
        expect(
          identityProfileScreen,
          isNot(contains('displayName: displayName')),
        );
      },
    );

    test('sub-account follows keep the identity target in list state', () {
      final profileScreen = File(
        'lib/screens/profile/profile_screen.dart',
      ).readAsStringSync();
      final userProvider = File(
        'lib/providers/user_provider.dart',
      ).readAsStringSync();
      final databaseService = File(
        'lib/services/database_service.dart',
      ).readAsStringSync();
      final followListScreen = File(
        'lib/screens/profile/follow_list_screen.dart',
      ).readAsStringSync();
      final notificationModel = File(
        'lib/models/notification_model.dart',
      ).readAsStringSync();
      final searchScreen = File(
        'lib/screens/search/search_screen.dart',
      ).readAsStringSync();

      expect(profileScreen, contains('targetIdentityId: widget.identityId'));
      expect(userProvider, contains('currentIdentityId'));
      expect(userProvider, contains('getFollowCounts'));
      expect(userProvider, contains('targetIdentityId: targetIdentityId'));
      expect(databaseService, contains("from('identity_follows')"));
      expect(databaseService, contains("'follower_identity_id'"));
      expect(databaseService, contains('follow_identity'));
      expect(databaseService, contains('searchProfiles'));
      expect(followListScreen, contains('targetIdentityId: user.identityId'));
      expect(notificationModel, contains('fromIdentityId'));
      expect(notificationModel, contains('userIdentityId'));
      expect(searchScreen, contains('IdentityProfileScreen'));
    });

    test('follow-list profile keys distinguish owner and identity targets', () {
      expect(
        buildFollowTargetKey(userId: 'owner-1', identityId: 'identity-2'),
        'owner-1::identity-2',
      );
      expect(buildFollowTargetKey(userId: 'owner-1'), 'owner-1');
    });

    test('edit profile updates active identity nickname and refreshes bio', () {
      final editProfileScreen = File(
        'lib/screens/profile/edit_profile_screen.dart',
      ).readAsStringSync();
      final profileScreen = File(
        'lib/screens/profile/profile_screen.dart',
      ).readAsStringSync();
      final authProvider = File(
        'lib/providers/auth_provider.dart',
      ).readAsStringSync();
      final authService = File(
        'lib/services/auth_service.dart',
      ).readAsStringSync();

      expect(editProfileScreen, contains("labelText: '닉네임'"));
      expect(editProfileScreen, contains('updateActiveIdentityHandle'));
      expect(editProfileScreen, isNot(contains('displayName: _nicknameCtrl')));
      expect(editProfileScreen, isNot(contains('displayName: _nameCtrl')));
      expect(editProfileScreen, contains('Navigator.pop(context, true)'));
      expect(profileScreen, contains('push<bool>'));
      expect(profileScreen, contains('refresh(showLoading: false)'));
      expect(authProvider, contains('Future<void> updateActiveIdentityHandle'));
      expect(authService, contains('updateIdentityHandle'));
      expect(authService, contains("'display_name': normalizedHandle"));
    });
  });

  group('sub-account identity policy scaffold', () {
    test(
      'core identities can carry independent handles and mask assets',
      () async {
        final createdAt = DateTime.utc(2026, 5, 13);
        final repository = InMemoryIdentityRepository(
          seed: [
            MaskIdentity(
              id: 'identity-primary',
              ownerUserId: 'user-1',
              role: IdentityRole.primary,
              slotIndex: 0,
              maskAssetId: 'mask-primary',
              handle: 'owner',
              createdAt: createdAt,
            ),
            MaskIdentity(
              id: 'identity-secondary',
              ownerUserId: 'user-1',
              role: IdentityRole.secondary,
              slotIndex: 1,
              maskAssetId: 'mask-secondary',
              handle: 'owner.alt',
              createdAt: createdAt,
            ),
          ],
        );

        final identities = await repository.listForUser('user-1');

        expect(identities.map((identity) => identity.handle), [
          'owner',
          'owner.alt',
        ]);
        expect(identities.map((identity) => identity.maskAssetId), [
          'mask-primary',
          'mask-secondary',
        ]);
      },
    );

    test('schema and auth service define global handle validity', () {
      final schema = File('supabase/schema.sql').readAsStringSync();
      final authService = File(
        'lib/services/auth_service.dart',
      ).readAsStringSync();

      expect(
        schema,
        contains('create table if not exists public.mask_identities'),
      );
      expect(schema, contains('handle text not null unique'));
      expect(schema, contains('mask_identities_handle_length'));
      expect(schema, contains('mask_identities_handle_lowercase'));
      expect(schema, contains('mask_identities_handle_format'));
      expect(
        schema,
        contains('create table if not exists public.identity_fixed_masks'),
      );
      expect(
        schema,
        contains(
          'identity_id uuid primary key references public.mask_identities',
        ),
      );
      expect(
        schema,
        contains('create table if not exists public.active_mask_identities'),
      );
      expect(
        schema,
        contains('create table if not exists public.identity_follows'),
      );
      expect(schema, contains('follower_identity_id uuid'));
      expect(schema, contains('user_identity_id uuid'));
      expect(schema, contains('author_identity_id uuid'));
      expect(schema, contains('follow_identity'));
      expect(authService, contains('normalizeIdentityHandle'));
      expect(authService, contains("replaceFirst(RegExp(r'^@+')"));
      expect(authService, contains('toLowerCase()'));
      expect(
        authService,
        contains("RegExp(r'^[a-z0-9_][a-z0-9._]*[a-z0-9_]\$')"),
      );
      expect(authService, contains('_isDuplicateIdentityHandle'));
      expect(authService, contains('mask_identities_handle_key'));
      expect(authService, contains('이미 사용 중인 이름입니다'));
    });

    test(
      'settings screen wires destructive account deletion through edge function',
      () {
        final profile = File(
          'lib/screens/profile/profile_screen.dart',
        ).readAsStringSync();
        final settings = File(
          'lib/screens/profile/settings_screen.dart',
        ).readAsStringSync();
        final authProvider = File(
          'lib/providers/auth_provider.dart',
        ).readAsStringSync();
        final authService = File(
          'lib/services/auth_service.dart',
        ).readAsStringSync();
        final deleteFunction = File(
          'supabase/functions/delete-account/index.ts',
        ).readAsStringSync();
        final functionConfig = File('supabase/config.toml').readAsStringSync();

        expect(profile, contains('settings_screen.dart'));
        expect(profile, contains('SettingsScreen'));
        expect(settings, contains('현재 부계정 삭제'));
        expect(settings, contains('본계정과 모든 부계정, 게시물, 댓글, 마스크가 삭제됩니다.'));
        expect(authProvider, contains('deleteActiveSecondaryIdentity'));
        expect(authProvider, contains('deleteCurrentAccount'));
        expect(authService, contains('delete-account'));
        expect(authService, contains('DELETE_IDENTITY'));
        expect(authService, contains('DELETE_ACCOUNT'));
        expect(deleteFunction, contains('delete_identity'));
        expect(deleteFunction, contains('delete_current_user'));
        expect(deleteFunction, contains('deleteUserRows'));
        expect(deleteFunction, contains('profiles?id=eq.'));
        expect(deleteFunction, contains('delete-account-cleanup-v2'));
        expect(deleteFunction, contains('should_soft_delete'));
        expect(deleteFunction, contains('comments?post_id=eq.'));
        expect(deleteFunction, contains('identity.slot_index === 0'));
        expect(deleteFunction, contains('auth/v1/admin/users'));
        expect(deleteFunction, contains('removeUserFromPostLikes'));
        expect(functionConfig, contains('[functions.delete-account]'));
        expect(functionConfig, contains('verify_jwt = true'));
      },
    );
  });
}

Map<String, dynamic> _identityRow({
  required String identityId,
  required String handle,
  required String role,
  required int slotIndex,
  required String maskId,
}) {
  return {
    'identity_id': identityId,
    'owner_user_id': 'user-1',
    'handle': handle,
    'display_name': handle,
    'profile_image_url': 'https://example.com/$identityId.jpg',
    'role': role,
    'slot_index': slotIndex,
    'created_at': '2026-05-13T03:30:00+00:00',
    'updated_at': '2026-05-13T04:30:00+00:00',
    'identity_fixed_mask': {
      'owner_user_id': 'user-1',
      'identity_id': identityId,
      'mask_id': maskId,
      'name': '$handle Mask',
      'bundle_storage_prefix': 'user-1/$identityId/$maskId',
      'source_image_storage_path': 'user-1/$identityId/source.jpg',
      'created_at': '2026-05-13T03:30:00+00:00',
      'updated_at': '2026-05-13T04:30:00+00:00',
    },
  };
}
