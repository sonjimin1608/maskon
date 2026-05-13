import 'dart:io';

import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:maskon_core/maskon_core.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';
import 'package:provider/provider.dart';

import '../../config/theme.dart';
import '../../providers/auth_provider.dart';
import '../../services/gemini_image_sheet_client.dart';
import '../../services/local_mask_library.dart';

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
  final _geminiClient = GeminiFrontMaskClient();
  final _localMaskLibrary = const LocalMaskLibrary();
  final _bundleBridge = const MethodChannelFacePatchBundleBridge();
  final Map<String, String> _selectedPromptOptionIds = {};
  bool _obscurePassword = true;
  bool _maskGenerating = false;
  int _step = 0;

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
    final selection = _buildMaskPromptSelection();
    if (selection == null) {
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(const SnackBar(content: Text('마스크 취향을 모두 선택해주세요.')));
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
      await _generateSignupMask(selection);
      if (!mounted) return;
      Navigator.of(context).popUntil((route) => route.isFirst);
    }
  }

  void _goNext() {
    if (!_formKey.currentState!.validate()) return;
    setState(() => _step = 1);
  }

  MaskPromptSelection? _buildMaskPromptSelection() {
    MaskPromptOption? option(String categoryId) {
      final category = maskPromptCategories.firstWhere(
        (category) => category.id == categoryId,
      );
      return category.optionById(_selectedPromptOptionIds[categoryId]);
    }

    final gender = option('gender');
    final style = option('style');
    final mood = option('mood');
    final faceShape = option('faceShape');
    final eyes = option('eyes');
    final expression = option('expression');
    final outerSilhouette = option('outerSilhouette');
    final bangs = option('bangs');
    final colorTheme = option('colorTheme');

    if (gender == null ||
        style == null ||
        mood == null ||
        faceShape == null ||
        eyes == null ||
        expression == null ||
        outerSilhouette == null ||
        bangs == null ||
        colorTheme == null) {
      return null;
    }

    return MaskPromptSelection(
      gender: gender,
      style: style,
      mood: mood,
      faceShape: faceShape,
      eyes: eyes,
      expression: expression,
      outerSilhouette: outerSilhouette,
      bangs: bangs,
      colorTheme: colorTheme,
    );
  }

  Future<void> _generateSignupMask(MaskPromptSelection selection) async {
    final env = context.read<MaskonEnv>();
    if (env.geminiApiKey.trim().isEmpty) {
      return;
    }

    setState(() => _maskGenerating = true);
    try {
      final tempRoot = await getTemporaryDirectory();
      final runDirectory = Directory(
        p.join(
          tempRoot.path,
          'maskon_signup_mask_${DateTime.now().millisecondsSinceEpoch}',
        ),
      );
      final categoryPrompt = buildMaskCategoryPrompt(selection);
      final generated = await _geminiClient.generateFrontMask(
        apiKey: env.geminiApiKey,
        userPrompt: categoryPrompt,
        outputDirectory: runDirectory,
      );
      final maskId = _localMaskLibrary.newMaskId();
      final bundleDir = await _localMaskLibrary.createBundleDirectory(maskId);
      final result = await _bundleBridge.createFacePatchBundle(
        frontImagePath: generated.frontMaskFile.path,
        outputDir: bundleDir.path,
        maskId: maskId,
      );
      await _localMaskLibrary.saveMetadata(
        maskId: result.maskId,
        bundleDir: result.bundleDir,
        name: '가입 마스크',
        sourceImagePath: p.join(result.bundleDir, 'mask.face.jpg'),
      );
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(SnackBar(content: Text('마스크 생성은 나중에 다시 시도해주세요: $e')));
    } finally {
      if (mounted) setState(() => _maskGenerating = false);
    }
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
                  _MaskPreferencePicker(
                    selectedOptionIds: _selectedPromptOptionIds,
                    onSelected: (categoryId, optionId) {
                      setState(() {
                        _selectedPromptOptionIds[categoryId] = optionId;
                      });
                    },
                  ),
                const _AuthErrorBanner(),
                const SizedBox(height: 22),
                Consumer<AuthProvider>(
                  builder: (context, auth, _) {
                    final busy = auth.isLoading || _maskGenerating;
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
                                  _step == 0 ? '다음' : '가입하고 마스크 생성',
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
}

class _MaskPreferencePicker extends StatelessWidget {
  const _MaskPreferencePicker({
    required this.selectedOptionIds,
    required this.onSelected,
  });

  final Map<String, String> selectedOptionIds;
  final void Function(String categoryId, String optionId) onSelected;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          '원하는 마스크 취향',
          style: GoogleFonts.notoSansKr(
            color: AppTheme.textOnLight,
            fontSize: 18,
            fontWeight: FontWeight.w700,
          ),
        ),
        const SizedBox(height: 6),
        Text(
          '카테고리별 선택을 모아 첫 고정 마스크를 생성합니다.',
          style: GoogleFonts.notoSansKr(
            color: AppTheme.textOnLightMut,
            fontSize: 13,
            height: 1.4,
          ),
        ),
        const SizedBox(height: 18),
        for (final category in maskPromptCategories) ...[
          _MaskCategoryPicker(
            category: category,
            selectedOptionId: selectedOptionIds[category.id],
            onSelected: (optionId) => onSelected(category.id, optionId),
          ),
          const SizedBox(height: 18),
        ],
      ],
    );
  }
}

