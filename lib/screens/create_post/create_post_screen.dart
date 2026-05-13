import 'dart:io';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'package:image_picker/image_picker.dart';
import 'package:path_provider/path_provider.dart';
import 'package:video_player/video_player.dart';
import 'package:video_thumbnail/video_thumbnail.dart';
import '../camera/custom_camera_screen.dart';
import 'package:uuid/uuid.dart';
import '../../config/theme.dart';
import '../../models/post_model.dart';
import '../../providers/auth_provider.dart';
import '../../services/active_mask_service.dart';
import '../../services/database_service.dart';
import '../../services/storage_service.dart';

class CreatePostScreen extends StatefulWidget {
  const CreatePostScreen({super.key});
  @override
  State<CreatePostScreen> createState() => _CreatePostScreenState();
}

class _CreatePostScreenState extends State<CreatePostScreen> {
  final _captionCtrl = TextEditingController();
  final _picker = ImagePicker();
  final _dbService = DatabaseService();
  final _storageService = StorageService();
  File? _media;
  File? _thumbnail;
  PostMediaType _mediaType = PostMediaType.image;
  bool _posting = false;

  @override
  void dispose() {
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
    if (!mounted) return;
    if (result != null) {
      _setMedia(
        result.file,
        result.mediaType == CustomCameraMediaType.video
            ? PostMediaType.video
            : PostMediaType.image,
      );
    }
  }

  void _setMedia(File? media, PostMediaType mediaType) {
    setState(() {
      _media = media;
      _mediaType = mediaType;
      _thumbnail = null;
    });
    if (media != null && mediaType == PostMediaType.video) {
      _createVideoThumbnail(media);
    }
  }

  Future<void> _createVideoThumbnail(File videoFile) async {
    try {
      final tempDir = await getTemporaryDirectory();
      final thumbnailPath = await VideoThumbnail.thumbnailFile(
        video: videoFile.path,
        thumbnailPath: tempDir.path,
        imageFormat: ImageFormat.JPEG,
        maxWidth: 1080,
        maxHeight: 1350,
        quality: 88,
      );
      if (!mounted || _media?.path != videoFile.path || thumbnailPath == null) {
        return;
      }
      setState(() => _thumbnail = File(thumbnailPath));
    } catch (_) {
      if (mounted && _media?.path == videoFile.path) {
        setState(() => _thumbnail = null);
      }
    }
  }

  Future<void> _post() async {
    if (_media == null) return;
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

      if (_mediaType == PostMediaType.video && _thumbnail == null) {
        await _createVideoThumbnail(_media!);
        if (_thumbnail == null) {
          if (mounted) {
            ScaffoldMessenger.of(context).showSnackBar(
              const SnackBar(content: Text('영상 썸네일을 만들지 못했습니다. 다시 시도해 주세요.')),
            );
          }
          return;
        }
      }

      uploadedMediaUrl = _mediaType == PostMediaType.video
          ? await _storageService.uploadPostVideo(
              userId: user.uid,
              videoFile: _media!,
            )
          : await _storageService.uploadPostImage(
              userId: user.uid,
              imageFile: _media!,
            );
      if (_mediaType == PostMediaType.video && _thumbnail != null) {
        uploadedThumbnailUrl = await _storageService.uploadPostImage(
          userId: user.uid,
          imageFile: _thumbnail!,
        );
      }
      final id = const Uuid().v4();
      await _dbService.createPost(
        PostModel(
          postId: id,
          userId: user.uid,
          username: user.username,
          userProfileUrl: user.profileImageUrl,
          imageUrl: uploadedMediaUrl,
          thumbnailUrl: uploadedThumbnailUrl ?? '',
          mediaType: _mediaType,
          caption: _captionCtrl.text.trim(),
          createdAt: DateTime.now(),
        ),
      );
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

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        leading: IconButton(
          icon: const Icon(Icons.close, size: 28),
          onPressed: () => Navigator.pop(context),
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
                  onTap: () => _setMedia(null, PostMediaType.image),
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
