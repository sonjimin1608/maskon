import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:provider/provider.dart';
import 'package:uuid/uuid.dart';

import '../../config/theme.dart';
import '../../models/comment_model.dart';
import '../../models/post_model.dart';
import '../../providers/auth_provider.dart';
import '../../providers/feed_provider.dart';
import '../../services/database_service.dart';
import '../../services/korean_time.dart';
import '../../widgets/comment_tile.dart';
import '../../widgets/post_media_view.dart';
import '../../widgets/user_avatar.dart';
import '../profile/identity_profile_screen.dart';
import '../profile/profile_screen.dart';

class PostDetailScreen extends StatefulWidget {
  final PostModel post;
  const PostDetailScreen({super.key, required this.post});
  @override
  State<PostDetailScreen> createState() => _PostDetailScreenState();
}

class _PostDetailScreenState extends State<PostDetailScreen> {
  final _commentCtrl = TextEditingController();
  final _dbService = DatabaseService();
  final _deletedCommentIds = <String>{};
  late PostModel _post;

  @override
  void initState() {
    super.initState();
    _post = widget.post;
  }

  @override
  void dispose() {
    _commentCtrl.dispose();
    super.dispose();
  }

  Future<void> _addComment() async {
    final text = _commentCtrl.text.trim();
    if (text.isEmpty) return;
    final auth = context.read<AuthProvider>();
    final user = auth.user;
    if (user == null) return;
    final activeIdentityProfileImage = auth.activeIdentity?.profileImageUrl
        .trim();
    final profileImageUrl =
        activeIdentityProfileImage != null &&
            activeIdentityProfileImage.isNotEmpty
        ? activeIdentityProfileImage
        : user.profileImageUrl;
    final comment = CommentModel(
      commentId: const Uuid().v4(),
      userId: user.uid,
      authorIdentityId: auth.activeIdentityId,
      authorHandle: auth.activeHandle,
      username: auth.activeHandle,
      userProfileUrl: profileImageUrl,
      text: text,
      createdAt: DateTime.now().toUtc(),
    );
    await _dbService.addComment(_post.postId, comment, post: _post);
    if (!mounted) return;
    _commentCtrl.clear();
    FocusScope.of(context).unfocus();
  }

  Future<void> _deleteComment(CommentModel comment) async {
    try {
      await _dbService.deleteComment(_post.postId, comment.commentId);
      if (!mounted) return;
      setState(() {
        _deletedCommentIds.add(comment.commentId);
      });
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(const SnackBar(content: Text('댓글을 삭제했습니다.')));
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(SnackBar(content: Text('댓글을 삭제하지 못했습니다: $e')));
    }
  }

