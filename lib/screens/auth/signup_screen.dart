import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:provider/provider.dart';

import '../../config/theme.dart';
import '../../providers/auth_provider.dart';
import '../../services/gemini_image_sheet_client.dart';
import '../../services/mask_prompt_selection_builder.dart';
import '../../widgets/mask_preference_picker.dart';
import 'required_mask_creation_screen.dart';

class SignupScreen extends StatefulWidget {
  const SignupScreen({super.key});

  @override
  State<SignupScreen> createState() => _SignupScreenState();
}

class _SignupScreenState extends State<SignupScreen> {
  final _formKey = GlobalKey<FormState>();
  final _emailController = TextEditingController();
  final _passwordController = TextEditingController();
  final _usernameController = TextEditingController();
  final _displayNameController = TextEditingController();
  final Map<String, String> _selectedPromptOptionIds = {};
  bool _obscurePassword = true;
  int _step = 0;
  String? _categoryErrorMessage;

  @override
  void dispose() {
    _emailController.dispose();
    _passwordController.dispose();
    _usernameController.dispose();
    _displayNameController.dispose();
    super.dispose();
  }

  Future<void> _handleSignup() async {
    if (!_formKey.currentState!.validate()) return;
    final selection = buildMaskPromptSelectionFromOptionIds(
      _selectedPromptOptionIds,
    );
    if (selection == null) {
      setState(() {
        _categoryErrorMessage = _missingPromptCategoryMessage();
      });
      return;
    }
    final authProvider = context.read<AuthProvider>();
    final success = await authProvider.signUp(
      email: _emailController.text.trim(),
      password: _passwordController.text,
      username: _usernameController.text.trim(),
      displayName: _displayNameController.text.trim(),
    );
    if (success && mounted) {
      Navigator.of(context).pushReplacement(
        MaterialPageRoute<void>(
          builder: (_) =>
              RequiredMaskCreationScreen(initialSelection: selection),
        ),
      );
    }
  }

