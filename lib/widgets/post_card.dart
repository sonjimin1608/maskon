import 'package:cached_network_image/cached_network_image.dart';
import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:timeago/timeago.dart' as timeago;

import '../config/theme.dart';
import '../models/post_model.dart';
import 'like_button.dart';
import 'post_media_view.dart';
import 'user_avatar.dart';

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
          // ─── Header ───
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 14, 10, 12),
            child: Row(
              children: [
                UserAvatar(
                  imageUrl: post.userProfileUrl,
                  radius: 20,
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
                          style: GoogleFonts.notoSansKr(
                            color: AppTheme.textOnCard,
                            fontWeight: FontWeight.w700,
                            fontSize: 14.5,
                            letterSpacing: -0.2,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          '오늘의 얼굴 · ${timeago.format(post.createdAt, locale: 'ko')}',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: GoogleFonts.notoSansKr(
                            fontSize: 11.5,
                            color: AppTheme.textOnCardMut,
                            fontWeight: FontWeight.w500,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
                if (onMore != null)
                  IconButton(
                    icon: const Icon(
                      Icons.more_horiz,
                      size: 20,
                      color: AppTheme.textOnCardMut,
                    ),
                    onPressed: onMore,
                    tooltip: '더보기',
                  ),
              ],
            ),
          ),

          // ─── Image ───
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14),
            child: ClipRRect(
              borderRadius: BorderRadius.circular(18),
              child: HeartOverlay(
                onDoubleTap: () {
                  if (!isLiked) onLike();
                },
                child: _PostImage(post: post),
              ),
            ),
          ),

          // ─── Actions ───
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 14, 14, 6),
            child: Row(
              children: [
                LikeButton(isLiked: isLiked, likeCount: 0, onTap: onLike),
                const SizedBox(width: 16),
                GestureDetector(
                  onTap: onComment,
                  child: const Icon(
                    Icons.chat_bubble_outline,
                    size: 24,
                    color: AppTheme.textOnCard,
                  ),
                ),
                if (onShare != null) ...[
                  const SizedBox(width: 16),
                  GestureDetector(
                    onTap: onShare,
                    child: const Icon(
                      Icons.send_outlined,
                      size: 24,
                      color: AppTheme.textOnCard,
                    ),
                  ),
                ],
                const Spacer(),
                if (onBookmark != null)
                  GestureDetector(
                    onTap: onBookmark,
                    child: const Icon(
                      Icons.bookmark_border,
                      size: 24,
                      color: AppTheme.textOnCard,
                    ),
                  ),
              ],
            ),
          ),

          // ─── Caption + metrics ───
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 4, 14, 16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (post.likeCount > 0)
                  Text(
                    '좋아요 ${_formatCount(post.likeCount)}개',
                    style: GoogleFonts.notoSansKr(
                      color: AppTheme.textOnCard,
                      fontWeight: FontWeight.w700,
                      fontSize: 13,
                    ),
                  ),
                if (post.caption.isNotEmpty) ...[
                  const SizedBox(height: 6),
                  RichText(
                    text: TextSpan(
                      style: GoogleFonts.notoSansKr(
                        color: AppTheme.textOnCard,
                        fontSize: 13.5,
                        height: 1.4,
                        letterSpacing: -0.1,
                      ),
                      children: [
                        TextSpan(
                          text: post.username,
                          style: const TextStyle(fontWeight: FontWeight.w700),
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
                  const SizedBox(height: 6),
                  GestureDetector(
                    onTap: onComment,
                    child: Text(
                      '댓글 ${post.commentCount}개 모두 보기',
                      style: GoogleFonts.notoSansKr(
                        color: AppTheme.textOnCardMut,
                        fontSize: 13,
                        fontWeight: FontWeight.w500,
                      ),
                    ),
                  ),
                ],
              ],
            ),
          ),
        ],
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

class _PostImage extends StatefulWidget {
  const _PostImage({required this.post});

  final PostModel post;

  @override
  State<_PostImage> createState() => _PostImageState();
}

class _PostImageState extends State<_PostImage> {
  ImageStream? _imageStream;
  ImageStreamListener? _imageStreamListener;
  double? _aspectRatio;

  @override
  void initState() {
    super.initState();
    _resolveAspectRatio();
  }

  @override
  void didUpdateWidget(_PostImage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.post.imageUrl != widget.post.imageUrl) {
      _aspectRatio = null;
      _resolveAspectRatio();
    }
  }

  @override
  void dispose() {
    _removeImageListener();
    super.dispose();
  }

  void _resolveAspectRatio() {
    _removeImageListener();
    if (widget.post.isVideo) {
      return;
    }

    final provider = CachedNetworkImageProvider(widget.post.imageUrl);
    final stream = provider.resolve(ImageConfiguration.empty);
    final listener = ImageStreamListener((info, _) {
      final image = info.image;
      if (image.height == 0) return;
      final ratio = image.width / image.height;
      if (!mounted || !ratio.isFinite || ratio <= 0) return;
      if (_aspectRatio != ratio) {
        setState(() => _aspectRatio = ratio);
      }
    });
    _imageStream = stream;
    _imageStreamListener = listener;
    stream.addListener(listener);
  }

  void _removeImageListener() {
    final stream = _imageStream;
    final listener = _imageStreamListener;
    if (stream != null && listener != null) {
      stream.removeListener(listener);
    }
    _imageStream = null;
    _imageStreamListener = null;
  }

  @override
  Widget build(BuildContext context) {
    return AspectRatio(
      aspectRatio: _aspectRatio ?? 4 / 5,
      child: Container(
        color: AppTheme.cardBgDeep,
        child: PostMediaView(post: widget.post),
      ),
    );
  }
}
