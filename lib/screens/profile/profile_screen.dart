import 'dart:async';

import 'package:cached_network_image/cached_network_image.dart';
import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:provider/provider.dart';

import '../../config/theme.dart';
import '../../models/post_model.dart';
import '../../models/user_model.dart';
import '../../providers/auth_provider.dart';
import '../../providers/user_provider.dart';
import '../../widgets/shimmer_loading.dart';
import '../post_detail/post_detail_screen.dart';
import 'edit_profile_screen.dart';

class ProfileScreen extends StatefulWidget {
  final String userId;

  const ProfileScreen({super.key, required this.userId});

  @override
  State<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends State<ProfileScreen> {
  final _userProvider = UserProvider();

  @override
  void initState() {
    super.initState();
    final uid = context.read<AuthProvider>().currentUserId ?? '';
    _userProvider.loadUserProfile(widget.userId, uid);
  }

  @override
  void dispose() {
    _userProvider.dispose();
    super.dispose();
  }

  bool get _isOwnProfile =>
      widget.userId == context.read<AuthProvider>().currentUserId;

  @override
  Widget build(BuildContext context) {
    return ChangeNotifierProvider.value(
      value: _userProvider,
      child: Scaffold(
        backgroundColor: AppTheme.shell,
        body: SafeArea(
          bottom: false,
          child: Consumer<UserProvider>(
            builder: (context, provider, _) {
              if (provider.isLoading && provider.profileUser == null) {
                return const ProfileShimmer();
              }
              final user = provider.profileUser;
              if (user == null) {
                return RefreshIndicator(
                  color: AppTheme.pink,
                  onRefresh: () => provider.refresh(),
                  child: ListView(
                    physics: const AlwaysScrollableScrollPhysics(),
                    children: const [
                      SizedBox(height: 240),
                      Center(child: Text('사용자를 찾을 수 없습니다')),
                    ],
                  ),
                );
              }
              final currentUserId = context.watch<AuthProvider>().currentUserId;
              final isOwnProfile = widget.userId == currentUserId;

              return RefreshIndicator(
                color: AppTheme.pink,
                onRefresh: () => provider.refresh(),
                child: CustomScrollView(
                  physics: const BouncingScrollPhysics(),
                  slivers: [
                    SliverToBoxAdapter(
                      child: _ProfileTopBar(
                        handle: user.username,
                        showMenu: _isOwnProfile,
                        onMenu: () => _showSettings(context),
                      ),
                    ),
                    SliverToBoxAdapter(child: _ProfileHero(user: user)),
                    SliverToBoxAdapter(
                      child: _StatsRow(
                        posts: user.postCount,
                        followers: user.followers,
                        following: user.following,
                        onFollowersTap: () => _showFollowList(
                          context,
                          provider,
                          FollowListType.followers,
                          currentUserId ?? '',
                        ),
                        onFollowingTap: () => _showFollowList(
                          context,
                          provider,
                          FollowListType.following,
                          currentUserId ?? '',
                        ),
                      ),
                    ),
                    if (user.bio.isNotEmpty)
                      SliverToBoxAdapter(
                        child: Padding(
                          padding: const EdgeInsets.fromLTRB(22, 16, 22, 0),
                          child: Text(
                            user.bio,
                            style: GoogleFonts.notoSansKr(
                              color: AppTheme.textOnLightSoft,
                              fontSize: 13.5,
                              height: 1.4,
                            ),
                          ),
                        ),
                      ),
                    SliverToBoxAdapter(
                      child: Padding(
                        padding: const EdgeInsets.fromLTRB(18, 18, 18, 0),
                        child: isOwnProfile
                            ? _OwnActions(
                                onEdit: () => Navigator.of(context).push(
                                  MaterialPageRoute(
                                    builder: (_) => const EditProfileScreen(),
                                  ),
                                ),
                              )
                            : _FollowAction(
                                isFollowing: provider.isFollowing,
                                busy: provider.isFollowBusy,
                                onTap: () => _toggleFollow(provider),
                              ),
                      ),
                    ),
                    SliverPadding(
                      padding: const EdgeInsets.fromLTRB(14, 24, 14, 0),
                      sliver: provider.userPosts.isEmpty
                          ? SliverToBoxAdapter(
                              child: Padding(
                                padding: const EdgeInsets.only(top: 60),
                                child: Center(
                                  child: Column(
                                    children: [
                                      const Icon(
                                        Icons.photo_library_outlined,
                                        size: 60,
                                        color: AppTheme.textOnLightMut,
                                      ),
                                      const SizedBox(height: 12),
                                      Text(
                                        '아직 게시물이 없습니다',
                                        style: GoogleFonts.notoSansKr(
                                          color: AppTheme.textOnLightMut,
                                          fontSize: 14,
                                        ),
                                      ),
                                    ],
                                  ),
                                ),
                              ),
                            )
                          : SliverGrid(
                              gridDelegate:
                                  const SliverGridDelegateWithFixedCrossAxisCount(
                                    crossAxisCount: 3,
                                    crossAxisSpacing: 4,
                                    mainAxisSpacing: 4,
                                    childAspectRatio: 1,
                                  ),
                              delegate: SliverChildBuilderDelegate((
                                context,
                                i,
                              ) {
                                final post = provider.userPosts[i];
                                return GestureDetector(
                                  onTap: () => Navigator.push(
                                    context,
                                    MaterialPageRoute(
                                      builder: (_) =>
                                          PostDetailScreen(post: post),
                                    ),
                                  ),
                                  child: ClipRRect(
                                    borderRadius: BorderRadius.circular(8),
                                    child: _ProfilePostThumbnail(post: post),
                                  ),
                                );
                              }, childCount: provider.userPosts.length),
                            ),
                    ),
                    const SliverPadding(padding: EdgeInsets.only(bottom: 140)),
                  ],
                ),
              );
            },
          ),
        ),
      ),
    );
  }

  Future<void> _toggleFollow(UserProvider provider) async {
    final currentUserId = context.read<AuthProvider>().currentUserId;
    if (currentUserId == null || currentUserId.isEmpty) {
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(const SnackBar(content: Text('로그인 후 팔로우할 수 있습니다')));
      return;
    }
    try {
      await provider.toggleFollow(currentUserId, widget.userId);
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(SnackBar(content: Text('팔로우 상태를 바꾸지 못했습니다: $e')));
    }
  }

  void _showFollowList(
    BuildContext context,
    UserProvider provider,
    FollowListType type,
    String currentUserId,
  ) {
    final messenger = ScaffoldMessenger.of(context);
    unawaited(
      provider.loadFollowList(type).catchError((Object e) {
        if (!mounted) return;
        messenger.showSnackBar(SnackBar(content: Text('목록을 불러오지 못했습니다: $e')));
      }),
    );
    showModalBottomSheet(
      context: context,
      backgroundColor: AppTheme.cardBg,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(28)),
      ),
      builder: (_) => ChangeNotifierProvider.value(
        value: provider,
        child: _FollowListSheet(
          type: type,
          profileUserId: widget.userId,
          currentUserId: currentUserId,
        ),
      ),
    );
  }

  void _showSettings(BuildContext context) {
    showModalBottomSheet(
      context: context,
      useRootNavigator: true,
      backgroundColor: AppTheme.cardBg,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(28)),
      ),
      builder: (_) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 40,
              height: 4,
              margin: const EdgeInsets.symmetric(vertical: 12),
              decoration: BoxDecoration(
                color: AppTheme.textOnLightMut,
                borderRadius: BorderRadius.circular(2),
              ),
            ),
            ListTile(
              leading: const Icon(Icons.settings_outlined),
              title: const Text('설정'),
              onTap: () => Navigator.pop(context),
            ),
            ListTile(
              leading: const Icon(Icons.logout, color: AppTheme.pink),
              title: Text(
                '로그아웃',
                style: GoogleFonts.notoSansKr(color: AppTheme.pink),
              ),
              onTap: () {
                Navigator.pop(context);
                context.read<AuthProvider>().signOut();
              },
            ),
          ],
        ),
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────
// Top bar — handle on left, menu on right
// ─────────────────────────────────────────────────────────────
class _ProfileTopBar extends StatelessWidget {
  const _ProfileTopBar({
    required this.handle,
    required this.showMenu,
    required this.onMenu,
  });
  final String handle;
  final bool showMenu;
  final VoidCallback onMenu;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(22, 14, 22, 14),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: [
          Text(
            handle,
            style: GoogleFonts.spaceGrotesk(
              color: AppTheme.textOnLight,
              fontSize: 22,
              fontWeight: FontWeight.w700,
              letterSpacing: -0.6,
              height: 1,
            ),
          ),
          if (showMenu)
            GestureDetector(
              onTap: onMenu,
              child: Container(
                width: 38,
                height: 38,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: AppTheme.surface,
                  border: Border.all(color: AppTheme.surfaceEdge),
                ),
                child: const Icon(Icons.menu, size: 18),
              ),
            ),
        ],
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────
// Hero card — gradient avatar ring, name + handle, mask button
// ─────────────────────────────────────────────────────────────
class _ProfileHero extends StatelessWidget {
  const _ProfileHero({required this.user});
  final UserModel user;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 18),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 22),
        decoration: BoxDecoration(
          color: AppTheme.cardBg,
          borderRadius: BorderRadius.circular(24),
          border: Border.all(color: AppTheme.surfaceEdge),
          boxShadow: [
            BoxShadow(
              color: const Color(0xFF1F1238).withValues(alpha: 0.22),
              blurRadius: 36,
              offset: const Offset(0, 14),
              spreadRadius: -18,
            ),
          ],
        ),
        child: Row(
          children: [
            _AvatarRing(imageUrl: user.profileImageUrl),
            const SizedBox(width: 16),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    user.displayName.isEmpty ? user.username : user.displayName,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: GoogleFonts.notoSansKr(
                      color: AppTheme.textOnCard,
                      fontSize: 20,
                      fontWeight: FontWeight.w700,
                      letterSpacing: -0.4,
                      height: 1.15,
                    ),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    '@${user.username}',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: GoogleFonts.notoSansKr(
                      color: AppTheme.textOnCardMut,
                      fontSize: 13.5,
                      fontWeight: FontWeight.w500,
                      letterSpacing: -0.1,
                      height: 1.15,
                    ),
                  ),
                ],
              ),
            ),
            Container(
              width: 52,
              height: 52,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                gradient: const LinearGradient(
                  colors: [AppTheme.pink, Color(0xFFB85CFF), AppTheme.cyan],
                  begin: Alignment.topLeft,
                  end: Alignment.bottomRight,
                ),
                border: Border.all(
                  color: Colors.white.withValues(alpha: 0.55),
                  width: 2,
                ),
                boxShadow: const [
                  BoxShadow(color: AppTheme.glowPink, blurRadius: 16),
                ],
              ),
              child: const Icon(
                Icons.theater_comedy,
                color: Colors.white,
                size: 26,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _AvatarRing extends StatelessWidget {
  const _AvatarRing({required this.imageUrl});
  final String imageUrl;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: 80,
      height: 80,
      padding: const EdgeInsets.all(3),
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        gradient: const SweepGradient(
          startAngle: _kAvatarRingStart,
          colors: [
            AppTheme.cyan,
            AppTheme.pink,
            AppTheme.violet,
            AppTheme.cyan,
          ],
        ),
        boxShadow: const [
          BoxShadow(color: AppTheme.glowPink, blurRadius: 16, spreadRadius: -6),
        ],
      ),
      child: Container(
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          color: AppTheme.cardBgDeep,
          border: Border.all(color: AppTheme.cardBg, width: 2),
        ),
        clipBehavior: Clip.antiAlias,
        child: imageUrl.isEmpty
            ? const Center(
                child: Icon(
                  Icons.person,
                  color: AppTheme.textOnCardMut,
                  size: 36,
                ),
              )
            : CachedNetworkImage(
                imageUrl: imageUrl,
                fit: BoxFit.cover,
                errorWidget: (ctx, url, err) => const Center(
                  child: Icon(
                    Icons.person,
                    color: AppTheme.textOnCardMut,
                    size: 36,
                  ),
                ),
              ),
      ),
    );
  }
}

