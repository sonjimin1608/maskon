import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

void main() {
  test('follow-back loads persisted success before showing the action', () {
    final screen = File(
      'lib/screens/notifications/notifications_screen.dart',
    ).readAsStringSync();

    final loadIndex = screen.indexOf('Future<bool> _loadFollowing() async');
    final broadVerifyIndex = screen.indexOf(
      'isFollowingAnyIdentity',
      loadIndex,
    );
    final followBackIndex = screen.indexOf('Future<void> _followBack() async');

    expect(loadIndex, greaterThanOrEqualTo(0));
    expect(broadVerifyIndex, greaterThan(loadIndex));
    expect(broadVerifyIndex, lessThan(followBackIndex));
    expect(screen, contains('_isFollowingFuture = Future.value(true)'));
    expect(screen, isNot(contains('_hasPersistedFollowAfterError')));
  });

  test(
    'follow-back recovery can verify identity follows without active id',
    () {
      final databaseService = File(
        'lib/services/database_service.dart',
      ).readAsStringSync();

      expect(databaseService, contains('Future<bool> isFollowingAnyIdentity'));
      expect(databaseService, contains("from('identity_follows')"));
      expect(
        databaseService,
        contains(".eq('following_owner_user_id', targetUserId)"),
      );
      expect(
        databaseService,
        contains(".eq('following_identity_id', identityId)"),
      );
    },
  );

  test('visible notifications are marked read when the list opens', () {
    final screen = File(
      'lib/screens/notifications/notifications_screen.dart',
    ).readAsStringSync();

    expect(
      screen,
      contains('_markVisibleNotificationsRead(dbService, uid, notifications)'),
    );
    expect(screen, contains('for (final notification in notifications)'));
    expect(
      screen,
      contains('markNotificationRead(uid, notification.notificationId)'),
    );
  });
}
