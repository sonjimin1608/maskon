import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../config/theme.dart';
import '../../providers/auth_provider.dart';
import '../../widgets/user_avatar.dart';

class EditProfileScreen extends StatefulWidget {
  const EditProfileScreen({super.key});
  @override
  State<EditProfileScreen> createState() => _EditProfileScreenState();
}

class _EditProfileScreenState extends State<EditProfileScreen> {
  final _nicknameCtrl = TextEditingController();
  final _bioCtrl = TextEditingController();
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    final auth = context.read<AuthProvider>();
    final user = auth.user;
    if (user != null) {
      _nicknameCtrl.text = _stripHandlePrefix(auth.activeHandle);
      _bioCtrl.text = user.bio;
    }
  }

  @override
  void dispose() {
    _nicknameCtrl.dispose();
    _bioCtrl.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    setState(() => _saving = true);
    try {
      final auth = context.read<AuthProvider>();
      await auth.updateActiveIdentityHandle(_nicknameCtrl.text.trim());
      await auth.updateProfile(bio: _bioCtrl.text.trim());
      if (mounted) {
        Navigator.pop(context, true);
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text('오류: $e')));
      }
    }
    if (mounted) setState(() => _saving = false);
  }

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthProvider>();
    final user = auth.user;
    final activeProfileImage = auth.activeIdentity?.profileImageUrl.trim();
    final profileImageUrl =
        activeProfileImage != null && activeProfileImage.isNotEmpty
        ? activeProfileImage
        : user?.profileImageUrl ?? '';
    return Scaffold(
      appBar: AppBar(
        title: const Text(
          '프로필 편집',
          style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600),
        ),
        actions: [
          TextButton(
            onPressed: _saving ? null : _save,
            child: _saving
                ? const SizedBox(
                    width: 20,
                    height: 20,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Text(
                    '완료',
                    style: TextStyle(
                      color: AppTheme.primaryPurple,
                      fontWeight: FontWeight.w600,
                      fontSize: 16,
                    ),
                  ),
          ),
        ],
      ),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        child: Column(
          children: [
            UserAvatar(imageUrl: profileImageUrl, radius: 48),
            const SizedBox(height: 32),
            TextField(
              controller: _nicknameCtrl,
              style: const TextStyle(color: AppTheme.textOnLight),
              decoration: const InputDecoration(
                labelText: '닉네임',
                labelStyle: TextStyle(color: AppTheme.textOnLightMut),
              ),
            ),
            const SizedBox(height: 16),
            TextField(
              controller: _bioCtrl,
              maxLines: 3,
              style: const TextStyle(color: AppTheme.textOnLight),
              decoration: const InputDecoration(
                labelText: '소개',
                labelStyle: TextStyle(color: AppTheme.textOnLightMut),
              ),
            ),
          ],
        ),
      ),
    );
  }

  String _stripHandlePrefix(String handle) {
    return handle.trim().replaceFirst(RegExp(r'^@+'), '');
  }
}