class _MaskCategoryPicker extends StatelessWidget {
  const _MaskCategoryPicker({
    required this.category,
    required this.selectedOptionId,
    required this.onSelected,
  });

  final MaskPromptCategory category;
  final String? selectedOptionId;
  final ValueChanged<String> onSelected;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: AppTheme.cardBg,
        borderRadius: BorderRadius.circular(18),
        border: Border.all(color: AppTheme.surfaceEdge),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            category.labelKo,
            style: GoogleFonts.notoSansKr(
              color: AppTheme.textOnCard,
              fontSize: 14.5,
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final option in category.options)
                _MaskOptionCard(
                  categoryId: category.id,
                  option: option,
                  selected: selectedOptionId == option.id,
                  onTap: () => onSelected(option.id),
                ),
            ],
          ),
        ],
      ),
    );
  }
}

class _MaskOptionCard extends StatelessWidget {
  const _MaskOptionCard({
    required this.categoryId,
    required this.option,
    required this.selected,
    required this.onTap,
  });

  final String categoryId;
  final MaskPromptOption option;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final swatch = _swatchColors(option.id);
    return InkWell(
      borderRadius: BorderRadius.circular(14),
      onTap: onTap,
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 150),
        constraints: const BoxConstraints(minHeight: 42),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
        decoration: BoxDecoration(
          color: selected
              ? AppTheme.pink.withValues(alpha: 0.12)
              : AppTheme.cardBgDeep.withValues(alpha: 0.40),
          borderRadius: BorderRadius.circular(14),
          border: Border.all(
            color: selected ? AppTheme.pink : AppTheme.surfaceEdge,
            width: selected ? 1.4 : 1,
          ),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (categoryId == 'colorTheme' && swatch != null)
              _ColorSwatch(colors: swatch)
            else
              Icon(
                _iconForOption(categoryId, option.id),
                size: 17,
                color: selected ? AppTheme.pink : AppTheme.textOnCardMut,
              ),
            const SizedBox(width: 7),
            Text(
              option.labelKo,
              style: GoogleFonts.notoSansKr(
                color: selected ? AppTheme.textOnCard : AppTheme.textOnCardMut,
                fontSize: 12.5,
                fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
              ),
            ),
          ],
        ),
      ),
    );
  }

  IconData _iconForOption(String categoryId, String optionId) {
    if (categoryId == 'gender') {
      return optionId == 'male' ? Icons.male : Icons.female;
    }
    if (categoryId == 'style') return Icons.brush_outlined;
    if (categoryId == 'mood') return Icons.auto_awesome;
    if (categoryId == 'faceShape') return Icons.face_6_outlined;
    if (categoryId == 'eyes') return Icons.visibility_outlined;
    if (categoryId == 'expression') return Icons.sentiment_satisfied_alt;
    if (categoryId == 'outerSilhouette') return Icons.face_retouching_natural;
    if (categoryId == 'bangs') return Icons.content_cut;
    return Icons.tune;
  }

  List<Color>? _swatchColors(String optionId) {
    const colors = <String, List<Color>>{
      'creamBeige': [Color(0xFFF6E8D0), Color(0xFFCFAE84)],
      'peachPink': [Color(0xFFFFC1A8), Color(0xFFFF7AAE)],
      'strawberryPink': [Color(0xFFFF8DB3), Color(0xFFE52E6B)],
      'lavenderPurple': [Color(0xFFD7BCFF), Color(0xFF8F5CFF)],
      'sodaBlue': [Color(0xFFB8F1FF), Color(0xFF49A9FF)],
      'mintGreen': [Color(0xFFB9FFE2), Color(0xFF2ED4A7)],
      'lemonYellow': [Color(0xFFFFF5A5), Color(0xFFFFD43B)],
      'orangeCoral': [Color(0xFFFFB36B), Color(0xFFFF6262)],
      'cherryRed': [Color(0xFFFF647C), Color(0xFFB20D35)],
      'blackWhite': [Color(0xFF101010), Color(0xFFFFFFFF)],
      'blackPurple': [Color(0xFF111111), Color(0xFF8B5CFF)],
      'blackMint': [Color(0xFF111111), Color(0xFF54E6C1)],
      'darkBrownBlueGray': [Color(0xFF4A2C22), Color(0xFF71879A)],
    };
    return colors[optionId];
  }
}

class _ColorSwatch extends StatelessWidget {
  const _ColorSwatch({required this.colors});

  final List<Color> colors;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: 18,
      height: 18,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        gradient: LinearGradient(colors: colors),
        border: Border.all(color: Colors.white.withValues(alpha: 0.55)),
      ),
    );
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
  const _AuthErrorBanner();

  @override
  Widget build(BuildContext context) {
    return Consumer<AuthProvider>(
      builder: (context, auth, _) {
        if (auth.errorMessage == null) return const SizedBox.shrink();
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
                    auth.errorMessage!,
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
