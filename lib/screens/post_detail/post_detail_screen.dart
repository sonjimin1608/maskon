import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'package:uuid/uuid.dart';
import '../../config/theme.dart';
import '../../models/post_model.dart';
import '../../models/comment_model.dart';
import '../../providers/auth_provider.dart';
import '../../services/database_service.dart';
import '../../widgets/comment_tile.dart';
import '../../widgets/user_avatar.dart';

import 'package:timeago/timeago.dart' as timeago;

class PostDetailScreen extends StatefulWidget {
  final PostModel post;
  const PostDetailScreen({super.key, required this.post});
  @override
  State<PostDetailScreen> createState() => _PostDetailScreenState();
}

class _PostDetailScreenState extends State<PostDetailScreen> {
  final _commentCtrl = TextEditingController();
  final _dbService = DatabaseService();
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
    final user = context.read<AuthProvider>().user;
    if (user == null) return;
    final comment = CommentModel(
      commentId: const Uuid().v4(),
      userId: user.uid,
      username: user.username,
      userProfileUrl: user.profileImageUrl,
      text: text,
      createdAt: DateTime.now(),
    );
    await _dbService.addComment(_post.postId, comment);
    if (!mounted) return;
    _commentCtrl.clear();
    FocusScope.of(context).unfocus();
  }

  @override
  Widget build(BuildContext context) {
    final uid = context.read<AuthProvider>().currentUserId ?? '';
    return Scaffold(
      appBar: AppBar(
        title: const Text(
          '댓글',
          style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600),
        ),
      ),
      body: Column(
        children: [
          Expanded(
            child: StreamBuilder<List<CommentModel>>(
              stream: _dbService.getComments(_post.postId),
              builder: (context, snapshot) {
                final comments = snapshot.data ?? [];
                return ListView(
                  children: [
                    // Post header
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
                                    style: DefaultTextStyle.of(context).style,
                                    children: [
                                      TextSpan(
                                        text: _post.username,
                                        style: const TextStyle(
                                          fontWeight: FontWeight.w600,
                                        ),
                                      ),
                                      const TextSpan(text: '  '),
                                      TextSpan(text: _post.caption),
                                    ],
                                  ),
                                ),
                                const SizedBox(height: 4),
                                Text(
                                  timeago.format(_post.createdAt, locale: 'ko'),
                                  style: TextStyle(
                                    fontSize: 12,
                                    color: AppTheme.darkTextTertiary,
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                    const Divider(),
                    ...comments.map(
                      (c) => CommentTile(
                        comment: c,
                        isOwner: c.userId == uid,
                        onDelete: c.userId == uid
                            ? () => _dbService.deleteComment(
                                _post.postId,
                                c.commentId,
                              )
                            : null,
                      ),
                    ),
                  ],
                );
              },
            ),
          ),
          // Comment input
          Container(
            padding: EdgeInsets.only(
              left: 16,
              right: 8,
              top: 8,
              bottom: MediaQuery.of(context).padding.bottom + 8,
            ),
            decoration: BoxDecoration(
              border: Border(top: BorderSide(color: AppTheme.darkDivider)),
            ),
            child: Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: _commentCtrl,
                    style: const TextStyle(color: AppTheme.darkTextPrimary),
                    decoration: const InputDecoration(
                      hintText: '댓글 달기...',
                      border: InputBorder.none,
                      enabledBorder: InputBorder.none,
                      focusedBorder: InputBorder.none,
                    ),
                  ),
                ),
                TextButton(
                  onPressed: _addComment,
                  child: const Text(
                    '게시',
                    style: TextStyle(
                      color: AppTheme.primaryPurple,
                      fontWeight: FontWeight.w600,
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
}
