import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../config/theme.dart';
import '../../providers/auth_provider.dart';
import '../../providers/feed_provider.dart';
import '../../widgets/post_card.dart';
import '../../widgets/shimmer_loading.dart';
import '../post_detail/post_detail_screen.dart';
import '../profile/profile_screen.dart';

class FeedScreen extends StatelessWidget {
  const FeedScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: ShaderMask(
          shaderCallback: (bounds) =>
              AppTheme.storyGradient.createShader(bounds),
          child: const Text(
            'MaskOn',
            style: TextStyle(
              fontSize: 28,
              fontWeight: FontWeight.w800,
              color: Colors.white,
              letterSpacing: -0.5,
            ),
          ),
        ),
        actions: [
          IconButton(
            icon: const Icon(Icons.chat_bubble_outline, size: 26),
            onPressed: () {
              ScaffoldMessenger.of(context).showSnackBar(
                const SnackBar(content: Text('DM 기능은 준비 중입니다.')),
              );
            },
          ),
          const SizedBox(width: 8),
        ],
      ),
      body: Consumer<FeedProvider>(
        builder: (context, feedProvider, _) {
          if (feedProvider.isLoading && feedProvider.posts.isEmpty) {
            return const ShimmerLoading();
          }

          if (feedProvider.posts.isEmpty) {
            return Center(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  ShaderMask(
                    shaderCallback: (bounds) =>
                        AppTheme.storyGradient.createShader(bounds),
                    child: const Icon(
                      Icons.photo_camera_outlined,
                      size: 80,
                      color: Colors.white,
                    ),
                  ),
                  const SizedBox(height: 16),
                  const Text(
                    '아직 게시물이 없습니다',
                    style: TextStyle(
                      fontSize: 20,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  const SizedBox(height: 8),
                  Text(
                    '첫 번째 게시물을 만들어보세요!',
                    style: TextStyle(
                      fontSize: 14,
                      color: AppTheme.darkTextSecondary,
                    ),
                  ),
                ],
              ),
            );
          }

          final currentUserId =
              context.read<AuthProvider>().currentUserId ?? '';

          return RefreshIndicator(
            color: AppTheme.primaryPurple,
            onRefresh: () async {
              feedProvider.startListening();
            },
            child: ListView.separated(
              physics: const AlwaysScrollableScrollPhysics(
                parent: BouncingScrollPhysics(),
              ),
              itemCount: feedProvider.posts.length,
              separatorBuilder: (context, index) => Divider(
                height: 1,
                color: Theme.of(context).dividerTheme.color,
              ),
              itemBuilder: (context, index) {
                final post = feedProvider.posts[index];
                return PostCard(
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
                  onMore: post.userId == currentUserId
                      ? () => _showPostOptions(context, post.postId, currentUserId)
                      : null,
                );
              },
            ),
          );
        },
      ),
    );
  }

  void _showPostOptions(BuildContext context, String postId, String userId) {
    showModalBottomSheet(
      context: context,
      backgroundColor: AppTheme.darkCard,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (context) {
        return SafeArea(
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
                leading: const Icon(Icons.delete_outline, color: AppTheme.accentRed),
                title: const Text(
                  '삭제',
                  style: TextStyle(color: AppTheme.accentRed),
                ),
                onTap: () {
                  Navigator.pop(context);
                  // TODO: Implement delete
                },
              ),
              ListTile(
                leading: const Icon(Icons.close),
                title: const Text('취소'),
                onTap: () => Navigator.pop(context),
              ),
            ],
          ),
        );
      },
    );
  }
}
