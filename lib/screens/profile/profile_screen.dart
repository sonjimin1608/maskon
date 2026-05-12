import 'package:cached_network_image/cached_network_image.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../config/theme.dart';
import '../../models/user_model.dart';
import '../../providers/auth_provider.dart';
import '../../providers/user_provider.dart';
import '../../widgets/shimmer_loading.dart';
import '../../widgets/user_avatar.dart';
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
        appBar: AppBar(
          title: Consumer<UserProvider>(
            builder: (_, p, c) => Text(
              p.profileUser?.username ?? '',
              style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600),
            ),
          ),
          actions: [
            if (_isOwnProfile)
              IconButton(
                icon: const Icon(Icons.menu),
                onPressed: () => _showSettings(context),
              ),
          ],
        ),
        body: Consumer<UserProvider>(
          builder: (context, provider, _) {
            if (provider.isLoading && provider.profileUser == null) {
              return const ProfileShimmer();
            }
            final user = provider.profileUser;
            if (user == null) {
              return RefreshIndicator(
                color: AppTheme.primaryPurple,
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
              color: AppTheme.primaryPurple,
              onRefresh: () => provider.refresh(),
              child: NestedScrollView(
                headerSliverBuilder: (context, _) => [
                  SliverToBoxAdapter(
                    child: Padding(
                      padding: const EdgeInsets.fromLTRB(16, 8, 16, 18),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          _buildMaskVaultHeader(user),
                          const SizedBox(height: 14),
                          _buildActivityProfile(user),
                          const SizedBox(height: 16),
                          _buildProfileAction(provider, isOwnProfile),
                        ],
                      ),
                    ),
                  ),
                ],
                body: provider.userPosts.isEmpty
                    ? ListView(
                        physics: const AlwaysScrollableScrollPhysics(),
                        children: [
                          const SizedBox(height: 84),
                          Icon(
                            Icons.camera_alt_outlined,
                            size: 60,
                            color: AppTheme.darkTextTertiary,
                          ),
                          const SizedBox(height: 12),
                          const Center(
                            child: Text(
                              '아직 게시물이 없습니다',
                              style: TextStyle(fontSize: 16),
                            ),
                          ),
                        ],
                      )
                    : GridView.builder(
                        padding: const EdgeInsets.all(2),
                        gridDelegate:
                            const SliverGridDelegateWithFixedCrossAxisCount(
                              crossAxisCount: 3,
                              crossAxisSpacing: 2,
                              mainAxisSpacing: 2,
                            ),
                        itemCount: provider.userPosts.length,
                        itemBuilder: (context, i) {
                          final post = provider.userPosts[i];
                          return GestureDetector(
                            onTap: () => Navigator.push(
                              context,
                              MaterialPageRoute(
                                builder: (_) => PostDetailScreen(post: post),
                              ),
                            ),
                            child: CachedNetworkImage(
                              imageUrl: post.imageUrl,
                              fit: BoxFit.cover,
                              placeholder: (ctx, url) =>
                                  Container(color: AppTheme.darkCard),
                              errorWidget: (ctx, url, err) => Container(
                                color: AppTheme.darkCard,
                                child: const Icon(Icons.broken_image),
                              ),
                            ),
                          );
                        },
                      ),
              ),
            );
          },
        ),
      ),
    );
  }

  Widget _buildMaskVaultHeader(UserModel user) {
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: AppTheme.darkSurface,
        borderRadius: BorderRadius.circular(18),
        border: Border.all(color: AppTheme.darkDivider),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              UserAvatar(imageUrl: user.profileImageUrl, radius: 42),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text(
                      '영구 마스크 정체성',
                      style: TextStyle(
                        color: AppTheme.darkTextTertiary,
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    const SizedBox(height: 3),
                    Text(
                      user.displayName,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontWeight: FontWeight.w800,
                        fontSize: 18,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      '@${user.username}',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        color: AppTheme.darkTextSecondary,
                        fontSize: 13,
                      ),
                    ),
                  ],
                ),
              ),
              Container(
                width: 42,
                height: 42,
                decoration: const BoxDecoration(
                  shape: BoxShape.circle,
                  gradient: AppTheme.storyGradient,
                ),
                child: const Icon(Icons.theater_comedy, color: Colors.white),
              ),
            ],
          ),
          const SizedBox(height: 14),
          Row(
            children: [
              Expanded(child: _maskFact('고정', Icons.lock_outline)),
              const SizedBox(width: 8),
              Expanded(child: _maskFact('변경 불가', Icons.verified_user)),
              const SizedBox(width: 8),
              Expanded(child: _maskFact('누적 활동', Icons.auto_graph)),
            ],
          ),
        ],
      ),
    );
  }

  Widget _buildActivityProfile(UserModel user) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceEvenly,
          children: [
            _statCol('${user.postCount}', '게시물'),
            _statCol('${user.followers}', '팔로워'),
            _statCol('${user.following}', '팔로잉'),
          ],
        ),
        if (user.bio.isNotEmpty) ...[
          const SizedBox(height: 14),
          Text(
            user.bio,
            style: const TextStyle(
              fontSize: 14,
              color: AppTheme.darkTextSecondary,
              height: 1.35,
            ),
          ),
        ],
        const SizedBox(height: 16),
        const Row(
          children: [
            Icon(Icons.grid_on, size: 18, color: AppTheme.darkTextPrimary),
            SizedBox(width: 8),
            Text(
              '활동 프로필',
              style: TextStyle(fontSize: 15, fontWeight: FontWeight.w800),
            ),
          ],
        ),
      ],
    );
  }

  Widget _buildProfileAction(UserProvider provider, bool isOwnProfile) {
    if (isOwnProfile) {
      return SizedBox(
        width: double.infinity,
        height: 44,
        child: OutlinedButton.icon(
          onPressed: () => Navigator.push(
            context,
            MaterialPageRoute(builder: (_) => const EditProfileScreen()),
          ),
          icon: const Icon(Icons.edit_outlined, size: 18),
          style: OutlinedButton.styleFrom(
            side: const BorderSide(color: AppTheme.darkDivider),
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(8),
            ),
          ),
          label: const Text(
            '프로필 편집',
            style: TextStyle(fontWeight: FontWeight.w600, fontSize: 14),
          ),
        ),
      );
    }

    return SizedBox(
      width: double.infinity,
      height: 44,
      child: provider.isFollowing
          ? OutlinedButton(
              onPressed: provider.isFollowBusy
                  ? null
                  : () => _toggleFollow(provider),
              style: OutlinedButton.styleFrom(
                side: const BorderSide(color: AppTheme.darkDivider),
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(8),
                ),
              ),
              child: _followButtonChild(
                provider.isFollowBusy ? null : '팔로잉',
                busy: provider.isFollowBusy,
              ),
            )
          : DecoratedBox(
              decoration: BoxDecoration(
                gradient: AppTheme.storyGradient,
                borderRadius: BorderRadius.circular(8),
              ),
              child: ElevatedButton(
                onPressed: provider.isFollowBusy
                    ? null
                    : () => _toggleFollow(provider),
                style: ElevatedButton.styleFrom(
                  backgroundColor: Colors.transparent,
                  shadowColor: Colors.transparent,
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(8),
                  ),
                ),
                child: _followButtonChild(
                  provider.isFollowBusy ? null : '팔로우',
                  busy: provider.isFollowBusy,
                  color: Colors.white,
                ),
              ),
            ),
    );
  }

  Widget _followButtonChild(String? label, {required bool busy, Color? color}) {
    if (busy) {
      return SizedBox(
        width: 18,
        height: 18,
        child: CircularProgressIndicator(
          strokeWidth: 2,
          color: color ?? AppTheme.darkTextPrimary,
        ),
      );
    }

    return FittedBox(
      fit: BoxFit.scaleDown,
      child: Text(
        label ?? '',
        maxLines: 1,
        style: TextStyle(
          color: color,
          fontWeight: FontWeight.w700,
          fontSize: 15,
        ),
      ),
    );
  }

  Widget _maskFact(String label, IconData icon) {
    return Container(
      height: 72,
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 10),
      decoration: BoxDecoration(
        color: AppTheme.darkBg,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppTheme.darkDivider),
      ),
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Icon(icon, size: 20, color: AppTheme.primaryPurple),
          const SizedBox(height: 6),
          Text(
            label,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            textAlign: TextAlign.center,
            style: const TextStyle(
              color: AppTheme.darkTextPrimary,
              fontSize: 12,
              fontWeight: FontWeight.w700,
            ),
          ),
        ],
      ),
    );
  }

  Widget _statCol(String count, String label) => Column(
    children: [
      Text(
        count,
        style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
      ),
      const SizedBox(height: 2),
      Text(
        label,
        style: const TextStyle(fontSize: 13, color: AppTheme.darkTextSecondary),
      ),
    ],
  );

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
      if (!mounted) {
        return;
      }
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(SnackBar(content: Text('팔로우 상태를 바꾸지 못했습니다: $e')));
    }
  }

  void _showSettings(BuildContext context) {
    showModalBottomSheet(
      context: context,
      backgroundColor: AppTheme.darkCard,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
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
                color: AppTheme.darkTextTertiary,
                borderRadius: BorderRadius.circular(2),
              ),
            ),
            ListTile(
              leading: const Icon(Icons.settings_outlined),
              title: const Text('설정'),
              onTap: () => Navigator.pop(context),
            ),
            ListTile(
              leading: const Icon(Icons.logout, color: AppTheme.accentRed),
              title: const Text(
                '로그아웃',
                style: TextStyle(color: AppTheme.accentRed),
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
