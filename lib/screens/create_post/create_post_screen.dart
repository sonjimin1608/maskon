import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';
import 'package:provider/provider.dart';
import 'package:uuid/uuid.dart';
import 'package:video_player/video_player.dart';
import 'package:video_thumbnail/video_thumbnail.dart';

import '../../config/theme.dart';
import '../../models/post_model.dart';
import '../../models/user_model.dart';
import '../../providers/auth_provider.dart';
import '../../services/active_mask_service.dart';
import '../../services/database_service.dart';
import '../../services/storage_service.dart';
import '../camera/custom_camera_screen.dart';

class CreatePostScreen extends StatefulWidget {
  const CreatePostScreen({
    super.key,
    this.initialMedia,
    this.initialMediaType = PostMediaType.image,
  });

  factory CreatePostScreen.fromCameraResult(CustomCameraResult result) {
    return CreatePostScreen(
      initialMedia: result.file,
      initialMediaType: result.mediaType == CustomCameraMediaType.video
          ? PostMediaType.video
          : PostMediaType.image,
    );
  }

  final File? initialMedia;
  final PostMediaType initialMediaType;

  @override
  State<CreatePostScreen> createState() => _CreatePostScreenState();
}

class _CreatePostScreenState extends State<CreatePostScreen> {
  static const List<int> _thumbnailTimeCandidatesMs = <int>[500, 1000, 1500, 0];

  final _captionCtrl = TextEditingController();
  final _picker = ImagePicker();
  final _dbService = DatabaseService();
  final _storageService = StorageService();

  File? _media;
  PostMediaType _mediaType = PostMediaType.image;
  bool _posting = false;
  late final bool _openedWithInitialMedia;

  @override
  void initState() {
    super.initState();
    _media = widget.initialMedia;
    _openedWithInitialMedia = _media != null;
    if (_media != null) {
      _mediaType = widget.initialMediaType;
    }
  }

  @override
  void dispose() {
    unawaited(_deleteNativeCameraCacheFile(_media));
    _captionCtrl.dispose();
    super.dispose();
  }

  Future<void> _pickGallery() async {
    final f = await _picker.pickImage(
      source: ImageSource.gallery,
      maxWidth: 1080,
      imageQuality: 85,
    );
    if (f != null) {
      _setMedia(File(f.path), PostMediaType.image);
    }
  }

  Future<void> _pickVideoGallery() async {
    final f = await _picker.pickVideo(source: ImageSource.gallery);
    if (f != null) {
      _setMedia(File(f.path), PostMediaType.video);
    }
  }

  Future<void> _pickCamera() async {
    final auth = context.read<AuthProvider>();
    final activeMask = auth.activeFixedMask;
    if (!auth.hasActiveMask || activeMask == null) {
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(const SnackBar(content: Text('먼저 고정 마스크를 생성해 주세요.')));
      return;
    }

    late final ActiveMaskRuntime runtime;
    try {
      runtime = await ActiveMaskService().resolveActiveMask(activeMask);
    } on ActiveMaskException catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(SnackBar(content: Text(e.message)));
      return;
    } catch (_) {
      if (!mounted) return;
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(const SnackBar(content: Text('고정 마스크를 불러오지 못했습니다.')));
      return;
    }
    if (!mounted) return;

