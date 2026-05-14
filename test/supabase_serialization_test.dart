import 'package:flutter_test/flutter_test.dart';
import 'package:maskon/models/post_model.dart';
import 'package:maskon/models/user_model.dart';
import 'package:maskon/services/supabase_serialization.dart';

void main() {
  group('parseSupabaseDateTime', () {
    test('keeps UTC Supabase timestamp as UTC DateTime', () {
      final parsed = parseSupabaseDateTime('2026-05-13T03:30:00+00:00');

      expect(parsed.isUtc, isTrue);
      expect(parsed.isAtSameMomentAs(DateTime.utc(2026, 5, 13, 3, 30)), isTrue);
    });

    test('treats timezone-less Supabase timestamp as UTC', () {
      final withZone = parseSupabaseDateTime('2026-05-13T03:30:00+00:00');
      final withoutZone = parseSupabaseDateTime('2026-05-13T03:30:00');

      expect(withoutZone.isUtc, isTrue);
      expect(withoutZone.isAtSameMomentAs(withZone), isTrue);
    });

    test('accepts PostgreSQL UTC offset without minutes', () {
      final parsed = parseSupabaseDateTime('2026-05-13T03:30:00+00');

      expect(parsed.isAtSameMomentAs(DateTime.utc(2026, 5, 13, 3, 30)), isTrue);
    });
  });

  test('PostModel serializes createdAt as UTC ISO string', () {
    final post = PostModel(
      postId: 'post-1',
      userId: 'user-1',
      username: 'tester',
      imageUrl: 'https://example.com/post.jpg',
      createdAt: DateTime(2026, 5, 13, 12, 30),
    );

    expect(post.toRow()['created_at'], endsWith('Z'));
  });

  group('active fixed mask serialization', () {
    test('ActiveFixedMask parses and serializes Supabase row', () {
      final mask = ActiveFixedMask.fromRow({
        'user_id': 'user-1',
        'identity_id': 'identity-1',
        'mask_id': 'mask-1',
        'name': '가입 마스크',
        'bundle_storage_prefix': 'user-1/mask-1',
        'source_image_storage_path': 'user-1/mask-1/source.jpg',
        'created_at': '2026-05-13T03:30:00+00:00',
        'updated_at': '2026-05-13T04:30:00+00:00',
      });

      expect(mask.userId, 'user-1');
      expect(mask.identityId, 'identity-1');
      expect(mask.maskId, 'mask-1');
      expect(mask.bundleStoragePrefix, 'user-1/mask-1');
      expect(mask.sourceImageStoragePath, 'user-1/mask-1/source.jpg');
      expect(mask.createdAt.isUtc, isTrue);
      expect(mask.updatedAt.isUtc, isTrue);
      expect(mask.toRow()['identity_id'], 'identity-1');
      expect(mask.toRow()['bundle_storage_prefix'], 'user-1/mask-1');
    });

    test(
      'UserModel parses active mask without serializing it to profiles row',
      () {
        final user = UserModel.fromRow({
          'id': 'user-1',
          'username': 'tester',
          'display_name': 'Tester',
          'email': 'tester@example.com',
          'created_at': '2026-05-13T03:30:00+00:00',
          'active_fixed_mask': {
            'user_id': 'user-1',
            'identity_id': 'identity-1',
            'mask_id': 'mask-1',
            'name': '가입 마스크',
            'bundle_storage_prefix': 'user-1/mask-1',
            'source_image_storage_path': '',
            'created_at': '2026-05-13T03:30:00+00:00',
            'updated_at': '2026-05-13T03:30:00+00:00',
          },
        });

        expect(user.hasActiveMask, isTrue);
        expect(user.activeFixedMask?.maskId, 'mask-1');
        expect(user.activeFixedMask?.identityId, 'identity-1');
        expect(user.toRow().containsKey('active_fixed_mask'), isFalse);
        expect(user.toRow().containsKey('identity_id'), isFalse);
        expect(user.toRow().containsKey('bundle_storage_prefix'), isFalse);
      },
    );
  });
}