  void _goNext() {
    if (!_formKey.currentState!.validate()) return;
    setState(() => _step = 1);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppTheme.shell,
      appBar: AppBar(
        backgroundColor: AppTheme.shell,
        elevation: 0,
        scrolledUnderElevation: 0,
        leading: IconButton(
          icon: const Icon(
            Icons.arrow_back_ios_new,
            color: AppTheme.textOnLight,
            size: 20,
          ),
          onPressed: () {
            if (_step == 1) {
              setState(() => _step = 0);
              return;
            }
            Navigator.pop(context);
          },
        ),
      ),
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.symmetric(horizontal: 28),
          child: Form(
            key: _formKey,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.center,
              children: [
                const SizedBox(height: 12),
                // gradient ring with avatar glyph
                Container(
                  width: 80,
                  height: 80,
                  padding: const EdgeInsets.all(3),
                  decoration: const BoxDecoration(
                    shape: BoxShape.circle,
                    gradient: LinearGradient(
                      colors: [AppTheme.pink, AppTheme.cyan],
                      begin: Alignment.topLeft,
                      end: Alignment.bottomRight,
                    ),
                    boxShadow: [
                      BoxShadow(
                        color: AppTheme.glowPink,
                        blurRadius: 18,
                        spreadRadius: -6,
                      ),
                    ],
                  ),
                  child: Container(
                    decoration: const BoxDecoration(
                      shape: BoxShape.circle,
                      color: AppTheme.cardBg,
                    ),
                    child: const Icon(
                      Icons.person_add_alt_1_rounded,
                      color: AppTheme.textOnLight,
                      size: 32,
                    ),
                  ),
                ),
                const SizedBox(height: 14),
                Text(
                  '새 계정 만들기',
                  style: GoogleFonts.notoSansKr(
                    color: AppTheme.textOnLight,
                    fontSize: 22,
                    fontWeight: FontWeight.w700,
                    letterSpacing: -0.4,
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  '나만의 고정 마스크로 첫 장면을 남겨보세요.',
                  textAlign: TextAlign.center,
                  style: GoogleFonts.notoSansKr(
                    fontSize: 13.5,
                    color: AppTheme.textOnLightMut,
                    height: 1.5,
                    fontWeight: FontWeight.w500,
                  ),
                ),
                const SizedBox(height: 28),
                if (_step == 0) ...[
                  _AuthField(
                    controller: _emailController,
                    keyboardType: TextInputType.emailAddress,
                    hintText: '이메일',
                    icon: Icons.email_outlined,
                    validator: (v) {
                      if (v == null || v.isEmpty) return '이메일을 입력해주세요.';
                      if (!v.contains('@')) return '유효한 이메일을 입력해주세요.';
                      return null;
                    },
                  ),
                  const SizedBox(height: 12),
                  _AuthField(
                    controller: _displayNameController,
                    hintText: '이름',
                    icon: Icons.badge_outlined,
                    validator: (v) =>
                        (v == null || v.isEmpty) ? '이름을 입력해주세요.' : null,
                  ),
                  const SizedBox(height: 12),
                  _AuthField(
                    controller: _usernameController,
                    hintText: '사용자 이름',
                    icon: Icons.alternate_email,
                    validator: (v) {
                      if (v == null || v.isEmpty) return '사용자 이름을 입력해주세요.';
                      if (v.length < 3) return '사용자 이름은 3자 이상이어야 합니다.';
                      if (!RegExp(r'^[a-zA-Z0-9._]+$').hasMatch(v)) {
                        return '영문, 숫자, 마침표, 밑줄만 사용 가능합니다.';
                      }
                      return null;
                    },
                  ),
                  const SizedBox(height: 12),
                  _AuthField(
                    controller: _passwordController,
                    obscureText: _obscurePassword,
                    hintText: '비밀번호',
                    icon: Icons.lock_outline,
                    suffix: IconButton(
                      icon: Icon(
                        _obscurePassword
                            ? Icons.visibility_off_outlined
                            : Icons.visibility_outlined,
                        color: AppTheme.textOnLightMut,
                      ),
                      onPressed: () =>
                          setState(() => _obscurePassword = !_obscurePassword),
                    ),
                    validator: (v) {
                      if (v == null || v.isEmpty) return '비밀번호를 입력해주세요.';
                      if (v.length < 6) return '비밀번호는 6자 이상이어야 합니다.';
                      return null;
                    },
                  ),
                ] else
                  MaskPreferencePicker(
                    selectedOptionIds: _selectedPromptOptionIds,
                    onSelected: (categoryId, optionId) {
                      setState(() {
                        _selectedPromptOptionIds[categoryId] = optionId;
                        _categoryErrorMessage = null;
                      });
                    },
                  ),
                _AuthErrorBanner(message: _categoryErrorMessage),
                const SizedBox(height: 22),
                Consumer<AuthProvider>(
                  builder: (context, auth, _) {
                    final busy = auth.isLoading;
                    return SizedBox(
                      width: double.infinity,
                      height: 52,
                      child: DecoratedBox(
                        decoration: BoxDecoration(
                          gradient: const LinearGradient(
                            colors: [AppTheme.pink, AppTheme.cyan],
                            begin: Alignment.topLeft,
                            end: Alignment.bottomRight,
                          ),
                          borderRadius: BorderRadius.circular(16),
                          boxShadow: const [
                            BoxShadow(
                              color: AppTheme.glowPink,
                              blurRadius: 18,
                              offset: Offset(0, 8),
                              spreadRadius: -6,
                            ),
                          ],
                        ),
                        child: ElevatedButton(
                          onPressed: busy
                              ? null
                              : _step == 0
                              ? _goNext
                              : _handleSignup,
                          style: ElevatedButton.styleFrom(
                            backgroundColor: Colors.transparent,
                            shadowColor: Colors.transparent,
                            shape: RoundedRectangleBorder(
                              borderRadius: BorderRadius.circular(16),
                            ),
                          ),
                          child: busy
                              ? const SizedBox(
                                  width: 22,
                                  height: 22,
                                  child: CircularProgressIndicator(
                                    strokeWidth: 2,
                                    color: Colors.white,
                                  ),
                                )
                              : Text(
                                  _step == 0 ? '다음' : '가입하고 마스크 만들기',
                                  style: GoogleFonts.notoSansKr(
                                    fontSize: 15,
                                    fontWeight: FontWeight.w700,
                                    color: Colors.white,
                                    letterSpacing: -0.2,
                                  ),
                                ),
                        ),
                      ),
                    );
                  },
                ),
                const SizedBox(height: 22),
                Text(
                  '가입하면 MaskOn의 약관, 데이터 정책 및\n쿠키 정책에 동의하게 됩니다.',
                  textAlign: TextAlign.center,
                  style: GoogleFonts.notoSansKr(
                    fontSize: 12,
                    color: AppTheme.textOnLightMut,
                    height: 1.5,
                  ),
                ),
                const SizedBox(height: 32),
              ],
            ),
          ),
        ),
      ),
    );
  }

  String _missingPromptCategoryMessage() {
    final missingLabels = [
      for (final category in maskPromptCategories)
        if (category.optionById(_selectedPromptOptionIds[category.id]) == null)
          category.labelKo,
    ];
    if (missingLabels.isEmpty) {
      return '마스크 취향을 모두 선택해주세요.';
    }
    return '선택하지 않은 항목이 있습니다: ${missingLabels.join(', ')}';
  }
}

