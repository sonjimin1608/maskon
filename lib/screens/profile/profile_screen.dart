import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'package:cached_network_image/cached_network_image.dart';
import '../../config/theme.dart';
import '../../providers/auth_provider.dart';
import '../../providers/user_provider.dart';
import '../../widgets/user_avatar.dart';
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
  void dispose() { _userProvider.dispose(); super.dispose(); }

  bool get _isOwnProfile => widget.userId == context.read<AuthProvider>().currentUserId;

  @override
  Widget build(BuildContext context) {
    return ChangeNotifierProvider.value(
      value: _userProvider,
      child: Scaffold(
        appBar: AppBar(
          title: Consumer<UserProvider>(
            builder: (_, p, c) => Text(p.profileUser?.username ?? '', style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
          ),
          actions: [
            if (_isOwnProfile)
              IconButton(icon: const Icon(Icons.menu), onPressed: () => _showSettings(context)),
          ],
        ),
        body: Consumer<UserProvider>(
          builder: (context, provider, _) {
            if (provider.isLoading && provider.profileUser == null) return const ProfileShimmer();
            final user = provider.profileUser;
            if (user == null) return const Center(child: Text('사용자를 찾을 수 없습니다'));

            return NestedScrollView(
              headerSliverBuilder: (context, _) => [
                SliverToBoxAdapter(child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(children: [
                    // Avatar + Stats row
                    Row(children: [
                      UserAvatar(imageUrl: user.profileImageUrl, radius: 44),
                      const SizedBox(width: 24),
                      Expanded(child: Row(mainAxisAlignment: MainAxisAlignment.spaceEvenly, children: [
                        _statCol('${user.postCount}', '게시물'),
                        _statCol('${user.followers}', '팔로워'),
                        _statCol('${user.following}', '팔로잉'),
                      ])),
                    ]),
                    const SizedBox(height: 12),
                    // Name + Bio
                    Align(alignment: Alignment.centerLeft, child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Text(user.displayName, style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 15)),
                      if (user.bio.isNotEmpty) ...[
                        const SizedBox(height: 4),
                        Text(user.bio, style: TextStyle(fontSize: 14, color: AppTheme.darkTextSecondary)),
                      ],
                    ])),
                    const SizedBox(height: 16),
                    // Action button
                    _isOwnProfile
                      ? SizedBox(width: double.infinity, height: 36, child: OutlinedButton(
                          onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const EditProfileScreen())),
                          style: OutlinedButton.styleFrom(side: const BorderSide(color: AppTheme.darkDivider), shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(8))),
                          child: const Text('프로필 편집', style: TextStyle(fontWeight: FontWeight.w600, fontSize: 14)),
                        ))
                      : SizedBox(width: double.infinity, height: 36, child: provider.isFollowing
                          ? OutlinedButton(
                              onPressed: () => provider.toggleFollow(context.read<AuthProvider>().currentUserId!, widget.userId),
                              style: OutlinedButton.styleFrom(side: const BorderSide(color: AppTheme.darkDivider), shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(8))),
                              child: const Text('팔로잉', style: TextStyle(fontWeight: FontWeight.w600)),
                            )
                          : DecoratedBox(
                              decoration: BoxDecoration(gradient: AppTheme.storyGradient, borderRadius: BorderRadius.circular(8)),
                              child: ElevatedButton(
                                onPressed: () => provider.toggleFollow(context.read<AuthProvider>().currentUserId!, widget.userId),
                                style: ElevatedButton.styleFrom(backgroundColor: Colors.transparent, shadowColor: Colors.transparent, shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(8))),
                                child: const Text('팔로우', style: TextStyle(color: Colors.white, fontWeight: FontWeight.w600)),
                              ),
                            ),
                        ),
                  ]),
                )),
              ],
              body: provider.userPosts.isEmpty
                ? Center(child: Column(mainAxisSize: MainAxisSize.min, children: [
                    Icon(Icons.camera_alt_outlined, size: 60, color: AppTheme.darkTextTertiary),
                    const SizedBox(height: 12),
                    const Text('아직 게시물이 없습니다', style: TextStyle(fontSize: 16)),
                  ]))
                : GridView.builder(
                    padding: const EdgeInsets.all(2),
                    gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(crossAxisCount: 3, crossAxisSpacing: 2, mainAxisSpacing: 2),
                    itemCount: provider.userPosts.length,
                    itemBuilder: (context, i) {
                      final post = provider.userPosts[i];
                      return GestureDetector(
                        onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => PostDetailScreen(post: post))),
                        child: CachedNetworkImage(imageUrl: post.imageUrl, fit: BoxFit.cover,
                          placeholder: (ctx, url) => Container(color: AppTheme.darkCard),
                          errorWidget: (ctx, url, err) => Container(color: AppTheme.darkCard, child: const Icon(Icons.broken_image))),
                      );
                    },
                  ),
            );
          },
        ),
      ),
    );
  }

  Widget _statCol(String count, String label) => Column(children: [
    Text(count, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
    const SizedBox(height: 2),
    Text(label, style: TextStyle(fontSize: 13, color: AppTheme.darkTextSecondary)),
  ]);

  void _showSettings(BuildContext context) {
    showModalBottomSheet(context: context, backgroundColor: AppTheme.darkCard,
      shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
      builder: (_) => SafeArea(child: Column(mainAxisSize: MainAxisSize.min, children: [
        Container(width: 40, height: 4, margin: const EdgeInsets.symmetric(vertical: 12), decoration: BoxDecoration(color: AppTheme.darkTextTertiary, borderRadius: BorderRadius.circular(2))),
        ListTile(leading: const Icon(Icons.settings_outlined), title: const Text('설정'), onTap: () => Navigator.pop(context)),
        ListTile(leading: const Icon(Icons.logout, color: AppTheme.accentRed), title: const Text('로그아웃', style: TextStyle(color: AppTheme.accentRed)),
          onTap: () { Navigator.pop(context); context.read<AuthProvider>().signOut(); }),
      ])));
  }
}
