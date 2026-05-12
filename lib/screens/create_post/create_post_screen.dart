import 'dart:io';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'package:image_picker/image_picker.dart';
import '../camera/custom_camera_screen.dart';
import 'package:uuid/uuid.dart';
import '../../config/theme.dart';
import '../../models/post_model.dart';
import '../../providers/auth_provider.dart';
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
  File? _image;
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
      setState(() => _image = File(f.path));
    }
  }

  Future<void> _pickCamera() async {
    final File? f = await Navigator.of(context).push<File?>(
      MaterialPageRoute(builder: (_) => const CustomCameraScreen()),
    );
    if (f != null) {
      setState(() => _image = f);
    }
  }

  Future<void> _post() async {
    if (_image == null) return;
    setState(() => _posting = true);
    String? uploadedImageUrl;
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

      uploadedImageUrl = await _storageService.uploadPostImage(
        userId: user.uid,
        imageFile: _image!,
      );
      final id = const Uuid().v4();
      await _dbService.createPost(
        PostModel(
          postId: id,
          userId: user.uid,
          username: user.username,
          userProfileUrl: user.profileImageUrl,
          imageUrl: uploadedImageUrl,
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
      if (uploadedImageUrl != null) {
        await _storageService.deleteImage(uploadedImageUrl);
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
            onPressed: (_image != null && !_posting) ? _post : null,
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
                      color: _image != null
                          ? AppTheme.primaryPurple
                          : AppTheme.darkTextTertiary,
                    ),
                  ),
          ),
        ],
      ),
      body: _image == null ? _pickerUi() : _editorUi(),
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
                  '마스크 스튜디오에서 고른 분위기를 피드에 올릴 순간으로 이어갑니다.',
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
      ],
    ),
  );

  Widget _editorUi() => SingleChildScrollView(
    child: Column(
      children: [
        AspectRatio(
          aspectRatio: 1,
          child: Stack(
            children: [
              Image.file(
                _image!,
                width: double.infinity,
                height: double.infinity,
                fit: BoxFit.cover,
              ),
              Positioned(
                top: 12,
                right: 12,
                child: GestureDetector(
                  onTap: () => setState(() => _image = null),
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