// ~200° (mock conic start) expressed in radians.
const double _kAvatarRingStart = 3.49066;

class _FollowListSheet extends StatelessWidget {
  const _FollowListSheet({
    required this.type,
    required this.profileUserId,
    required this.currentUserId,
  });

  final FollowListType type;
  final String profileUserId;
  final String currentUserId;

  @override
  Widget build(BuildContext context) {
    final title = type == FollowListType.followers ? '팔로워' : '팔로잉';

    return SafeArea(
      child: Consumer<UserProvider>(
        builder: (context, provider, _) {
          final users = type == FollowListType.followers
              ? provider.followerUsers
              : provider.followingUsers;

          return SizedBox(
            height: 420,
            child: Column(
              children: [
                Container(
                  width: 40,
                  height: 4,
                  margin: const EdgeInsets.symmetric(vertical: 12),
                  decoration: BoxDecoration(
                    color: AppTheme.textOnLightMut,
                    borderRadius: BorderRadius.circular(2),
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(20, 0, 20, 12),
                  child: Row(
                    children: [
                      Text(
                        title,
                        style: GoogleFonts.notoSansKr(
                          color: AppTheme.textOnCard,
                          fontSize: 18,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      const Spacer(),
                      IconButton(
                        icon: const Icon(Icons.close),
                        onPressed: () => Navigator.pop(context),
                      ),
                    ],
                  ),
                ),
                Expanded(
                  child: provider.isFollowListLoading && users.isEmpty
                      ? const Center(child: CircularProgressIndicator())
                      : users.isEmpty
                      ? Center(
                          child: Text(
                            '표시할 사용자가 없습니다',
                            style: GoogleFonts.notoSansKr(
                              color: AppTheme.textOnCardMut,
                              fontSize: 14,
                            ),
                          ),
                        )
                      : ListView.separated(
                          padding: const EdgeInsets.fromLTRB(18, 0, 18, 24),
                          itemCount: users.length,
                          separatorBuilder: (context, index) =>
                              const SizedBox(height: 8),
                          itemBuilder: (context, index) {
                            final user = users[index];
                            final showUnfollow =
                                type == FollowListType.following &&
                                profileUserId == currentUserId &&
                                user.uid != currentUserId;
                            return _FollowUserTile(
                              user: user,
                              showUnfollow: showUnfollow,
                              busy: provider.isFollowListUserBusy(user.uid),
                              onUnfollow: () async {
                                try {
                                  await provider.unfollowFromList(
                                    currentUserId,
                                    user.uid,
                                  );
                                } catch (e) {
                                  if (!context.mounted) return;
                                  ScaffoldMessenger.of(context).showSnackBar(
                                    SnackBar(
                                      content: Text('팔로우를 취소하지 못했습니다: $e'),
                                    ),
                                  );
                                }
                              },
                            );
                          },
                        ),
                ),
              ],
            ),
          );
        },
      ),
    );
  }
}

class _ProfilePostThumbnail extends StatelessWidget {
  const _ProfilePostThumbnail({required this.post});

  final PostModel post;

  @override
  Widget build(BuildContext context) {
    if (post.isVideo) {
      return Container(
        color: AppTheme.cardBgDeep,
        child: const Center(
          child: Icon(Icons.play_circle_fill, color: Colors.white, size: 34),
        ),
      );
    }

    return Container(
      color: AppTheme.cardBg,
      child: CachedNetworkImage(
        imageUrl: post.imageUrl,
        fit: BoxFit.cover,
        placeholder: (ctx, url) => Container(color: AppTheme.cardBg),
        errorWidget: (ctx, url, err) => Container(
          color: AppTheme.cardBgDeep,
          child: const Icon(Icons.broken_image, color: AppTheme.textOnCardMut),
        ),
      ),
    );
  }
}

class _FollowUserTile extends StatelessWidget {
  const _FollowUserTile({
    required this.user,
    required this.showUnfollow,
    required this.busy,
    required this.onUnfollow,
  });

  final UserModel user;
  final bool showUnfollow;
  final bool busy;
  final VoidCallback onUnfollow;

  @override
  Widget build(BuildContext context) {
    return ListTile(
      contentPadding: const EdgeInsets.symmetric(horizontal: 6),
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
      trailing: showUnfollow
          ? OutlinedButton(
              onPressed: busy ? null : onUnfollow,
              child: busy
                  ? const SizedBox(
                      width: 16,
                      height: 16,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Text('팔로우 취소'),
            )
          : null,
    );
  }
}

// ─────────────────────────────────────────────────────────────
// Stats row
// ─────────────────────────────────────────────────────────────
class _StatsRow extends StatelessWidget {
  const _StatsRow({
    required this.posts,
    required this.followers,
    required this.following,
    required this.onFollowersTap,
    required this.onFollowingTap,
  });
  final int posts;
  final int followers;
  final int following;
  final VoidCallback onFollowersTap;
  final VoidCallback onFollowingTap;

  @override
  Widget build(BuildContext context) {
    final items = [
      _StatItem(value: posts, label: '게시물'),
      _StatItem(value: followers, label: '팔로워', onTap: onFollowersTap),
      _StatItem(value: following, label: '팔로잉', onTap: onFollowingTap),
    ];
    return Padding(
      padding: const EdgeInsets.fromLTRB(18, 20, 18, 0),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 14),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(18),
          color: AppTheme.surface,
          border: Border.all(color: AppTheme.surfaceEdge),
        ),
        child: Row(
          children: items.map((it) {
            return Expanded(
              child: InkWell(
                borderRadius: BorderRadius.circular(12),
                onTap: it.onTap,
                child: _statColumn(it),
              ),
            );
          }).toList(),
        ),
      ),
    );
  }

  Widget _statColumn(_StatItem it) {
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          '${it.value}',
          style: GoogleFonts.spaceGrotesk(
            color: AppTheme.textOnLight,
            fontSize: 22,
            fontWeight: FontWeight.w700,
            letterSpacing: -0.4,
            height: 1.1,
          ),
        ),
        const SizedBox(height: 2),
        Text(
          it.label,
          style: GoogleFonts.notoSansKr(
            color: AppTheme.textOnLightMut,
            fontSize: 12.5,
            fontWeight: FontWeight.w500,
            letterSpacing: -0.1,
          ),
        ),
      ],
    );
  }
}