    final CustomCameraResult? result = await Navigator.of(context)
        .push<CustomCameraResult>(
          MaterialPageRoute(
            builder: (_) => CustomCameraScreen(
              maskId: runtime.maskId,
              localBundleDir: runtime.localBundleDir,
            ),
          ),
        );
    if (!mounted || result == null) return;
    _setMedia(
      result.file,
      result.mediaType == CustomCameraMediaType.video
          ? PostMediaType.video
          : PostMediaType.image,
    );
  }

  void _setMedia(File? media, PostMediaType mediaType) {
    final previous = _media;
    setState(() {
      _media = media;
      _mediaType = mediaType;
    });
    if (previous?.path != media?.path) {
      unawaited(_deleteNativeCameraCacheFile(previous));
    }
  }

  void _discardMedia() {
    if (_openedWithInitialMedia) {
      unawaited(_deleteNativeCameraCacheFile(_media));
      Navigator.pop(context);
      return;
    }
    _setMedia(null, PostMediaType.image);
  }

  Future<void> _close() async {
    await _deleteNativeCameraCacheFile(_media);
    if (!mounted) return;
    Navigator.pop(context);
  }

  Future<void> _post() async {
    final media = _media;
    if (media == null) return;

    setState(() => _posting = true);
    String? uploadedMediaUrl;
    String? uploadedThumbnailUrl;
    try {
      final user = context.read<AuthProvider>().user;
      if (user == null) {
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('로그인이 필요합니다. 다시 로그인해 주세요.')),
          );
        }
        return;
      }
      final postAuthor = _PostAuthorIdentity.from(
        activeIdentity: context.read<AuthProvider>().activeIdentity,
        fallbackUsername: user.username,
        fallbackProfileImageUrl: user.profileImageUrl,
      );

      if (_mediaType == PostMediaType.video) {
        uploadedThumbnailUrl = await _uploadVideoThumbnail(user.uid, media);
        if (uploadedThumbnailUrl == null || uploadedThumbnailUrl.isEmpty) {
          throw const StorageServiceException(
            'Video thumbnail could not be generated. Please try again.',
          );
        }
        uploadedMediaUrl = await _storageService.uploadPostVideo(
          userId: user.uid,
          videoFile: media,
        );
      } else {
        uploadedMediaUrl = await _storageService.uploadPostImage(
          userId: user.uid,
          imageFile: media,
        );
      }

      final id = const Uuid().v4();
      await _dbService.createPost(
        PostModel(
          postId: id,
          userId: user.uid,
          username: user.username,
          authorIdentityId: postAuthor.id,
          authorHandle: postAuthor.handle,
          userProfileUrl: postAuthor.profileImageUrl,
          imageUrl: uploadedMediaUrl,
          thumbnailUrl: uploadedThumbnailUrl ?? '',
          mediaType: _mediaType,
          caption: _captionCtrl.text.trim(),
          createdAt: DateTime.now(),
        ),
      );
      await _deleteNativeCameraCacheFile(media);
      if (mounted) {
        Navigator.pop(context);
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(const SnackBar(content: Text('게시물이 공유되었습니다.')));
      }
    } catch (e) {
      if (uploadedMediaUrl != null) {
        await _storageService.deleteImage(uploadedMediaUrl);
      }
      if (uploadedThumbnailUrl != null) {
        await _storageService.deleteImage(uploadedThumbnailUrl);
      }
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text('오류: $e')));
      }
    } finally {
      if (mounted) {
        setState(() => _posting = false);
      }
    }
  }

  Future<String?> _uploadVideoThumbnail(String userId, File videoFile) async {
    final tempDir = await getTemporaryDirectory();
    for (final timeMs in _thumbnailTimeCandidatesMs) {
      final thumbnailPath = p.join(
        tempDir.path,
        'maskon_video_thumb_${DateTime.now().millisecondsSinceEpoch}_$timeMs.jpg',
      );
      final String? generatedPath;
      try {
        generatedPath = await VideoThumbnail.thumbnailFile(
          video: videoFile.path,
          thumbnailPath: thumbnailPath,
          imageFormat: ImageFormat.JPEG,
          maxWidth: 720,
          timeMs: timeMs,
          quality: 75,
        );
      } catch (e, stackTrace) {
        final partialFile = File(thumbnailPath);
        if (await partialFile.exists()) {
          await partialFile.delete();
        }
        debugPrint('Video thumbnail generation failed at ${timeMs}ms: $e');
        debugPrintStack(stackTrace: stackTrace);
        continue;
      }
      if (generatedPath == null) {
        debugPrint('Video thumbnail generation returned null at ${timeMs}ms.');
        continue;
      }
      final thumbnailFile = File(generatedPath);
      try {
        if (!await thumbnailFile.exists()) {
          debugPrint('Video thumbnail file was not created at ${timeMs}ms.');
          continue;
        }
        if (await thumbnailFile.length() <= 0) {
          debugPrint('Video thumbnail file was empty at ${timeMs}ms.');
          continue;
        }
        return await _storageService.uploadPostImage(
          userId: userId,
          imageFile: thumbnailFile,
        );
      } catch (e, stackTrace) {
        debugPrint('Video thumbnail upload failed at ${timeMs}ms: $e');
        debugPrintStack(stackTrace: stackTrace);
        rethrow;
      } finally {
        if (await thumbnailFile.exists()) {
          await thumbnailFile.delete();
        }
      }
    }
    return null;
  }

  bool _isNativeCameraCacheFile(File? file) {
    if (file == null) return false;
    final name = p.basename(file.path);
    return name.startsWith('maskon_capture_') ||
        name.startsWith('maskon_record_');
  }

  Future<void> _deleteNativeCameraCacheFile(File? file) async {
    if (!_isNativeCameraCacheFile(file)) return;
    try {
      if (await file!.exists()) {
        await file.delete();
      }
    } catch (e) {
      debugPrint('Unable to delete native camera cache file: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        leading: IconButton(
          icon: const Icon(Icons.close, size: 28),
          onPressed: _posting ? null : _close,
        ),
        title: const Text(
          '장면 공유',
          style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600),
        ),
        actions: [
          TextButton(
            onPressed: (_media != null && !_posting) ? _post : null,
            child: _posting
                ? const SizedBox(
                    width: 20,
                    height: 20,
                    child: CircularProgressIndicator(
                      strokeWidth: 2,
                      color: AppTheme.primaryPurple,
                    ),
                  )
                : Text(
                    '공유',
                    style: TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.w700,
                      color: _media != null
                          ? AppTheme.primaryPurple
                          : AppTheme.darkTextTertiary,
                    ),
                  ),
          ),
        ],
      ),
      body: _media == null ? _pickerUi() : _editorUi(),
    );
  }

  Widget _pickerUi() => Padding(
    padding: const EdgeInsets.all(20),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Expanded(
          child: Container(
            padding: const EdgeInsets.all(22),
            decoration: BoxDecoration(
              color: AppTheme.darkSurface,
              borderRadius: BorderRadius.circular(28),
              border: Border.all(color: Colors.white.withValues(alpha: 0.08)),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Container(
                  width: 56,
                  height: 56,
                  decoration: BoxDecoration(
                    gradient: AppTheme.maskGradient,
                    borderRadius: BorderRadius.circular(18),
                  ),
                  child: const Icon(
                    Icons.face_retouching_natural,
                    color: Colors.white,
                  ),
                ),
                const Spacer(),
                const Text(
                  '착용한 얼굴로\n보여줄 장면을 고르세요',
                  style: TextStyle(
                    fontSize: 28,
                    fontWeight: FontWeight.w900,
                    height: 1.15,
                  ),
                ),
                const SizedBox(height: 12),
                Text(
                  '내 고정 마스크로 남긴 순간을 피드에 올립니다.',
                  style: TextStyle(
                    color: AppTheme.darkTextSecondary,
                    fontSize: 14,
                    height: 1.45,
                  ),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),
        FilledButton.icon(
          onPressed: _pickCamera,
          icon: const Icon(Icons.camera_alt_outlined),
          label: const Text('지금 촬영하기'),
          style: FilledButton.styleFrom(
            backgroundColor: AppTheme.maskTeal,
            foregroundColor: Colors.black,
            minimumSize: const Size.fromHeight(54),
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(16),
            ),
          ),
        ),
        const SizedBox(height: 12),
        OutlinedButton.icon(
          onPressed: _pickGallery,
          icon: const Icon(Icons.photo_library_outlined),
          label: const Text('갤러리에서 장면 고르기'),
          style: OutlinedButton.styleFrom(
            foregroundColor: AppTheme.darkTextPrimary,
            minimumSize: const Size.fromHeight(54),
            side: const BorderSide(color: AppTheme.darkDivider),
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(16),
            ),
          ),
        ),
        const SizedBox(height: 12),
        OutlinedButton.icon(
          onPressed: _pickVideoGallery,
          icon: const Icon(Icons.video_library_outlined),
          label: const Text('갤러리에서 영상 고르기'),
          style: OutlinedButton.styleFrom(
            foregroundColor: AppTheme.darkTextPrimary,
            minimumSize: const Size.fromHeight(54),
            side: const BorderSide(color: AppTheme.darkDivider),
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(16),
            ),
          ),
        ),
      ],
    ),
  );

  Widget _editorUi() => SingleChildScrollView(
    child: Column(
      children: [
        AspectRatio(
          aspectRatio: 4 / 5,
          child: Stack(
            children: [
              _mediaType == PostMediaType.video
                  ? _SelectedVideoPreview(
                      key: ValueKey(_media!.path),
                      file: _media!,
                    )
                  : Image.file(
                      _media!,
                      width: double.infinity,
                      height: double.infinity,
                      fit: BoxFit.cover,
                    ),
              Positioned(
                top: 12,
                right: 12,
                child: GestureDetector(
                  onTap: _discardMedia,
                  child: Container(
                    padding: const EdgeInsets.all(8),
                    decoration: const BoxDecoration(
                      color: Colors.black54,
                      shape: BoxShape.circle,
                    ),
                    child: const Icon(
                      Icons.close,
                      color: Colors.white,
                      size: 20,
                    ),
                  ),
                ),
              ),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.all(18),
          child: Container(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 16),
            decoration: BoxDecoration(
              color: AppTheme.darkSurface,
              borderRadius: BorderRadius.circular(20),
            ),
            child: TextField(
              controller: _captionCtrl,
              maxLines: 5,
              minLines: 3,
              style: const TextStyle(color: AppTheme.darkTextPrimary),
              decoration: InputDecoration(
                hintText: '이 얼굴로 어떤 순간을 남길까요?',
                hintStyle: TextStyle(color: AppTheme.darkTextTertiary),
                border: InputBorder.none,
                enabledBorder: InputBorder.none,
                focusedBorder: InputBorder.none,
              ),
            ),
          ),
        ),
      ],
    ),
  );
}

