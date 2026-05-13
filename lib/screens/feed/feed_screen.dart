import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:provider/provider.dart';

import '../../config/theme.dart';
import '../../models/post_model.dart';
import '../../providers/auth_provider.dart';
import '../../providers/feed_provider.dart';
import '../../widgets/maskon/maskon_logo.dart';
import '../../widgets/post_card.dart';
import '../../widgets/shimmer_loading.dart';
import '../post_detail/post_detail_screen.dart';
import '../profile/profile_screen.dart';

class FeedScreen extends StatelessWidget {
  const FeedScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppTheme.shell,
      body: SafeArea(
        bottom: false,
        child: Consumer<FeedProvider>(
          builder: (context, feedProvider, _) {
            final currentUserId =
                context.read<AuthProvider>().currentUserId ?? '';

            if (feedProvider.isLoading && feedProvider.posts.isEmpty) {
              return Column(
                children: [
                  const _TopHeader(),
                  const Expanded(child: ShimmerLoading()),
                ],
              );
            }

            if (feedProvider.posts.isEmpty) {
              return RefreshIndicator(
                color: AppTheme.pink,
                onRefresh: () =>
                    feedProvider.refresh(currentUserId: currentUserId),
                child: ListView(
                  physics: const AlwaysScrollableScrollPhysics(
                    parent: BouncingScrollPhysics(),
                  ),
                  padding: const EdgeInsets.only(bottom: 140),
                  children: [
                    const _TopHeader(),
                    if (feedProvider.isRefreshing) const _FeedRefreshProgress(),
                    const SizedBox(height: 4),
                    Padding(
                      padding: const EdgeInsets.fromLTRB(18, 4, 18, 0),
                      child: Column(
                        children: const [
                          _EmptyPostPlaceholder(),
                          SizedBox(height: 22),
                          _EmptyPostPlaceholder(),
                          SizedBox(height: 22),
                          _EmptyPostPlaceholder(),
                        ],
                      ),
                    ),
                  ],
                ),
              );
            }

            return RefreshIndicator(
              color: AppTheme.pink,
              onRefresh: () =>
                  feedProvider.refresh(currentUserId: currentUserId),
              child: ListView.separated(
                physics: const AlwaysScrollableScrollPhysics(
                  parent: BouncingScrollPhysics(),
                ),
                padding: const EdgeInsets.only(bottom: 140),
                itemCount: feedProvider.posts.length + 1,
                separatorBuilder: (context, index) =>
                    const SizedBox(height: 22),
                itemBuilder: (context, index) {
                  if (index == 0) {
                    return Column(
                      children: [
                        const _TopHeader(),
                        if (feedProvider.isRefreshing)
                          const _FeedRefreshProgress(),
                        const SizedBox(height: 4),
                      ],
                    );
                  }

                  final post = feedProvider.posts[index - 1];
                  return Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 18),
                    child: PostCard(
                      post: post,
                      currentUserId: currentUserId,
                      onLike: () {
                        feedProvider.toggleLike(post.postId, currentUserId);
                      },
                      onComment: () {
                        Navigator.of(context).push(
                          MaterialPageRoute(
                            builder: (_) => PostDetailScreen(post: post),
                          ),
                        );
                      },
                      onProfileTap: () {
                        Navigator.of(context).push(
                          MaterialPageRoute(
                            builder: (_) => ProfileScreen(userId: post.userId),
                          ),
                        );
                      },
                      onMore: () =>
                          _showPostOptions(context, post, currentUserId),
                    ),
                  );
                },
              ),
            );
          },
        ),
      ),
    );
  }

  void _showPostOptions(BuildContext context, PostModel post, String userId) {
    final isOwner = post.userId == userId;

    showModalBottomSheet(
      context: context,
      backgroundColor: AppTheme.cardBg,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(28)),
      ),
      builder: (sheetContext) {
        return SafeArea(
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
              if (isOwner)
                ListTile(
                  leading: const Icon(
                    Icons.delete_outline,
                    color: AppTheme.pink,
                  ),
                  title: Text(
                    '삭제',
                    style: GoogleFonts.notoSansKr(color: AppTheme.pink),
                  ),
                  onTap: () async {
                    Navigator.pop(sheetContext);
                    try {
                      await context.read<FeedProvider>().deletePost(
                        post,
                        userId,
                      );
                      if (!context.mounted) return;
                      ScaffoldMessenger.of(context).showSnackBar(
                        const SnackBar(content: Text('게시물을 삭제했습니다.')),
                      );
                    } catch (e) {
                      if (!context.mounted) return;
                      ScaffoldMessenger.of(
                        context,
                      ).showSnackBar(SnackBar(content: Text('삭제하지 못했습니다: $e')));
                    }
                  },
                )
              else
                ListTile(
                  leading: const Icon(
                    Icons.flag_outlined,
                    color: AppTheme.pink,
                  ),
                  title: Text(
                    '신고',
                    style: GoogleFonts.notoSansKr(color: AppTheme.textOnLight),
                  ),
                  onTap: () async {
                    Navigator.pop(sheetContext);
                    try {
                      await context.read<FeedProvider>().reportPost(
                        post,
                        userId,
                      );
                      if (!context.mounted) return;
                      ScaffoldMessenger.of(context).showSnackBar(
                        const SnackBar(content: Text('신고가 접수되었습니다.')),
                      );
                    } catch (e) {
                      if (!context.mounted) return;
                      ScaffoldMessenger.of(
                        context,
                      ).showSnackBar(SnackBar(content: Text('신고하지 못했습니다: $e')));
                    }
                  },
                ),
              ListTile(
                leading: const Icon(Icons.close),
                title: const Text('취소'),
                onTap: () => Navigator.pop(sheetContext),
              ),
            ],
          ),
        );
      },
    );
  }
}

