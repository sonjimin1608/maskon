import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:maskon/models/comment_model.dart';
import 'package:maskon/widgets/comment_tile.dart';

void main() {
  testWidgets('tapping comment username opens the profile callback', (
    tester,
  ) async {
    var profileTaps = 0;

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: CommentTile(
            comment: _comment(),
            onProfileTap: () => profileTaps++,
          ),
        ),
      ),
    );

    await tester.tap(find.text('commenter'));

    expect(profileTaps, 1);
  });
}

CommentModel _comment() {
  return CommentModel(
    commentId: 'comment-1',
    userId: 'user-1',
    username: 'commenter',
    text: 'hello',
    createdAt: DateTime.utc(2026, 5, 15),
  );
}