  @override
  Widget build(BuildContext context) {
    final uid = context.read<AuthProvider>().currentUserId ?? '';
    final authorHandle = _post.displayAuthorHandle;
    final captionStyle = GoogleFonts.notoSansKr(
      color: AppTheme.textOnLight,
      fontSize: 14,
      height: 1.4,
      letterSpacing: -0.1,
    );
    return Scaffold(
      backgroundColor: AppTheme.shell,
      appBar: AppBar(
        backgroundColor: AppTheme.shell,
        elevation: 0,
        scrolledUnderElevation: 0,
        title: Text(
          '댓글',
          style: GoogleFonts.notoSansKr(
            color: AppTheme.textOnLight,
            fontSize: 17,
            fontWeight: FontWeight.w700,
            letterSpacing: -0.3,
          ),
        ),
        iconTheme: const IconThemeData(color: AppTheme.textOnLight),
        actions: [
          IconButton(
            icon: const Icon(Icons.more_horiz),
            tooltip: '더보기',
            onPressed: () => _showPostOptions(context, _post, uid),
          ),
        ],
      ),
      body: Column(
        children: [
          Expanded(
            child: StreamBuilder<List<CommentModel>>(
              stream: _dbService.getComments(_post.postId),
              builder: (context, snapshot) {
                final comments = (snapshot.data ?? [])
                    .where(
                      (comment) =>
                          !_deletedCommentIds.contains(comment.commentId),
                    )
                    .toList();
                return ListView(
                  children: [
                    AspectRatio(
                      aspectRatio: 4 / 5,
                      child: Container(
                        color: AppTheme.cardBgDeep,
                        child: PostMediaView(post: _post),
                      ),
                    ),
                    Padding(
                      padding: const EdgeInsets.all(16),
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          UserAvatar(
                            imageUrl: _post.userProfileUrl,
                            radius: 18,
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                RichText(
                                  text: TextSpan(
                                    style: captionStyle,
                                    children: [
                                      WidgetSpan(
                                        alignment:
                                            PlaceholderAlignment.baseline,
                                        baseline: TextBaseline.alphabetic,
                                        child: GestureDetector(
                                          onTap: _openPostAuthorProfile,
                                          child: Text(
                                            authorHandle,
                                            style: captionStyle.copyWith(
                                              fontWeight: FontWeight.w700,
                                            ),
                                          ),
                                        ),
                                      ),
                                      const TextSpan(text: '  '),
                                      TextSpan(text: _post.caption),
                                    ],
                                  ),
                                ),
                                const SizedBox(height: 4),
                                Text(
                                  formatKoreanTimeAgo(_post.createdAt),
                                  style: GoogleFonts.notoSansKr(
                                    fontSize: 12,
                                    color: AppTheme.textOnLightMut,
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                    const Divider(color: AppTheme.cardLine, height: 1),
                    ...comments.map(
                      (c) => CommentTile(
                        comment: c,
                        isOwner: c.userId == uid,
                        onProfileTap: () {
                          Navigator.of(context).push(
                            MaterialPageRoute(
                              builder: (_) =>
                                  c.authorIdentityId != null &&
                                      c.authorIdentityId!.isNotEmpty
                                  ? IdentityProfileScreen(
                                      identityId: c.authorIdentityId!,
                                      ownerUserId: c.userId,
                                      fallbackHandle: c.authorHandle,
                                    )
                                  : ProfileScreen(userId: c.userId),
                            ),
                          );
                        },
                        onDelete: c.userId == uid
                            ? () => _deleteComment(c)
                            : null,
                      ),
                    ),
                  ],
                );
              },
            ),
          ),
          Container(
            padding: EdgeInsets.only(
              left: 16,
              right: 8,
              top: 8,
              bottom: MediaQuery.of(context).padding.bottom + 8,
            ),
            decoration: const BoxDecoration(
              color: AppTheme.shell,
              border: Border(top: BorderSide(color: AppTheme.cardLine)),
            ),
            child: Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: _commentCtrl,
                    cursorColor: AppTheme.pink,
                    style: GoogleFonts.notoSansKr(
                      color: AppTheme.textOnLight,
                      fontSize: 14.5,
                      letterSpacing: -0.1,
                    ),
                    decoration: InputDecoration(
                      hintText: '댓글 달기...',
                      hintStyle: GoogleFonts.notoSansKr(
                        color: AppTheme.textOnLightMut,
                        fontSize: 14.5,
                      ),
                      filled: false,
                      border: InputBorder.none,
                      enabledBorder: InputBorder.none,
                      focusedBorder: InputBorder.none,
                      contentPadding: EdgeInsets.zero,
                    ),
                  ),
                ),
                TextButton(
                  onPressed: _addComment,
                  child: Text(
                    '게시',
                    style: GoogleFonts.notoSansKr(
                      color: AppTheme.pink,
                      fontWeight: FontWeight.w700,
                      fontSize: 14,
                    ),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  void _openPostAuthorProfile() {
    final identityId = _post.authorIdentityId;
    Navigator.of(context).push(
      MaterialPageRoute(
        builder: (_) => identityId != null && identityId.isNotEmpty
            ? IdentityProfileScreen(
                identityId: identityId,
                ownerUserId: _post.userId,
                fallbackHandle: _post.displayAuthorHandle,
              )
            : ProfileScreen(userId: _post.userId),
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
                      Navigator.of(context).pop();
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