class _FeedRefreshProgress extends StatelessWidget {
  const _FeedRefreshProgress();

  @override
  Widget build(BuildContext context) {
    return const Padding(
      padding: EdgeInsets.fromLTRB(18, 0, 18, 10),
      child: ClipRRect(
        borderRadius: BorderRadius.all(Radius.circular(999)),
        child: LinearProgressIndicator(
          minHeight: 3,
          color: AppTheme.pink,
          backgroundColor: AppTheme.surfaceEdge,
        ),
      ),
    );
  }
}

class _TopHeader extends StatelessWidget {
  const _TopHeader();

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(22, 14, 22, 18),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: [
          const MaskOnLogo(),
          // bell + notification dot
          Stack(
            clipBehavior: Clip.none,
            children: [
              Container(
                width: 38,
                height: 38,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: AppTheme.surface,
                  border: Border.all(color: AppTheme.surfaceEdge),
                ),
                child: const Icon(
                  Icons.notifications_none_rounded,
                  size: 20,
                  color: AppTheme.textOnLight,
                ),
              ),
              Positioned(
                top: 7,
                right: 7,
                child: Container(
                  width: 7,
                  height: 7,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    color: AppTheme.pink,
                    border: Border.all(color: AppTheme.shell, width: 1.5),
                  ),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _EmptyPostPlaceholder extends StatelessWidget {
  const _EmptyPostPlaceholder();

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: BoxDecoration(
        color: AppTheme.cardBg,
        borderRadius: BorderRadius.circular(26),
        border: Border.all(color: AppTheme.surfaceEdge),
        boxShadow: [
          BoxShadow(
            color: const Color(0xFF1F1238).withValues(alpha: 0.22),
            blurRadius: 40,
            offset: const Offset(0, 16),
            spreadRadius: -18,
          ),
        ],
      ),
      clipBehavior: Clip.antiAlias,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // header
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 14, 16, 12),
            child: Row(
              children: [
                Container(
                  width: 40,
                  height: 40,
                  decoration: const BoxDecoration(
                    shape: BoxShape.circle,
                    gradient: LinearGradient(
                      colors: [AppTheme.pink, AppTheme.cyan],
                      begin: Alignment.topLeft,
                      end: Alignment.bottomRight,
                    ),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Container(
                        height: 10,
                        width: 90,
                        decoration: BoxDecoration(
                          borderRadius: BorderRadius.circular(4),
                          color: AppTheme.cardLine,
                        ),
                      ),
                      const SizedBox(height: 6),
                      Container(
                        height: 8,
                        width: 56,
                        decoration: BoxDecoration(
                          borderRadius: BorderRadius.circular(4),
                          color: AppTheme.surfaceEdge,
                        ),
                      ),
                    ],
                  ),
                ),
                const Text(
                  '···',
                  style: TextStyle(
                    color: AppTheme.textOnCardMut,
                    letterSpacing: 2,
                  ),
                ),
              ],
            ),
          ),
          // body
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14),
            child: AspectRatio(
              aspectRatio: 4 / 5,
              child: Container(
                decoration: BoxDecoration(
                  color: AppTheme.cardBgDeep,
                  borderRadius: BorderRadius.circular(18),
                  border: Border.all(color: AppTheme.surfaceEdge),
                ),
                alignment: Alignment.center,
                child: Text(
                  '게시물',
                  style: GoogleFonts.notoSansKr(
                    color: AppTheme.textOnCardMut,
                    fontSize: 22,
                    fontWeight: FontWeight.w600,
                    letterSpacing: -0.3,
                  ),
                ),
              ),
            ),
          ),
          // action row placeholder
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 14, 16, 16),
            child: Row(
              children: [
                _placeholderIcon(),
                const SizedBox(width: 16),
                _placeholderIcon(),
                const SizedBox(width: 16),
                _placeholderIcon(),
                const Spacer(),
                _placeholderIcon(),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _placeholderIcon() => Container(
    width: 22,
    height: 22,
    decoration: BoxDecoration(
      borderRadius: BorderRadius.circular(6),
      color: AppTheme.cardLine,
    ),
  );
}
