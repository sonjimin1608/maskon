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
          '새 게시물',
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

  Widget _pickerUi() => Center(
    child: Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        ShaderMask(
          shaderCallback: (b) => AppTheme.storyGradient.createShader(b),
          child: const Icon(
            Icons.add_photo_alternate_outlined,
            size: 100,
            color: Colors.white,
          ),
        ),
        const SizedBox(height: 24),
        const Text(
          '사진을 선택하세요',
          style: TextStyle(fontSize: 22, fontWeight: FontWeight.w600),
        ),
        const SizedBox(height: 32),
        SizedBox(
          width: 240,
          height: 48,
          child: DecoratedBox(
            decoration: BoxDecoration(
              gradient: AppTheme.storyGradient,
              borderRadius: BorderRadius.circular(12),
            ),
            child: ElevatedButton.icon(
              onPressed: _pickGallery,
              icon: const Icon(
                Icons.photo_library_outlined,
                color: Colors.white,
              ),
              label: const Text(
                '갤러리에서 선택',
                style: TextStyle(
                  color: Colors.white,
                  fontWeight: FontWeight.w600,
                ),
              ),
              style: ElevatedButton.styleFrom(
                backgroundColor: Colors.transparent,
                shadowColor: Colors.transparent,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(12),
                ),
              ),
            ),
          ),
        ),
        const SizedBox(height: 16),
        SizedBox(
          width: 240,
          height: 48,
          child: OutlinedButton.icon(
            onPressed: _pickCamera,
            icon: const Icon(Icons.camera_alt_outlined),
            label: const Text(
              '카메라로 촬영',
              style: TextStyle(fontWeight: FontWeight.w600),
            ),
            style: OutlinedButton.styleFrom(
              foregroundColor: AppTheme.darkTextPrimary,
              side: const BorderSide(color: AppTheme.darkDivider),
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(12),
              ),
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
          padding: const EdgeInsets.all(16),
          child: TextField(
            controller: _captionCtrl,
            maxLines: 5,
            minLines: 3,
            style: const TextStyle(color: AppTheme.darkTextPrimary),
            decoration: const InputDecoration(
              hintText: '문구를 입력하세요...',
              border: InputBorder.none,
              enabledBorder: InputBorder.none,
              focusedBorder: InputBorder.none,
            ),
          ),
        ),
      ],
    ),
  );
}
