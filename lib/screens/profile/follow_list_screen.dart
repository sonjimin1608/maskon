import 'dart:async';

import 'package:cached_network_image/cached_network_image.dart';
import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:provider/provider.dart';

import '../../config/theme.dart';
import '../../models/follow_list_profile_model.dart';
import '../../providers/user_provider.dart';

class FollowListScreen extends StatefulWidget {
  const FollowListScreen({
    super.key,
    required this.type,
    required this.profileUserId,
    required this.currentUserId,
  });

  final FollowListType type;
  final String profileUserId;
  final String currentUserId;

  @override
  State<FollowListScreen> createState() => _FollowListScreenState();
}

class _FollowListScreenState extends State<FollowListScreen> {
  String get _title => widget.type == FollowListType.followers ? '팔로워' : '팔로잉';

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      unawaited(_loadFollowList());
    });
  }

  Future<void> _loadFollowList() async {
    try {
      await context.read<UserProvider>().loadFollowList(widget.type);
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(SnackBar(content: Text('목록을 불러오지 못했습니다: $e')));
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppTheme.shell,
      appBar: AppBar(
        backgroundColor: AppTheme.shell,
        elevation: 0,
        scrolledUnderElevation: 0,
        title: Text(
          _title,
          style: GoogleFonts.notoSansKr(
            color: AppTheme.textOnLight,
            fontSize: 18,
            fontWeight: FontWeight.w700,
          ),
        ),
        iconTheme: const IconThemeData(color: AppTheme.textOnLight),
      ),
      body: SafeArea(
        bottom: false,
        child: Consumer<UserProvider>(
          builder: (context, provider, _) {
            final users = widget.type == FollowListType.followers
                ? provider.followerUsers
                : provider.followingUsers;

            return Column(
              children: [
                if (provider.isFollowListLoading && users.isNotEmpty)
                  const LinearProgressIndicator(
                    minHeight: 2,
                    color: AppTheme.pink,
                    backgroundColor: AppTheme.surface,
                  ),
                Expanded(
                  child: RefreshIndicator(
                    color: AppTheme.pink,
                    onRefresh: _loadFollowList,
                    child: _FollowListBody(
                      users: users,
                      isLoading: provider.isFollowListLoading,
                      currentUserId: widget.currentUserId,
                    ),
                  ),
                ),
              ],
            );
          },
        ),
      ),
    );
  }
}

class _FollowListBody extends StatelessWidget {
  const _FollowListBody({
    required this.users,
    required this.isLoading,
    required this.currentUserId,
  });

  final List<FollowListProfileModel> users;
  final bool isLoading;
  final String currentUserId;

  @override
  Widget build(BuildContext context) {
    final provider = context.watch<UserProvider>();

    if (isLoading && users.isEmpty) {
      return const Center(child: CircularProgressIndicator());
    }

    if (users.isEmpty) {
      return ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: [
          const SizedBox(height: 220),
          Center(
            child: Text(
              '표시할 사용자가 없습니다',
              style: GoogleFonts.notoSansKr(
                color: AppTheme.textOnLightMut,
                fontSize: 14,
              ),
            ),
          ),
        ],
      );
    }

    return ListView.separated(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.fromLTRB(18, 12, 18, 140),
      itemCount: users.length,
      separatorBuilder: (context, index) => const SizedBox(height: 8),
      itemBuilder: (context, index) {
        final user = users[index];
        final showAction =
            currentUserId.isNotEmpty && user.userId != currentUserId;
        final isFollowing = provider.isFollowingFromCurrentUser(
          user.userId,
          targetIdentityId: user.identityId,
        );

        return _FollowUserTile(
          user: user,
          showAction: showAction,
          isFollowing: isFollowing,
          busy: provider.isFollowListUserBusy(
            user.userId,
            targetIdentityId: user.identityId,
          ),
          onToggleFollow: () async {
            try {
              await provider.toggleFollowFromList(
                currentUserId,
                user.userId,
                user.identityId,
              );
            } catch (e) {
              if (!context.mounted) return;
              ScaffoldMessenger.of(
                context,
              ).showSnackBar(SnackBar(content: Text('팔로우 상태를 바꾸지 못했습니다: $e')));
            }
          },
        );
      },
    );
  }
}

class _FollowUserTile extends StatelessWidget {
  const _FollowUserTile({
    required this.user,
    required this.showAction,
    required this.isFollowing,
    required this.busy,
    required this.onToggleFollow,
  });

  final FollowListProfileModel user;
  final bool showAction;
  final bool isFollowing;
  final bool busy;
  final VoidCallback onToggleFollow;

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: BoxDecoration(
        color: AppTheme.cardBg,
        borderRadius: BorderRadius.circular(18),
        border: Border.all(color: AppTheme.surfaceEdge),
      ),
      child: ListTile(
        contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 6),
        leading: CircleAvatar(
          radius: 22,
          backgroundColor: AppTheme.cardBgDeep,
          backgroundImage: user.profileImageUrl.isEmpty
              ? null
              : CachedNetworkImageProvider(user.profileImageUrl),
          child: user.profileImageUrl.isEmpty
              ? const Icon(Icons.person, color: AppTheme.textOnCardMut)
              : null,
        ),
        title: Text(
          user.displayName.isEmpty ? user.username : user.displayName,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: GoogleFonts.notoSansKr(
            color: AppTheme.textOnCard,
            fontWeight: FontWeight.w700,
          ),
        ),
        subtitle: Text(
          '@${user.username}',
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: GoogleFonts.notoSansKr(color: AppTheme.textOnCardMut),
        ),
        trailing: showAction
            ? _FollowListActionButton(
                isFollowing: isFollowing,
                busy: busy,
                onTap: onToggleFollow,
              )
            : null,
      ),
    );
  }
}

class _FollowListActionButton extends StatelessWidget {
  const _FollowListActionButton({
    required this.isFollowing,
    required this.busy,
    required this.onTap,
  });

  final bool isFollowing;
  final bool busy;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    if (isFollowing) {
      return OutlinedButton(
        onPressed: busy ? null : onTap,
        child: busy
            ? const SizedBox(
                width: 16,
                height: 16,
                child: CircularProgressIndicator(strokeWidth: 2),
              )
            : const Text('팔로우 취소'),
      );
    }

    return SizedBox(
      height: 36,
      child: DecoratedBox(
        decoration: BoxDecoration(
          gradient: AppTheme.storyGradient,
          borderRadius: BorderRadius.circular(18),
        ),
        child: ElevatedButton(
          onPressed: busy ? null : onTap,
          style: ElevatedButton.styleFrom(
            backgroundColor: Colors.transparent,
            disabledBackgroundColor: Colors.transparent,
            shadowColor: Colors.transparent,
            elevation: 0,
            padding: const EdgeInsets.symmetric(horizontal: 14),
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(18),
            ),
          ),
          child: busy
              ? const SizedBox(
                  width: 16,
                  height: 16,
                  child: CircularProgressIndicator(
                    strokeWidth: 2,
                    color: Colors.white,
                  ),
                )
              : const Text(
                  '팔로우',
                  style: TextStyle(
                    color: Colors.white,
                    fontWeight: FontWeight.w700,
                  ),
                ),
        ),
      ),
    );
  }
}