class _PostAuthorIdentity {
  const _PostAuthorIdentity({
    this.id,
    required this.handle,
    required this.profileImageUrl,
  });

  final String? id;
  final String handle;
  final String profileImageUrl;

  factory _PostAuthorIdentity.from({
    required MaskIdentityModel? activeIdentity,
    required String fallbackUsername,
    required String fallbackProfileImageUrl,
  }) {
    final activeHandle = activeIdentity?.handle.trim();
    final activeProfileImageUrl = activeIdentity?.profileImageUrl.trim();
    return _PostAuthorIdentity(
      id: activeIdentity?.id,
      handle: activeHandle != null && activeHandle.isNotEmpty
          ? activeHandle
          : fallbackUsername,
      profileImageUrl:
          activeProfileImageUrl != null && activeProfileImageUrl.isNotEmpty
          ? activeProfileImageUrl
          : fallbackProfileImageUrl,
    );
  }
}

class _SelectedVideoPreview extends StatefulWidget {
  const _SelectedVideoPreview({super.key, required this.file});

  final File file;

  @override
  State<_SelectedVideoPreview> createState() => _SelectedVideoPreviewState();
}

class _SelectedVideoPreviewState extends State<_SelectedVideoPreview> {
  late final VideoPlayerController _controller;

  @override
  void initState() {
    super.initState();
    _controller = VideoPlayerController.file(widget.file)
      ..setLooping(true)
      ..initialize().then((_) {
        if (mounted) setState(() {});
      });
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _togglePlay() {
    if (!_controller.value.isInitialized) {
      return;
    }
    setState(() {
      if (_controller.value.isPlaying) {
        _controller.pause();
      } else {
        _controller.play();
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    if (!_controller.value.isInitialized) {
      return const ColoredBox(
        color: Colors.black,
        child: Center(
          child: CircularProgressIndicator(
            strokeWidth: 2,
            color: AppTheme.primaryPurple,
          ),
        ),
      );
    }

    return GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTap: _togglePlay,
      child: Stack(
        fit: StackFit.expand,
        children: [
          FittedBox(
            fit: BoxFit.cover,
            child: SizedBox(
              width: _controller.value.size.width,
              height: _controller.value.size.height,
              child: VideoPlayer(_controller),
            ),
          ),
          if (!_controller.value.isPlaying)
            const Center(
              child: Icon(
                Icons.play_circle_fill,
                color: Colors.white,
                size: 64,
              ),
            ),
        ],
      ),
    );
  }
}
