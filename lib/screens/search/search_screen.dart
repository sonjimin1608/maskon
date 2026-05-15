import 'package:cached_network_image/cached_network_image.dart';
import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import '../../config/theme.dart';
import '../../models/follow_list_profile_model.dart';
import '../../models/post_model.dart';
import '../../services/database_service.dart';
import '../../widgets/maskon/maskon_logo.dart';
import '../../widgets/notification_bell_button.dart';
import '../../widgets/post_media_view.dart';
import '../../widgets/user_avatar.dart';
import '../profile/identity_profile_screen.dart';
import '../post_detail/post_detail_screen.dart';
import '../profile/profile_screen.dart';

class SearchScreen extends StatefulWidget {
  const SearchScreen({super.key});

  @override
  State<SearchScreen> createState() => SearchScreenState();
}

class SearchScreenState extends State<SearchScreen> {
  final DatabaseService _dbService = DatabaseService();
  final TextEditingController _searchController = TextEditingController();
  final FocusNode _searchFocus = FocusNode();

  static const List<String> _chips = [
    '인기',
    '#오늘의얼굴',
    '내 관계',
    '새 마스크',
    '근처',
    '컬렉션',
  ];

  List<FollowListProfileModel> _searchResults = [];
  List<PostModel> _explorePosts = [];
  String _selectedChip = '인기';
  bool _isSearching = false;
  bool _isLoadingExplore = true;
  bool _isRefreshing = false;

  @override
  void initState() {
    super.initState();
    _loadExplorePosts(showLoading: false);
  }

  @override
  void dispose() {
    _searchController.dispose();
    _searchFocus.dispose();
    super.dispose();
  }

  Future<void> refresh({bool showLoading = false}) async {
    if (_isRefreshing) {
      return;
    }

    setState(() => _isRefreshing = true);
    try {
      final query = _searchController.text.trim();
      if (query.isEmpty) {
        await _loadExplorePosts(showLoading: showLoading);
      } else {
        await _performSearch(query, showLoading: showLoading);
      }
    } finally {
      if (mounted) {
        setState(() => _isRefreshing = false);
      }
    }
  }

  Future<void> _loadExplorePosts({bool showLoading = true}) async {
    if (showLoading) {
      setState(() => _isLoadingExplore = true);
    }

    try {
      final posts = await _dbService.getExplorePosts();
      if (mounted) {
        setState(() {
          _explorePosts = posts;
          _isLoadingExplore = false;
        });
      }
    } catch (_) {
      if (mounted) setState(() => _isLoadingExplore = false);
    }
  }

