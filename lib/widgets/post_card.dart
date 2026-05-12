import 'package:flutter/material.dart';
import 'package:cached_network_image/cached_network_image.dart';
import 'package:timeago/timeago.dart' as timeago;
import '../models/post_model.dart';
import '../config/theme.dart';
import 'user_avatar.dart';
import 'like_button.dart';

class PostCard extends StatelessWidget {
  final PostModel post;
  final String currentUserId;
  final VoidCallback onLike;
  final VoidCallback onComment;
  final VoidCallback onProfileTap;
  final VoidCallback? onBookmark;
  final VoidCallback? onShare;
  final VoidCallback? onMore;

  const PostCard({
    super.key,
    required this.post,
    required this.currentUserId,
    required this.onLike,
    required this.onComment,
    required this.onProfileTap,
    this.onBookmark,
    this.onShare,
    this.onMore,
  });

  @override
  Widget build(BuildContext context) {
    final bool isLiked = post.isLikedBy(currentUserId);
    final String momentLabel =
        post.location != null && post.location!.isNotEmpty
        ? post.location!
        : '착용 순간';
    final Color? primaryText = Theme.of(context).textTheme.bodyLarge?.color;
    final Color? secondaryText = Theme.of(context).textTheme.bodyMedium?.color;
    final Color? tertiaryText = Theme.of(context).textTheme.bodySmall?.color;

    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 12),
      child: Container(
        decoration: BoxDecoration(
          color: Theme.of(context).cardTheme.color,
          borderRadius: BorderRadius.circular(18),
          border: Border.all(
            color: Theme.of(context).dividerTheme.color ?? AppTheme.darkDivider,
          ),
        ),
        clipBehavior: Clip.antiAlias,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            // ─── Identity Header ───
            Padding(
              padding: const EdgeInsets.fromLTRB(14, 14, 10, 12),
              child: Row(
                children: [
                  UserAvatar(
                    imageUrl: post.userProfileUrl,
                    radius: 22,
                    hasStory: true,
                    onTap: onProfileTap,
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: GestureDetector(
                      onTap: onProfileTap,
                      behavior: HitTestBehavior.opaque,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            post.username,
                            style: TextStyle(
                              color: primaryText,
                              fontWeight: FontWeight.w700,
                              fontSize: 15,
                            ),
                          ),
                          const SizedBox(height: 3),
                          Text(
                            '오늘 선택한 얼굴 · $momentLabel',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                              fontSize: 12,
                              color: tertiaryText,
                              fontWeight: FontWeight.w500,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                  if (onMore != null)
                    IconButton(
                      icon: const Icon(Icons.more_horiz, size: 20),
                      onPressed: onMore,
                      tooltip: '더보기',
                    ),
                ],
              ),
            ),

            // ─── Mask Moment Image ───
            HeartOverlay(
              onDoubleTap: () {
                if (!isLiked) onLike();
              },
              child: AspectRatio(
                aspectRatio: 4 / 5,
                child: Stack(
                  fit: StackFit.expand,
                  children: [
                    CachedNetworkImage(
                      imageUrl: post.imageUrl,
                      fit: BoxFit.cover,
                      width: double.infinity,
                      placeholder: (context, url) => Container(
                        color: AppTheme.darkCard,
                        child: const Center(
                          child: CircularProgressIndicator(
                            strokeWidth: 2,
                            color: AppTheme.primaryPurple,
                          ),
                        ),
                      ),
                      errorWidget: (context, url, error) => Container(
                        color: AppTheme.darkCard,
                        child: const Center(
                          child: Icon(
                            Icons.broken_image_outlined,
                            size: 40,
                            color: AppTheme.darkTextTertiary,
                          ),
                        ),
                      ),
                    ),
                    Positioned(
                      left: 12,
                      right: 12,
                      bottom: 12,
                      child: Container(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 12,
                          vertical: 10,
                        ),
                        decoration: BoxDecoration(
                          color: Colors.black.withValues(alpha: 0.44),
                          borderRadius: BorderRadius.circular(14),
                          border: Border.all(
                            color: Colors.white.withValues(alpha: 0.14),
                          ),
                        ),
                        child: Row(
                          children: [
                            const Icon(
                              Icons.theater_comedy_outlined,
                              color: Colors.white,
                              size: 18,
                            ),
                            const SizedBox(width: 8),
                            Expanded(
                              child: Text(
                                '마스크 착용 기록',
                                style: const TextStyle(
                                  color: Colors.white,
                                  fontSize: 13,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            ),
                            Text(
                              timeago.format(post.createdAt, locale: 'ko'),
                              style: TextStyle(
                                color: Colors.white.withValues(alpha: 0.76),
                                fontSize: 12,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),

            // ─── Action Buttons ───
            Padding(
              padding: const EdgeInsets.fromLTRB(14, 12, 14, 8),
              child: Row(
                children: [
                  LikeButton(isLiked: isLiked, likeCount: 0, onTap: onLike),
                  const SizedBox(width: 16),
                  GestureDetector(
                    onTap: onComment,
                    child: Icon(
                      Icons.chat_bubble_outline,
                      size: 26,
                      color: primaryText,
                    ),
                  ),
                  if (onShare != null) ...[
                    const SizedBox(width: 16),
                    GestureDetector(
                      onTap: onShare,
                      child: Icon(
                        Icons.send_outlined,
                        size: 26,
                        color: primaryText,
                      ),
                    ),
                  ],
                  const Spacer(),
                  if (onBookmark != null)
                    GestureDetector(
                      onTap: onBookmark,
                      child: Icon(
                        Icons.bookmark_border,
                        size: 26,
                        color: primaryText,
                      ),
                    ),
                ],
              ),
            ),

            Padding(
              padding: const EdgeInsets.fromLTRB(14, 0, 14, 14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      if (post.likeCount > 0)
                        _MetricPill(
                          icon: Icons.favorite,
                          label: '${_formatCount(post.likeCount)} 반응',
                        ),
                      if (post.commentCount > 0)
                        GestureDetector(
                          onTap: onComment,
                          child: _MetricPill(
                            icon: Icons.mode_comment_outlined,
                            label: '댓글 ${post.commentCount}개',
                          ),
                        ),
                      _MetricPill(
                        icon: Icons.face_retouching_natural_outlined,
                        label: momentLabel,
                      ),
                    ],
                  ),
                  if (post.caption.isNotEmpty) ...[
                    const SizedBox(height: 12),
                    RichText(
                      text: TextSpan(
                        style: DefaultTextStyle.of(context).style.copyWith(
                          color: secondaryText,
                          fontSize: 14,
                          height: 1.4,
                        ),
                        children: [
                          TextSpan(
                            text: '${post.username}의 마스크 정체성',
                            style: TextStyle(
                              color: primaryText,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          const TextSpan(text: '  '),
                          TextSpan(text: post.caption),
                        ],
                      ),
                      maxLines: 3,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ],
                  if (post.commentCount > 0) ...[
                    const SizedBox(height: 8),
                    GestureDetector(
                      onTap: onComment,
                      child: Text(
                        '이 착용 순간에 남긴 말 모두 보기',
                        style: TextStyle(
                          color: tertiaryText,
                          fontSize: 13,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  String _formatCount(int count) {
    if (count >= 1000000) {
      return '${(count / 1000000).toStringAsFixed(1)}M';
    } else if (count >= 1000) {
      return '${(count / 1000).toStringAsFixed(1)}K';
    }
    return count.toString();
  }
}

class _MetricPill extends StatelessWidget {
  final IconData icon;
  final String label;

  const _MetricPill({required this.icon, required this.label});

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
      decoration: BoxDecoration(
        color: Theme.of(context).colorScheme.surface.withValues(alpha: 0.72),
        borderRadius: BorderRadius.circular(999),
        border: Border.all(
          color: Theme.of(context).dividerTheme.color ?? AppTheme.darkDivider,
        ),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(
            icon,
            size: 14,
            color: Theme.of(context).textTheme.bodySmall?.color,
          ),
          const SizedBox(width: 5),
          Text(
            label,
            style: TextStyle(
              color: Theme.of(context).textTheme.bodySmall?.color,
              fontSize: 12,
              fontWeight: FontWeight.w700,
            ),
          ),
        ],
      ),
    );
  }
}
