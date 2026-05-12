import 'package:flutter/material.dart';
import 'package:cached_network_image/cached_network_image.dart';
import '../../config/theme.dart';
import '../../models/user_model.dart';
import '../../models/post_model.dart';
import '../../services/database_service.dart';
import '../../widgets/user_avatar.dart';
import '../profile/profile_screen.dart';
import '../post_detail/post_detail_screen.dart';

class SearchScreen extends StatefulWidget {
  const SearchScreen({super.key});

  @override
  State<SearchScreen> createState() => _SearchScreenState();
}

class _SearchScreenState extends State<SearchScreen> {
  final DatabaseService _dbService = DatabaseService();
  final TextEditingController _searchController = TextEditingController();
  final FocusNode _searchFocus = FocusNode();
  final List<String> _maskFamilies = const ['전체', '몽환', '시크', '장난', '비밀'];

  List<UserModel> _searchResults = [];
  List<PostModel> _explorePosts = [];
  String _selectedMaskFamily = '전체';
  bool _isSearching = false;
  bool _isLoadingExplore = true;

  @override
  void initState() {
    super.initState();
    _loadExplorePosts();
  }

  @override
  void dispose() {
    _searchController.dispose();
    _searchFocus.dispose();
    super.dispose();
  }

  Future<void> _loadExplorePosts() async {
    try {
      final posts = await _dbService.getExplorePosts();
      if (mounted) {
        setState(() {
          _explorePosts = posts;
          _isLoadingExplore = false;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _isLoadingExplore = false);
    }
  }

  Future<void> _performSearch(String query) async {
    if (query.isEmpty) {
      setState(() {
        _searchResults = [];
        _isSearching = false;
      });
      return;
    }

    setState(() => _isSearching = true);

    try {
      final results = await _dbService.searchUsers(query);
      if (mounted) {
        setState(() {
          _searchResults = results;
          _isSearching = false;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _isSearching = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('마스크 월드')),
      body: Column(
        children: [
          _buildDiscoveryHeader(),
          Expanded(
            child: _searchController.text.isNotEmpty
                ? _buildSearchResults()
                : _buildExploreGrid(),
          ),
        ],
      ),
    );
  }

  Widget _buildDiscoveryHeader() {
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 4, 16, 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            '부캐 발견',
            style: Theme.of(context).textTheme.headlineMedium?.copyWith(
              fontSize: 22,
              fontWeight: FontWeight.w800,
            ),
          ),
          const SizedBox(height: 4),
          const Text(
            '오늘의 분위기와 닮은 마스크를 찾아보세요',
            style: TextStyle(color: AppTheme.darkTextSecondary, fontSize: 13),
          ),
          const SizedBox(height: 14),
          _buildSearchField(),
          const SizedBox(height: 14),
          _buildMaskFamilyChips(),
          const SizedBox(height: 14),
          _buildActiveIdentityStrip(),
        ],
      ),
    );
  }