  Future<void> _performSearch(String query, {bool showLoading = true}) async {
    if (query.isEmpty) {
      setState(() {
        _searchResults = [];
        _isSearching = false;
      });
      return;
    }
    if (showLoading) {
      setState(() => _isSearching = true);
    }
    try {
      final results = await _dbService.searchProfiles(query);
      if (mounted) {
        setState(() {
          _searchResults = results;
          _isSearching = false;
        });
      }
    } catch (_) {
      if (mounted) setState(() => _isSearching = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppTheme.shell,
      body: SafeArea(
        bottom: false,
        child: RefreshIndicator(
          color: AppTheme.pink,
          onRefresh: refresh,
          child: CustomScrollView(
            physics: const AlwaysScrollableScrollPhysics(
              parent: BouncingScrollPhysics(),
            ),
            slivers: [
              SliverToBoxAdapter(
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(22, 14, 22, 18),
                  child: Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      const MaskOnLogo(),
                      const NotificationBellButton(),
                    ],
                  ),
                ),
              ),
              SliverToBoxAdapter(
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 18),
                  child: _SearchBar(
                    controller: _searchController,
                    focusNode: _searchFocus,
                    onChanged: _performSearch,
                  ),
                ),
              ),
              SliverToBoxAdapter(
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(18, 14, 18, 6),
                  child: SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    physics: const BouncingScrollPhysics(),
                    child: Row(
                      children: [
                        for (var i = 0; i < _chips.length; i++) ...[
                          if (i > 0) const SizedBox(width: 8),
                          () {
                            final c = _chips[i];
                            final active = c == _selectedChip;
                            return GestureDetector(
                              onTap: () => setState(() => _selectedChip = c),
                              child: AnimatedContainer(
                                duration: const Duration(milliseconds: 150),
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 14,
                                  vertical: 9,
                                ),
                                decoration: BoxDecoration(
                                  borderRadius: BorderRadius.circular(999),
                                  color: active
                                      ? AppTheme.textOnLight
                                      : Colors.transparent,
                                  border: Border.all(
                                    color: active
                                        ? AppTheme.textOnLight
                                        : AppTheme.cardLine,
                                  ),
                                ),
                                child: Text(
                                  c,
                                  style: GoogleFonts.notoSansKr(
                                    color: active
                                        ? Colors.white
                                        : AppTheme.textOnLight,
                                    fontSize: 13,
                                    fontWeight: active
                                        ? FontWeight.w700
                                        : FontWeight.w500,
                                    letterSpacing: -0.1,
                                    height: 1.3,
                                  ),
                                ),
                              ),
                            );
                          }(),
                        ],
                      ],
                    ),
                  ),
                ),
              ),
              if (_isRefreshing)
                const SliverToBoxAdapter(child: _SearchRefreshProgress()),
              if (_searchController.text.isNotEmpty)
                _buildSearchResultsSliver()
              else
                _buildExploreSliver(),
              const SliverPadding(padding: EdgeInsets.only(bottom: 140)),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildSearchResultsSliver() {
    if (_isSearching) {
      return const SliverFillRemaining(
        hasScrollBody: false,
        child: Center(child: CircularProgressIndicator(color: AppTheme.pink)),
      );
    }
    if (_searchResults.isEmpty) {
      return SliverFillRemaining(
        hasScrollBody: false,
        child: Center(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(
                Icons.search_off,
                size: 60,
                color: AppTheme.textOnLightMut,
              ),
              const SizedBox(height: 12),
              Text(
                '결과 없음',
                style: GoogleFonts.notoSansKr(
                  fontSize: 16,
                  color: AppTheme.textOnLightMut,
                ),
              ),
            ],
          ),
        ),
      );
    }
    return SliverList(
      delegate: SliverChildBuilderDelegate((context, i) {
        final user = _searchResults[i];
        return ListTile(
          leading: UserAvatar(imageUrl: user.profileImageUrl, radius: 24),
          title: Text(
            user.username,
            style: GoogleFonts.notoSansKr(fontWeight: FontWeight.w700),
          ),
          subtitle: Text(
            user.displayName,
            style: GoogleFonts.notoSansKr(color: AppTheme.textOnLightMut),
          ),
          onTap: () {
            Navigator.of(context).push(
              MaterialPageRoute(
                builder: (_) =>
                    user.identityId != null && user.identityId!.isNotEmpty
                    ? IdentityProfileScreen(
                        identityId: user.identityId!,
                        ownerUserId: user.userId,
                        fallbackHandle: user.username,
                      )
                    : ProfileScreen(userId: user.userId),
              ),
            );
          },
        );
      }, childCount: _searchResults.length),
    );
  }

  Widget _buildExploreSliver() {
    if (_isLoadingExplore) {
      return const SliverToBoxAdapter(
        child: Padding(
          padding: EdgeInsets.symmetric(vertical: 60),
          child: Center(child: CircularProgressIndicator(color: AppTheme.pink)),
        ),
      );
    }
    if (_explorePosts.isEmpty) {
      // mock-style empty tile grid (24 tiles, every 6 has a 2x2 feature)
      return SliverPadding(
        padding: const EdgeInsets.fromLTRB(14, 6, 14, 0),
        sliver: SliverGrid(
          gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
            crossAxisCount: 3,
            crossAxisSpacing: 4,
            mainAxisSpacing: 4,
            childAspectRatio: 4 / 5,
          ),
          delegate: SliverChildBuilderDelegate(
            (context, i) => const _PlaceholderTile(),
            childCount: 24,
          ),
        ),
      );
    }

    return SliverPadding(
      padding: const EdgeInsets.fromLTRB(14, 6, 14, 0),
      sliver: SliverGrid(
        gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
          crossAxisCount: 3,
          crossAxisSpacing: 4,
          mainAxisSpacing: 4,
          childAspectRatio: 4 / 5,
        ),
        delegate: SliverChildBuilderDelegate((context, i) {
          final post = _explorePosts[i];
          return GestureDetector(
            onTap: () => Navigator.of(context).push(
              MaterialPageRoute(builder: (_) => PostDetailScreen(post: post)),
            ),
            child: ClipRRect(
              borderRadius: BorderRadius.circular(10),
              child: Container(
                color: AppTheme.cardBg,
                child: post.isVideo
                    ? PostMediaView(post: post, posterOnly: true)
                    : CachedNetworkImage(
                        imageUrl: post.imageUrl,
                        fit: BoxFit.cover,
                        placeholder: (ctx, url) =>
                            Container(color: AppTheme.cardBg),
                        errorWidget: (ctx, url, err) => Container(
                          color: AppTheme.cardBgDeep,
                          child: const Icon(
                            Icons.broken_image,
                            color: AppTheme.textOnCardMut,
                          ),
                        ),
                      ),
              ),
            ),
          );
        }, childCount: _explorePosts.length),
      ),
    );
  }
}

