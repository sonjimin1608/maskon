import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import '../../config/theme.dart';
import '../../models/post_model.dart';
import '../../models/user_model.dart';
import '../../services/database_service.dart';
import '../../widgets/post_media_view.dart';
import '../post_detail/post_detail_screen.dart';

class IdentityProfileScreen extends StatefulWidget {
  const IdentityProfileScreen({
    super.key,
    required this.identityId,
    required this.fallbackHandle,
  });

  final String identityId;
  final String fallbackHandle;

  @override
  State<IdentityProfileScreen> createState() => _IdentityProfileScreenState();
}

class _IdentityProfileScreenState extends State<IdentityProfileScreen> {
  final DatabaseService _dbService = DatabaseService();
  late Future<_IdentityProfileData> _future;

  @override
  void initState() {
    super.initState();
    _future = _load();
  }

  Future<_IdentityProfileData> _load() async {
    final results = await Future.wait<Object?>([
      _dbService.getMaskIdentityProfile(widget.identityId),
      _dbService.getIdentityPostsOnce(widget.identityId),
    ]);
    return _IdentityProfileData(
      identity: results[0] as MaskIdentityModel?,
      posts: results[1] as List<PostModel>,
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppTheme.shell,
      appBar: AppBar(
        backgroundColor: AppTheme.shell,
        elevation: 0,
        scrolledUnderElevation: 0,
        iconTheme: const IconThemeData(color: AppTheme.textOnLight),
        title: Text(
          _normalizeHandle(widget.fallbackHandle),
          style: GoogleFonts.spaceGrotesk(
            color: AppTheme.textOnLight,
            fontSize: 20,
            fontWeight: FontWeight.w700,
          ),
        ),
      ),
      body: FutureBuilder<_IdentityProfileData>(
        future: _future,
        builder: (context, snapshot) {
          if (!snapshot.hasData) {
            return const Center(
              child: CircularProgressIndicator(color: AppTheme.pink),
            );
          }
          final data = snapshot.data!;
          final handle =
              data.identity?.displayHandle ??
              _normalizeHandle(widget.fallbackHandle);
          final displayName =
              data.identity?.displayName.trim().isNotEmpty == true
              ? data.identity!.displayName
              : handle;
          return RefreshIndicator(
            color: AppTheme.pink,
            onRefresh: () async {
              setState(() => _future = _load());
              await _future;
            },
            child: CustomScrollView(
              physics: const AlwaysScrollableScrollPhysics(
                parent: BouncingScrollPhysics(),
              ),
              slivers: [
                SliverToBoxAdapter(
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(18, 10, 18, 0),
                    child: _IdentityHero(
                      handle: handle,
                      displayName: displayName,
                      postCount: data.posts.length,
                    ),
                  ),
                ),
                SliverPadding(
                  padding: const EdgeInsets.fromLTRB(14, 24, 14, 140),
                  sliver: data.posts.isEmpty
                      ? const SliverToBoxAdapter(child: _EmptyIdentityPosts())
                      : SliverGrid(
                          gridDelegate:
                              const SliverGridDelegateWithFixedCrossAxisCount(
                                crossAxisCount: 3,
                                crossAxisSpacing: 4,
                                mainAxisSpacing: 4,
                                childAspectRatio: 4 / 5,
                              ),
                          delegate: SliverChildBuilderDelegate((
                            context,
                            index,
                          ) {
                            final post = data.posts[index];
                            return GestureDetector(
                              onTap: () {
                                Navigator.of(context).push(
                                  MaterialPageRoute<void>(
                                    builder: (_) =>
                                        PostDetailScreen(post: post),
                                  ),
                                );
                              },
                              child: ClipRRect(
                                borderRadius: BorderRadius.circular(8),
                                child: PostMediaView(
                                  post: post,
                                  posterOnly: post.isVideo,
                                ),
                              ),
                            );
                          }, childCount: data.posts.length),
                        ),
                ),
              ],
            ),
          );
        },
      ),
    );
  }

  String _normalizeHandle(String handle) {
    final trimmed = handle.trim();
    if (trimmed.isEmpty) {
      return '@unknown';
    }
    return trimmed.startsWith('@') ? trimmed : '@$trimmed';
  }
}

class _IdentityHero extends StatelessWidget {
  const _IdentityHero({
    required this.handle,
    required this.displayName,
    required this.postCount,
  });

  final String handle;
  final String displayName;
  final int postCount;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        color: AppTheme.cardBg,
        borderRadius: BorderRadius.circular(24),
        border: Border.all(color: AppTheme.surfaceEdge),
        boxShadow: [
          BoxShadow(
            color: const Color(0xFF1F1238).withValues(alpha: 0.20),
            blurRadius: 36,
            offset: const Offset(0, 14),
            spreadRadius: -18,
          ),
        ],
      ),
      child: Row(
        children: [
          Container(
            width: 72,
            height: 72,
            decoration: const BoxDecoration(
              shape: BoxShape.circle,
              gradient: LinearGradient(
                colors: [AppTheme.pink, AppTheme.violet, AppTheme.cyan],
                begin: Alignment.topLeft,
                end: Alignment.bottomRight,
              ),
              boxShadow: [
                BoxShadow(
                  color: AppTheme.glowPink,
                  blurRadius: 16,
                  spreadRadius: -6,
                ),
              ],
            ),
            child: const Icon(
              Icons.theater_comedy,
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
                  displayName,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: GoogleFonts.notoSansKr(
                    color: AppTheme.textOnCard,
                    fontSize: 19,
                    fontWeight: FontWeight.w800,
                  ),
                ),
                const SizedBox(height: 4),
                Text(
                  handle,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: GoogleFonts.spaceGrotesk(
                    color: AppTheme.textOnCardMut,
                    fontSize: 14,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(height: 10),
                Text(
                  '게시물 $postCount개',
                  style: GoogleFonts.notoSansKr(
                    color: AppTheme.textOnCardMut,
                    fontSize: 12.5,
                    fontWeight: FontWeight.w700,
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

class _EmptyIdentityPosts extends StatelessWidget {
  const _EmptyIdentityPosts();

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(top: 70),
      child: Center(
        child: Column(
          children: [
            const Icon(
              Icons.photo_library_outlined,
              size: 56,
              color: AppTheme.textOnLightMut,
            ),
            const SizedBox(height: 12),
            Text(
              '아직 이 정체성의 게시물이 없습니다',
              style: GoogleFonts.notoSansKr(
                color: AppTheme.textOnLightMut,
                fontSize: 14,
                fontWeight: FontWeight.w600,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _IdentityProfileData {
  const _IdentityProfileData({required this.identity, required this.posts});

  final MaskIdentityModel? identity;
  final List<PostModel> posts;
}
