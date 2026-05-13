import 'package:flutter_test/flutter_test.dart';
import 'package:maskon/models/post_model.dart';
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
}