  Widget _buildSearchField() {
    return Container(
      height: 44,
      decoration: BoxDecoration(
        color: AppTheme.darkCard,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppTheme.darkDivider),
      ),
      child: TextField(
        controller: _searchController,
        focusNode: _searchFocus,
        onChanged: _performSearch,
        style: const TextStyle(color: AppTheme.darkTextPrimary, fontSize: 15),
        decoration: InputDecoration(
          hintText: '마스크, 부캐, 사용자 검색',
          hintStyle: const TextStyle(color: AppTheme.darkTextTertiary),
          prefixIcon: const Icon(
            Icons.search,
            color: AppTheme.darkTextTertiary,
            size: 20,
          ),
          suffixIcon: _searchController.text.isNotEmpty
              ? IconButton(
                  icon: const Icon(
                    Icons.close,
                    size: 18,
                    color: AppTheme.darkTextTertiary,
                  ),
                  onPressed: () {
                    _searchController.clear();
                    _performSearch('');
                    _searchFocus.unfocus();
                  },
                )
              : null,
          border: InputBorder.none,
          enabledBorder: InputBorder.none,
          focusedBorder: InputBorder.none,
          contentPadding: const EdgeInsets.symmetric(vertical: 11),
        ),
      ),
    );
  }

  Widget _buildMaskFamilyChips() {
    return SizedBox(
      height: 36,
      child: ListView.separated(
        scrollDirection: Axis.horizontal,
        itemCount: _maskFamilies.length,
        separatorBuilder: (context, index) => const SizedBox(width: 8),
        itemBuilder: (context, index) {
          final family = _maskFamilies[index];
          final selected = family == _selectedMaskFamily;
          return ChoiceChip(
            label: Text(family),
            selected: selected,
            onSelected: (_) => setState(() => _selectedMaskFamily = family),
            showCheckmark: false,
            labelStyle: TextStyle(
              color: selected ? Colors.white : AppTheme.darkTextSecondary,
              fontWeight: FontWeight.w600,
            ),
            selectedColor: AppTheme.primaryPurple,
            backgroundColor: AppTheme.darkCard,
            side: BorderSide(
              color: selected ? AppTheme.primaryPurple : AppTheme.darkDivider,
            ),
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(18),
            ),
          );
        },
      ),
    );
  }

  Widget _buildActiveIdentityStrip() {
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: AppTheme.darkSurface,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: AppTheme.darkDivider),
      ),
      child: Row(
        children: [
          Container(
            width: 44,
            height: 44,
            decoration: const BoxDecoration(
              shape: BoxShape.circle,
              gradient: AppTheme.storyGradient,
            ),
            child: const Icon(Icons.theater_comedy, color: Colors.white),
          ),
          const SizedBox(width: 12),
          const Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '활성 정체성',
                  style: TextStyle(
                    color: AppTheme.darkTextTertiary,
                    fontSize: 12,
                    fontWeight: FontWeight.w600,
                  ),
                ),
                SizedBox(height: 2),
                Text(
                  '낯선 마스크로 둘러보기',
                  style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
                ),
              ],
            ),
          ),
          const Icon(
            Icons.auto_awesome,
            color: AppTheme.accentOrange,
            size: 20,
          ),
        ],
      ),
    );
  }

  Widget _buildSearchResults() {
    if (_isSearching) {
      return const Center(
        child: CircularProgressIndicator(color: AppTheme.primaryPurple),
      );
    }

    if (_searchResults.isEmpty) {
      return Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.search_off, size: 60, color: AppTheme.darkTextTertiary),
            const SizedBox(height: 12),
            Text(
              '결과 없음',
              style: TextStyle(fontSize: 16, color: AppTheme.darkTextSecondary),
            ),
          ],
        ),
      );
    }

    return ListView.builder(
      itemCount: _searchResults.length,
      itemBuilder: (context, index) {
        final user = _searchResults[index];
        return ListTile(
          leading: UserAvatar(imageUrl: user.profileImageUrl, radius: 24),
          title: Text(
            user.username,
            style: const TextStyle(fontWeight: FontWeight.w600),
          ),
          subtitle: Text(
            user.displayName,
            style: TextStyle(color: AppTheme.darkTextSecondary),
          ),
          onTap: () {
            Navigator.of(context).push(
              MaterialPageRoute(
                builder: (_) => ProfileScreen(userId: user.uid),
              ),
            );
          },
        );
      },
    );
  }

  Widget _buildExploreGrid() {
    if (_isLoadingExplore) {
      return const Center(
        child: CircularProgressIndicator(color: AppTheme.primaryPurple),
      );
    }

    if (_explorePosts.isEmpty) {
      return Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ShaderMask(
              shaderCallback: (bounds) =>
                  AppTheme.storyGradient.createShader(bounds),
              child: const Icon(
                Icons.explore_outlined,
                size: 80,
                color: Colors.white,
              ),
            ),
            const SizedBox(height: 16),
            const Text(
              '탐색할 게시물이 없습니다',
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600),
            ),
          ],
        ),
      );
    }

    return CustomScrollView(
      slivers: [
        SliverPadding(
          padding: const EdgeInsets.fromLTRB(16, 2, 16, 10),
          sliver: SliverToBoxAdapter(
            child: Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                const Text(
                  '마스크 피드',
                  style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800),
                ),
                Text(
                  _selectedMaskFamily,
                  style: const TextStyle(
                    color: AppTheme.darkTextTertiary,
                    fontSize: 12,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ],
            ),
          ),
        ),
        SliverPadding(
          padding: const EdgeInsets.all(2),
          sliver: SliverGrid(
            gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
              crossAxisCount: 3,
              crossAxisSpacing: 2,
              mainAxisSpacing: 2,
            ),
            delegate: SliverChildBuilderDelegate((context, index) {
              final post = _explorePosts[index];
              return GestureDetector(
                onTap: () {
                  Navigator.of(context).push(
                    MaterialPageRoute(
                      builder: (_) => PostDetailScreen(post: post),
                    ),
                  );
                },
                child: CachedNetworkImage(
                  imageUrl: post.imageUrl,
                  fit: BoxFit.cover,
                  placeholder: (context, url) =>
                      Container(color: AppTheme.darkCard),
                  errorWidget: (context, url, error) => Container(
                    color: AppTheme.darkCard,
                    child: const Icon(
                      Icons.broken_image,
                      color: AppTheme.darkTextTertiary,
                    ),
                  ),
                ),
              );
            }, childCount: _explorePosts.length),
          ),
        ),
      ],
    );
  }
}