class _StatItem {
  _StatItem({required this.value, required this.label, this.onTap});
  final int value;
  final String label;
  final VoidCallback? onTap;
}

// ─────────────────────────────────────────────────────────────
// Actions
// ─────────────────────────────────────────────────────────────
class _OwnActions extends StatelessWidget {
  const _OwnActions({required this.onEdit});
  final VoidCallback onEdit;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: double.infinity,
      height: 44,
      child: OutlinedButton.icon(
        onPressed: onEdit,
        icon: const Icon(Icons.edit_outlined, size: 18),
        label: Text(
          '프로필 편집',
          style: GoogleFonts.notoSansKr(
            fontWeight: FontWeight.w700,
            fontSize: 14,
          ),
        ),
      ),
    );
  }
}

class _FollowAction extends StatelessWidget {
  const _FollowAction({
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
      return SizedBox(
        width: double.infinity,
        height: 44,
        child: OutlinedButton(
          onPressed: busy ? null : onTap,
          child: busy
              ? const SizedBox(
                  width: 18,
                  height: 18,
                  child: CircularProgressIndicator(
                    strokeWidth: 2,
                    color: AppTheme.textOnLight,
                  ),
                )
              : const Text('팔로잉'),
        ),
      );
    }
    return SizedBox(
      width: double.infinity,
      height: 44,
      child: DecoratedBox(
        decoration: BoxDecoration(
          gradient: const LinearGradient(
            colors: [AppTheme.pink, AppTheme.cyan],
            begin: Alignment.topLeft,
            end: Alignment.bottomRight,
          ),
          borderRadius: BorderRadius.circular(14),
        ),
        child: ElevatedButton(
          onPressed: busy ? null : onTap,
          style: ElevatedButton.styleFrom(
            backgroundColor: Colors.transparent,
            shadowColor: Colors.transparent,
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(14),
            ),
          ),
          child: busy
              ? const SizedBox(
                  width: 18,
                  height: 18,
                  child: CircularProgressIndicator(
                    strokeWidth: 2,
                    color: Colors.white,
                  ),
                )
              : Text(
                  '팔로우',
                  style: GoogleFonts.notoSansKr(
                    color: Colors.white,
                    fontWeight: FontWeight.w700,
                    fontSize: 14,
                  ),
                ),
        ),
      ),
    );
  }
}
