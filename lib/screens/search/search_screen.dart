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

  List<UserModel> _searchResults = [];
  List<PostModel> _explorePosts = [];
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
      appBar: AppBar(
        title: Container(
          height: 40,
          decoration: BoxDecoration(
            color: AppTheme.darkCard,
            borderRadius: BorderRadius.circular(12),
          ),
          child: TextField(
            controller: _searchController,
            focusNode: _searchFocus,
            onChanged: _performSearch,
            style: const TextStyle(color: AppTheme.darkTextPrimary, fontSize: 15),
            decoration: InputDecoration(
              hintText: '검색',
              hintStyle: const TextStyle(color: AppTheme.darkTextTertiary),
              prefixIcon: const Icon(Icons.search, color: AppTheme.darkTextTertiary, size: 20),
              suffixIcon: _searchController.text.isNotEmpty
                  ? IconButton(
                      icon: const Icon(Icons.close, size: 18, color: AppTheme.darkTextTertiary),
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
              contentPadding: const EdgeInsets.symmetric(vertical: 10),
            ),
          ),
        ),
      ),
      body: _searchController.text.isNotEmpty
          ? _buildSearchResults()
          : _buildExploreGrid(),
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
              style: TextStyle(
                fontSize: 16,
                color: AppTheme.darkTextSecondary,
              ),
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
              child: const Icon(Icons.explore_outlined, size: 80, color: Colors.white),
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

    return GridView.builder(
      padding: const EdgeInsets.all(2),
      gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
        crossAxisCount: 3,
        crossAxisSpacing: 2,
        mainAxisSpacing: 2,
      ),
      itemCount: _explorePosts.length,
      itemBuilder: (context, index) {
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
            placeholder: (context, url) => Container(
              color: AppTheme.darkCard,
            ),
            errorWidget: (context, url, error) => Container(
              color: AppTheme.darkCard,
              child: const Icon(Icons.broken_image, color: AppTheme.darkTextTertiary),
            ),
          ),
        );
      },
    );
  }
}
