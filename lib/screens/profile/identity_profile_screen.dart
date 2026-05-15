import 'package:flutter/material.dart';

import 'profile_screen.dart';

class IdentityProfileScreen extends StatelessWidget {
  const IdentityProfileScreen({
    super.key,
    required this.identityId,
    required this.ownerUserId,
    required this.fallbackHandle,
  });

  final String identityId;
  final String ownerUserId;
  final String fallbackHandle;

  @override
  Widget build(BuildContext context) {
    return ProfileScreen(
      userId: ownerUserId,
      identityId: identityId,
      fallbackHandle: fallbackHandle,
    );
  }
}
