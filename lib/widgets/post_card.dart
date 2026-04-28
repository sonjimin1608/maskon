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

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        // ─── Header ───
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
          child: Row(
            children: [
              GestureDetector(
                onTap: onProfileTap,
                child: UserAvatar(
                  imageUrl: post.userProfileUrl,
                  radius: 18,
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: GestureDetector(
                  onTap: onProfileTap,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        post.username,
                        style: const TextStyle(
                          fontWeight: FontWeight.w600,
                          fontSize: 14,
                        ),
                      ),
                      if (post.location != null && post.location!.isNotEmpty)
                        Text(
                          post.location!,
                          style: TextStyle(
                            fontSize: 12,
                            color: Theme.of(context).textTheme.bodyMedium?.color,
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
                ),
            ],
          ),
        ),

        // ─── Image ───
        HeartOverlay(
          onDoubleTap: () {
            if (!isLiked) onLike();
          },
          child: AspectRatio(
            aspectRatio: 1,
            child: CachedNetworkImage(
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
          ),
        ),

        // ─── Action Buttons ───
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
          child: Row(
            children: [
              LikeButton(
                isLiked: isLiked,
                likeCount: 0, // Count shown separately below
                onTap: onLike,
              ),
              const SizedBox(width: 16),
              GestureDetector(
                onTap: onComment,
                child: Icon(
                  Icons.chat_bubble_outline,
                  size: 26,
                  color: Theme.of(context).textTheme.bodyLarge?.color,
                ),
              ),
              const SizedBox(width: 16),
              GestureDetector(
                onTap: onShare,
                child: Icon(
                  Icons.send_outlined,
                  size: 26,
                  color: Theme.of(context).textTheme.bodyLarge?.color,
                ),
              ),
              const Spacer(),
              GestureDetector(
                onTap: onBookmark,
                child: Icon(
                  Icons.bookmark_border,
                  size: 26,
                  color: Theme.of(context).textTheme.bodyLarge?.color,
                ),
              ),
            ],
          ),
        ),

        // ─── Like Count ───
        if (post.likeCount > 0)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14),
            child: Text(
              '좋아요 ${_formatCount(post.likeCount)}개',
              style: const TextStyle(
                fontWeight: FontWeight.w600,
                fontSize: 14,
              ),
            ),
          ),

        // ─── Caption ───
        if (post.caption.isNotEmpty)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 4),
            child: RichText(
              text: TextSpan(
                style: DefaultTextStyle.of(context).style,
                children: [
                  TextSpan(
                    text: post.username,
                    style: const TextStyle(fontWeight: FontWeight.w600),
                  ),
                  const TextSpan(text: '  '),
                  TextSpan(text: post.caption),
                ],
              ),
              maxLines: 3,
              overflow: TextOverflow.ellipsis,
            ),
          ),

        // ─── Comment Count ───
        if (post.commentCount > 0)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 2),
            child: GestureDetector(
              onTap: onComment,
              child: Text(
                '댓글 ${post.commentCount}개 모두 보기',
                style: TextStyle(
                  color: Theme.of(context).textTheme.bodyMedium?.color,
                  fontSize: 14,
                ),
              ),
            ),
          ),

        // ─── Timestamp ───
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 4),
          child: Text(
            timeago.format(post.createdAt, locale: 'ko'),
            style: TextStyle(
              color: Theme.of(context).textTheme.bodySmall?.color,
              fontSize: 12,
            ),
          ),
        ),

        const SizedBox(height: 8),
      ],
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