// ─────────────────────────────────────────────────────────────
// Same field/banner used in login — kept private but identical
// so changes to look stay in lockstep.
// ─────────────────────────────────────────────────────────────
class _AuthField extends StatelessWidget {
  const _AuthField({
    required this.controller,
    required this.hintText,
    required this.icon,
    this.keyboardType,
    this.obscureText = false,
    this.suffix,
    this.validator,
  });

  final TextEditingController controller;
  final String hintText;
  final IconData icon;
  final TextInputType? keyboardType;
  final bool obscureText;
  final Widget? suffix;
  final String? Function(String?)? validator;

  @override
  Widget build(BuildContext context) {
    return TextFormField(
      controller: controller,
      keyboardType: keyboardType,
      obscureText: obscureText,
      cursorColor: AppTheme.pink,
      style: GoogleFonts.notoSansKr(
        color: AppTheme.textOnLight,
        fontSize: 15,
        letterSpacing: -0.1,
      ),
      decoration: InputDecoration(
        hintText: hintText,
        hintStyle: GoogleFonts.notoSansKr(
          color: AppTheme.textOnLightMut,
          fontSize: 15,
        ),
        prefixIcon: Icon(icon, color: AppTheme.textOnLightMut, size: 20),
        suffixIcon: suffix,
        filled: true,
        fillColor: AppTheme.cardBg,
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 16,
          vertical: 16,
        ),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(16),
          borderSide: const BorderSide(color: AppTheme.surfaceEdge),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(16),
          borderSide: const BorderSide(color: AppTheme.surfaceEdge),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(16),
          borderSide: const BorderSide(color: AppTheme.pink, width: 1.5),
        ),
        errorStyle: GoogleFonts.notoSansKr(color: AppTheme.pink, fontSize: 12),
      ),
      validator: validator,
    );
  }
}

class _AuthErrorBanner extends StatelessWidget {
  const _AuthErrorBanner({this.message});

  final String? message;

  @override
  Widget build(BuildContext context) {
    return Consumer<AuthProvider>(
      builder: (context, auth, _) {
        final errorMessage = message ?? auth.errorMessage;
        if (errorMessage == null) return const SizedBox.shrink();
        return Padding(
          padding: const EdgeInsets.only(top: 12),
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
            decoration: BoxDecoration(
              color: AppTheme.pink.withValues(alpha: 0.10),
              borderRadius: BorderRadius.circular(12),
              border: Border.all(color: AppTheme.pink.withValues(alpha: 0.30)),
            ),
            child: Row(
              children: [
                const Icon(Icons.error_outline, color: AppTheme.pink, size: 18),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    errorMessage,
                    style: GoogleFonts.notoSansKr(
                      color: AppTheme.pink,
                      fontSize: 13,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}
