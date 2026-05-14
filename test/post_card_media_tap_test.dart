import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:maskon/models/post_model.dart';
import 'package:maskon/widgets/post_card.dart';
import 'package:maskon/widgets/post_media_view.dart';

void main() {
  setUpAll(() {
    GoogleFonts.config.allowRuntimeFetching = false;
  });

  testWidgets('tapping post media opens the comment detail callback', (
    tester,
  ) async {
    var commentTaps = 0;
    var likeTaps = 0;

    await tester.pumpWidget(
      _buildPostCard(onComment: () => commentTaps++, onLike: () => likeTaps++),
    );

    await tester.tap(find.byType(PostMediaView));
    await tester.pump(kDoubleTapTimeout);

    expect(commentTaps, 1);
    expect(likeTaps, 0);
  });

  testWidgets('double tapping post media keeps the like shortcut', (
    tester,
  ) async {
    var commentTaps = 0;
    var likeTaps = 0;

    await tester.pumpWidget(
      _buildPostCard(onComment: () => commentTaps++, onLike: () => likeTaps++),
    );

    final mediaCenter = tester.getCenter(find.byType(PostMediaView));
    await tester.tapAt(mediaCenter);
    await tester.pump(const Duration(milliseconds: 50));
    await tester.tapAt(mediaCenter);
    await tester.pump(kDoubleTapTimeout);

    expect(likeTaps, 1);
    expect(commentTaps, 0);
  });

  testWidgets('shows author handle before legacy username', (tester) async {
    await tester.pumpWidget(
      _buildPostCard(
        post: _post(authorHandle: '@mask_shadow'),
        onComment: () {},
        onLike: () {},
      ),
    );

    expect(find.text('@mask_shadow'), findsWidgets);
    expect(find.text('author'), findsNothing);
  });

  testWidgets('falls back to username when author handle is absent', (
    tester,
  ) async {
    await tester.pumpWidget(_buildPostCard(onComment: () {}, onLike: () {}));

    expect(find.text('author'), findsWidgets);
  });

  testWidgets('tapping caption author opens the profile callback', (
    tester,
  ) async {
    var profileTaps = 0;

    await tester.pumpWidget(
      _buildPostCard(
        onComment: () {},
        onLike: () {},
        onProfileTap: () => profileTaps++,
      ),
    );

    await tester.tap(find.text('author').last);

    expect(profileTaps, 1);
  });
}

Widget _buildPostCard({
  required VoidCallback onComment,
  required VoidCallback onLike,
  VoidCallback? onProfileTap,
  PostModel? post,
}) {
  return MaterialApp(
    home: Scaffold(
      body: SingleChildScrollView(
        child: SizedBox(
          width: 360,
          child: PostCard(
            post: post ?? _post(),
            currentUserId: 'current-user',
            onLike: onLike,
            onComment: onComment,
            onProfileTap: onProfileTap ?? () {},
          ),
        ),
      ),
    ),
  );
}

PostModel _post({String authorHandle = ''}) {
  return PostModel(
    postId: 'post-1',
    userId: 'author-1',
    username: 'author',
    authorHandle: authorHandle,
    imageUrl: 'https://example.com/post.mp4',
    mediaType: PostMediaType.video,
    caption: 'caption',
    createdAt: DateTime.utc(2026, 5, 13),
  );
}
