import 'dart:async';

import 'package:cached_network_image/cached_network_image.dart';
import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:provider/provider.dart';

import '../../config/theme.dart';
import '../../models/post_model.dart';
import '../../providers/auth_provider.dart';
import '../../providers/feed_provider.dart';
import '../../providers/user_provider.dart';
import '../../widgets/maskon/maskon_logo.dart';
import '../../widgets/post_media_view.dart';
import '../../widgets/shimmer_loading.dart';
import '../post_detail/post_detail_screen.dart';
import 'edit_profile_screen.dart';
import 'follow_list_screen.dart';
import 'settings_screen.dart';
import 'sub_account_screen.dart';

class ProfileScreen extends StatefulWidget {
  final String userId;
  final String? identityId;
  final String? fallbackHandle;

  const ProfileScreen({
    super.key,
    required this.userId,
    this.identityId,
    this.fallbackHandle,
  });

  @override
  State<ProfileScreen> createState() => ProfileScreenState();
}

class ProfileScreenState extends State<ProfileScreen> {
  final _userProvider = UserProvider();
  FeedProvider? _feedProvider;
  int _lastSeenPostMutationVersion = 0;

  @override
  void initState() {
    super.initState();
    final auth = context.read<AuthProvider>();
    final uid = auth.currentUserId ?? '';
    _userProvider.loadUserProfile(
      widget.userId,
      uid,
      identityId: widget.identityId,
      currentIdentityId: auth.activeIdentityId,
    );
  }