class _SearchRefreshProgress extends StatelessWidget {
  const _SearchRefreshProgress();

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

class _SearchBar extends StatelessWidget {
  const _SearchBar({
    required this.controller,
    required this.focusNode,
    required this.onChanged,
  });

  final TextEditingController controller;
  final FocusNode focusNode;
  final ValueChanged<String> onChanged;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 4),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(16),
        color: AppTheme.surface,
        border: Border.all(color: AppTheme.cardLine),
      ),
      child: Row(
        children: [
          const Icon(Icons.search, color: AppTheme.textOnLightMut, size: 20),
          const SizedBox(width: 10),
          Expanded(
            child: TextField(
              controller: controller,
              focusNode: focusNode,
              onChanged: onChanged,
              cursorColor: AppTheme.pink,
              style: GoogleFonts.notoSansKr(
                fontSize: 14.5,
                fontWeight: FontWeight.w500,
                color: AppTheme.textOnLight,
              ),
              decoration: InputDecoration(
                hintText: '마스크, 사람, 태그 검색',
                hintStyle: GoogleFonts.notoSansKr(
                  color: AppTheme.textOnLightMut,
                  fontSize: 14.5,
                  fontWeight: FontWeight.w500,
                ),
                // The global inputDecorationTheme paints a fillColor that
                // double-stacks on top of the outer pill — kill it here so
                // the input blends into its container.
                filled: false,
                fillColor: Colors.transparent,
                border: InputBorder.none,
                enabledBorder: InputBorder.none,
                focusedBorder: InputBorder.none,
                isDense: true,
                contentPadding: const EdgeInsets.symmetric(vertical: 12),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _PlaceholderTile extends StatelessWidget {
  const _PlaceholderTile();

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: BoxDecoration(
        color: AppTheme.cardBg,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: AppTheme.surfaceEdge),
      ),
      alignment: Alignment.center,
      child: Text(
        '게시물',
        style: GoogleFonts.notoSansKr(
          fontSize: 11,
          fontWeight: FontWeight.w600,
          color: AppTheme.textOnCardMut,
          letterSpacing: -0.2,
        ),
      ),
    );
  }
}
