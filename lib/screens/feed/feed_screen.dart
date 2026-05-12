import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../config/theme.dart';
import '../../models/post_model.dart';
import '../../providers/auth_provider.dart';
import '../../providers/feed_provider.dart';
import '../../services/database_service.dart';
import '../../services/storage_service.dart';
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
        actions: const [SizedBox(width: 16)],
      ),
      body: Consumer<FeedProvider>(
        builder: (context, feedProvider, _) {
          if (feedProvider.isLoading && feedProvider.posts.isEmpty) {
            return const ShimmerLoading();
          }

          if (feedProvider.posts.isEmpty) {
            return RefreshIndicator(
              color: AppTheme.primaryPurple,
              onRefresh: () async {
                feedProvider.startListening();
              },
              child: ListView(
                physics: const AlwaysScrollableScrollPhysics(
                  parent: BouncingScrollPhysics(),
                ),
                padding: const EdgeInsets.fromLTRB(16, 12, 16, 32),
                children: [
                  const _DailyMaskIdentity(),
                  const SizedBox(height: 72),
                  Center(
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        ShaderMask(
                          shaderCallback: (bounds) =>
                              AppTheme.primaryGradient.createShader(bounds),
                          child: const Icon(
                            Icons.theater_comedy_outlined,
                            size: 80,
                            color: Colors.white,
                          ),
                        ),
                        const SizedBox(height: 16),
                        const Text(
                          '첫 마스크 착용을 기다리는 중',
                          style: TextStyle(
                            fontSize: 20,
                            fontWeight: FontWeight.w700,
                          ),
                          textAlign: TextAlign.center,
                        ),
                        const SizedBox(height: 8),
                        Text(
                          '오늘의 얼굴을 고르고, 내가 된 순간을 남겨보세요.',
                          style: TextStyle(
                            fontSize: 14,
                            color: AppTheme.darkTextSecondary,
                          ),
                          textAlign: TextAlign.center,
                        ),
                      ],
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
              padding: const EdgeInsets.only(bottom: 16),
              itemCount: feedProvider.posts.length + 1,
              separatorBuilder: (context, index) => Divider(
                height: 1,
                color: Theme.of(context).dividerTheme.color,
              ),
              itemBuilder: (context, index) {
                if (index == 0) {
                  return const Padding(
                    padding: EdgeInsets.fromLTRB(16, 12, 16, 14),
                    child: _DailyMaskIdentity(),
                  );
                }

                final post = feedProvider.posts[index - 1];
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
                      ? () => _showPostOptions(context, post, currentUserId)
                      : null,
                );
              },
            ),
          );
        },
      ),
    );
  }

  void _showPostOptions(BuildContext context, PostModel post, String userId) {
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
                leading: const Icon(
                  Icons.delete_outline,
                  color: AppTheme.accentRed,
                ),
                title: const Text(
                  '삭제',
                  style: TextStyle(color: AppTheme.accentRed),
                ),
                onTap: () async {
                  Navigator.pop(context);
                  try {
                    await DatabaseService().deletePost(post.postId, userId);
                    await StorageService().deleteImage(post.imageUrl);
                    if (!context.mounted) return;
                    context.read<FeedProvider>().startListening();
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

class _DailyMaskIdentity extends StatelessWidget {
  const _DailyMaskIdentity();

  @override
  Widget build(BuildContext context) {
    final textColor = Theme.of(context).textTheme.bodyLarge?.color;
    final mutedColor = Theme.of(context).textTheme.bodySmall?.color;

    return Container(
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(18),
        gradient: LinearGradient(
          colors: [
            AppTheme.primaryPurple.withValues(alpha: 0.22),
            AppTheme.accentOrange.withValues(alpha: 0.16),
            Theme.of(context).colorScheme.surface,
          ],
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
        ),
        border: Border.all(
          color: AppTheme.primaryPurple.withValues(alpha: 0.28),
        ),
      ),
      child: Row(
        children: [
          Container(
            width: 68,
            height: 68,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              gradient: AppTheme.primaryGradient,
              boxShadow: [
                BoxShadow(
                  color: AppTheme.primaryPurple.withValues(alpha: 0.24),
                  blurRadius: 24,
                  offset: const Offset(0, 12),
                ),
              ],
            ),
            child: const Icon(
              Icons.masks_outlined,
              color: Colors.white,
              size: 34,
            ),
          ),
          const SizedBox(width: 16),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '오늘의 얼굴',
                  style: TextStyle(
                    color: mutedColor,
                    fontSize: 12,
                    fontWeight: FontWeight.w700,
                    letterSpacing: 0.4,
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  '마스크 정체성을 켜는 시간',
                  style: TextStyle(
                    color: textColor,
                    fontSize: 20,
                    fontWeight: FontWeight.w800,
                    height: 1.2,
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  '착용한 얼굴, 달라진 태도, 그 순간의 이름을 피드에 남겨보세요.',
                  style: TextStyle(
                    color: mutedColor,
                    fontSize: 13,
                    height: 1.35,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