  @override
  void didUpdateWidget(covariant ProfileScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.userId == widget.userId &&
        oldWidget.identityId == widget.identityId) {
      return;
    }
    final auth = context.read<AuthProvider>();
    _userProvider.loadUserProfile(
      widget.userId,
      auth.currentUserId ?? '',
      identityId: widget.identityId,
      currentIdentityId: auth.activeIdentityId,
    );
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final feedProvider = context.read<FeedProvider>();
    if (_feedProvider != feedProvider) {
      _feedProvider?.removeListener(_handleFeedProviderChanged);
      _feedProvider = feedProvider;
      _lastSeenPostMutationVersion = feedProvider.postMutationVersion;
      feedProvider.addListener(_handleFeedProviderChanged);
    }
    _userProvider.onUnfollowed = (userId) {
      if (!mounted) {
        return;
      }
      context.read<FeedProvider?>()?.excludeUnfollowedUser(userId);
    };
  }

  @override
  void dispose() {
    _feedProvider?.removeListener(_handleFeedProviderChanged);
    _userProvider.onUnfollowed = null;
    _userProvider.dispose();
    super.dispose();
  }

  void _handleFeedProviderChanged() {
    final feedProvider = _feedProvider;
    if (feedProvider == null || !_isOwnProfile) {
      return;
    }

    final version = feedProvider.postMutationVersion;
    if (version == _lastSeenPostMutationVersion) {
      return;
    }

    _lastSeenPostMutationVersion = version;
    unawaited(_userProvider.refresh(showLoading: false));
  }

  bool get _isOwnProfile =>
      widget.userId == context.read<AuthProvider>().currentUserId;

  Future<void> refresh({bool showLoading = false}) {
    return _userProvider.refresh(showLoading: showLoading);
  }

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
              final auth = context.watch<AuthProvider>();
              final currentUserId = auth.currentUserId;
              final isOwnProfile = widget.userId == currentUserId;
              final activeHandle = auth.activeIdentity?.handle.trim();
              final identityHandle = provider.profileIdentity?.handle.trim();
              final fallbackHandle = _stripHandlePrefix(widget.fallbackHandle);
              final profileHandle =
                  identityHandle != null && identityHandle.isNotEmpty
                  ? identityHandle
                  : fallbackHandle.isNotEmpty
                  ? fallbackHandle
                  : isOwnProfile &&
                        activeHandle != null &&
                        activeHandle.isNotEmpty
                  ? activeHandle
                  : user.username;
              final postCount = widget.identityId == null
                  ? user.postCount
                  : provider.userPosts.length;
              final identityProfileImage =
                  provider.profileIdentity?.profileImageUrl.trim() ?? '';
              final profileImageUrl = identityProfileImage.isNotEmpty
                  ? identityProfileImage
                  : user.profileImageUrl;

              return RefreshIndicator(
                color: AppTheme.pink,
                onRefresh: () => provider.refresh(),
                child: CustomScrollView(
                  physics: const BouncingScrollPhysics(),
                  slivers: [
                    SliverToBoxAdapter(
                      child: _ProfileTopBar(
                        handle: profileHandle,
                        showMenu: isOwnProfile,
                        onMenu: () => _showSettings(context),
                      ),
                    ),
                    SliverToBoxAdapter(
                      child: _ProfileHero(
                        handle: profileHandle,
                        avatarImageUrl: profileImageUrl,
                        onIdentityTap: isOwnProfile
                            ? () => Navigator.of(context).push(
                                MaterialPageRoute(
                                  builder: (_) => const SubAccountScreen(),
                                ),
                              )
                            : null,
                      ),
                    ),
                    SliverToBoxAdapter(
                      child: _StatsRow(
                        posts: postCount,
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
                                onEdit: () => unawaited(_openEditProfile()),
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
                                    childAspectRatio: 4 / 5,
                                  ),
                              delegate: SliverChildBuilderDelegate((
                                context,
                                i,
                              ) {
                                final post = provider.userPosts[i];
                                return GestureDetector(
                                  onTap: () async {
                                    await Navigator.push(
                                      context,
                                      MaterialPageRoute(
                                        builder: (_) =>
                                            PostDetailScreen(post: post),
                                      ),
                                    );
                                    if (!context.mounted) {
                                      return;
                                    }
                                    unawaited(
                                      provider.refresh(showLoading: false),
                                    );
                                  },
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

  Future<void> _openEditProfile() async {
    final changed = await Navigator.of(
      context,
    ).push<bool>(MaterialPageRoute(builder: (_) => const EditProfileScreen()));
    if (!mounted || changed != true) {
      return;
    }
    await _userProvider.refresh(showLoading: false);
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
      await provider.toggleFollow(
        currentUserId,
        widget.userId,
        targetIdentityId: widget.identityId,
      );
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
    Navigator.of(context).push(
      MaterialPageRoute(
        builder: (_) => ChangeNotifierProvider.value(
          value: provider,
          child: FollowListScreen(
            type: type,
            profileUserId: widget.userId,
            currentUserId: currentUserId,
          ),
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
      builder: (sheetContext) => SafeArea(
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
              onTap: () {
                Navigator.of(sheetContext).pop();
                Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => const SettingsScreen(),
                  ),
                );
              },
            ),
            ListTile(
              leading: const Icon(Icons.alternate_email),
              title: Text(
                '부계정 관리',
                style: GoogleFonts.notoSansKr(
                  color: AppTheme.textOnLight,
                  fontWeight: FontWeight.w600,
                ),
              ),
              onTap: () {
                Navigator.of(sheetContext).pop();
                Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => const SubAccountScreen(),
                  ),
                );
              },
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

  String _stripHandlePrefix(String? handle) {
    final trimmed = handle?.trim() ?? '';
    if (trimmed.isEmpty) {
      return '';
    }
    return trimmed.replaceFirst(RegExp(r'^@+'), '');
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
          Expanded(
            child: Row(
              children: [
                const MaskOnLogo(fontSize: 22),
                const SizedBox(width: 10),
                Flexible(
                  child: Text(
                    handle,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: GoogleFonts.spaceGrotesk(
                      color: AppTheme.textOnLight,
                      fontSize: 22,
                      fontWeight: FontWeight.w700,
                      letterSpacing: -0.6,
                      height: 1,
                    ),
                  ),
                ),
              ],
            ),
          ),
          if (showMenu) const SizedBox(width: 12),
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
  const _ProfileHero({
    required this.handle,
    required this.avatarImageUrl,
    required this.onIdentityTap,
  });
  final String handle;
  final String avatarImageUrl;
  final VoidCallback? onIdentityTap;

  @override
  Widget build(BuildContext context) {
    final identityBadge = Container(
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
        boxShadow: const [BoxShadow(color: AppTheme.glowPink, blurRadius: 16)],
      ),
      child: const Icon(Icons.theater_comedy, color: Colors.white, size: 26),
    );
    final identityAction = onIdentityTap == null
        ? identityBadge
        : Tooltip(
            message: '부계정 관리',
            child: Semantics(
              button: true,
              label: '부계정 관리',
              child: InkResponse(
                onTap: onIdentityTap,
                radius: 30,
                customBorder: const CircleBorder(),
                child: identityBadge,
              ),
            ),
          );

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
            _AvatarRing(imageUrl: avatarImageUrl),
            const SizedBox(width: 16),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    handle,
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
                ],
              ),
            ),
            identityAction,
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

class _ProfilePostThumbnail extends StatelessWidget {
  const _ProfilePostThumbnail({required this.post});

  final PostModel post;

  @override
  Widget build(BuildContext context) {
    if (post.isVideo) {
      return PostMediaView(post: post, posterOnly: true);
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
            padding: EdgeInsets.zero,
            minimumSize: const Size(0, 44),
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
