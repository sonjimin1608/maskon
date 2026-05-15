import 'dart:async';

import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:provider/provider.dart';

import '../../config/theme.dart';
import '../../models/user_model.dart';
import '../../providers/auth_provider.dart';
import '../../services/active_mask_creation_service.dart';
import '../../services/gemini_image_sheet_client.dart';
import '../../services/mask_prompt_selection_builder.dart';
import '../../widgets/animated_status_dots.dart';
import '../../widgets/mask_generation_progress.dart';
import '../../widgets/mask_preference_picker.dart';

class SubAccountScreen extends StatefulWidget {
  const SubAccountScreen({super.key});

  @override
  State<SubAccountScreen> createState() => _SubAccountScreenState();
}

class _SubAccountScreenState extends State<SubAccountScreen> {
  static const int _maxIdentitySlots = 3;

  final ActiveMaskCreationService _creationService =
      ActiveMaskCreationService();
  final _formKey = GlobalKey<FormState>();
  final _handleController = TextEditingController();
  final Map<String, String> _selectedPromptOptionIds = {};

  bool _isCreating = false;
  bool _showCreation = false;
  bool _creationReady = false;
  String _status = '새 정체성을 준비합니다.';
  String? _errorMessage;
  Timer? _progressTimer;
  DateTime? _progressStartedAt;
  int? _progressPercent;

  @override
  void dispose() {
    _progressTimer?.cancel();
    _handleController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthProvider>();
    return Scaffold(
      backgroundColor: AppTheme.shell,
      appBar: AppBar(
        backgroundColor: AppTheme.shell,
        elevation: 0,
        scrolledUnderElevation: 0,
        leading: IconButton(
          icon: const Icon(Icons.arrow_back_ios_new, size: 20),
          onPressed: _showCreation
              ? _backToManagement
              : () => Navigator.of(context).maybePop(),
        ),
        title: Text(
          _showCreation ? '부계정 만들기' : '부계정 관리',
          style: GoogleFonts.notoSansKr(
            color: AppTheme.textOnLight,
            fontSize: 18,
            fontWeight: FontWeight.w800,
          ),
        ),
      ),
      body: SafeArea(
        top: false,
        child: _showCreation
            ? _buildCreationFlow(context, auth)
            : _buildManagement(context, auth),
      ),
    );
  }

  Widget _buildManagement(BuildContext context, AuthProvider auth) {
    final identities = _identityCards(auth);
    final occupiedSlots = identities
        .map((identity) => identity.slotIndex)
        .toSet();
    final nextSlotIndex = _nextOpenSlotIndex(occupiedSlots);
    return SingleChildScrollView(
      padding: const EdgeInsets.fromLTRB(22, 12, 22, 32),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (final identity in identities) ...[
            _IdentityCard(
              identity: identity,
              active:
                  auth.activeIdentity?.id == identity.id ||
                  (auth.activeIdentity == null && identity.isPrimary),
              onSwitch: () => auth.switchIdentity(identity.id),
            ),
            const SizedBox(height: 14),
          ],
          if (nextSlotIndex != null)
            _SubAccountEmptyCard(
              slotIndex: nextSlotIndex,
              onCreate: _openCreation,
            )
          else
            const _SlotLimitCard(),
        ],
      ),
    );
  }

  Widget _buildCreationFlow(BuildContext context, AuthProvider auth) {
    return Form(
      key: _formKey,
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(22, 12, 22, 32),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _HandleField(
              controller: _handleController,
              validator: _validateHandle,
            ),
            const SizedBox(height: 20),
            MaskPreferencePicker(
              selectedOptionIds: _selectedPromptOptionIds,
              onSelected: (categoryId, optionId) {
                setState(() {
                  _selectedPromptOptionIds[categoryId] = optionId;
                  _errorMessage = null;
                });
              },
            ),
            if (_isCreating || _errorMessage != null || _creationReady) ...[
              const SizedBox(height: 2),
              _CreationStatusCard(
                ready: _creationReady,
                busy: _isCreating,
                failed: _errorMessage != null,
                message: _errorMessage ?? _status,
                progressPercent: _progressPercent,
              ),
              const SizedBox(height: 18),
            ] else
              const SizedBox(height: 4),
            _PrimaryGradientButton(
              label: _creationReady
                  ? '관리 화면으로 돌아가기'
                  : _isCreating
                  ? '생성 준비 중'
                  : '생성 시작',
              busy: _isCreating,
              onPressed: _isCreating
                  ? null
                  : _creationReady
                  ? _backToManagement
                  : () => _startCreation(auth),
            ),
          ],
        ),
      ),
    );
  }

  void _openCreation() {
    setState(() {
      _showCreation = true;
      _creationReady = false;
      _errorMessage = null;
      _clearProgress();
      _status = '새 정체성을 준비합니다.';
    });
  }

  void _backToManagement() {
    if (_isCreating) return;
    setState(() {
      _showCreation = false;
      _creationReady = false;
      _errorMessage = null;
      _clearProgress();
      _status = '새 정체성을 준비합니다.';
    });
  }

  Future<void> _startCreation(AuthProvider auth) async {
    final form = _formKey.currentState;
    if (form == null || !form.validate()) return;
    final selection = buildMaskPromptSelectionFromOptionIds(
      _selectedPromptOptionIds,
    );
    if (selection == null) {
      setState(() {
        _clearProgress();
        _creationReady = false;
        _errorMessage = _missingPromptCategoryMessage();
      });
      return;
    }

    final handle = _normalizeHandle(_handleController.text);
    setState(() {
      _isCreating = true;
      _creationReady = false;
      _errorMessage = null;
      _clearProgress();
      _status = '부계정 생성을 시작합니다.';
    });

    try {
      await _requestSubAccountCreation(
        auth,
        handle: handle,
        maskPreference: selection,
      );
      if (!mounted) return;
      setState(() {
        _completeProgress();
        _creationReady = true;
        _status = '부계정과 고정 마스크를 만들었습니다.';
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _clearProgress();
        _errorMessage = error.toString().replaceFirst('Exception: ', '');
      });
    } finally {
      if (mounted) {
        setState(() => _isCreating = false);
      }
    }
  }

  Future<void> _requestSubAccountCreation(
    AuthProvider auth, {
    required String handle,
    required MaskPromptSelection maskPreference,
  }) async {
    final parentUserId = auth.currentUserId;
    if (parentUserId == null || parentUserId.isEmpty) {
      throw Exception('로그인 정보를 확인할 수 없습니다.');
    }
    final slotIndex = _nextOpenSlotIndex(
      _identityCards(auth).map((identity) => identity.slotIndex).toSet(),
    );
    if (slotIndex == null) {
      throw Exception('부계정 슬롯이 모두 사용 중입니다.');
    }

    setState(() => _status = '사용자 이름을 등록합니다.');
    final identity = await auth.createMaskIdentity(
      handle: handle,
      slotIndex: slotIndex,
    );
    if (identity == null) {
      throw Exception('부계정을 만들지 못했습니다.');
    }

    await _creationService.createActiveMask(
      userId: parentUserId,
      identityId: identity.id,
      identityHandle: identity.handle,
      selection: maskPreference,
      saveActiveMask: auth.saveActiveFixedMask,
      saveIdentityScopedMask:
          ({
            required userId,
            required identityId,
            required identityHandle,
            required maskId,
            required name,
            required bundleStoragePrefix,
            required sourceImageStoragePath,
            required profileImageUrl,
          }) {
            return auth.saveActiveFixedMask(
              identityId: identityId,
              maskId: maskId,
              name: name,
              bundleStoragePrefix: bundleStoragePrefix,
              sourceImageStoragePath: sourceImageStoragePath,
              profileImageUrl: profileImageUrl,
            );
          },
      onStatus: (status) {
        _handleCreationStatus(status);
      },
    );
    await auth.switchIdentity(identity.id);
  }

  void _handleCreationStatus(String status) {
    if (!mounted) return;
    setState(() {
      if (status == ActiveMaskCreationService.maskGenerationStatus &&
          _progressPercent == null) {
        _startProgressTimer();
      }
      _status = status;
    });
  }

  void _startProgressTimer() {
    _progressTimer?.cancel();
    _progressStartedAt = DateTime.now();
    _progressPercent = 0;
    _progressTimer = Timer.periodic(const Duration(seconds: 1), (_) {
      final startedAt = _progressStartedAt;
      if (!mounted || startedAt == null) return;
      setState(() {
        _progressPercent = estimatedMaskGenerationProgressPercent(
          DateTime.now().difference(startedAt),
        );
      });
    });
  }

  void _completeProgress() {
    _progressTimer?.cancel();
    _progressTimer = null;
    _progressStartedAt = null;
    _progressPercent = 100;
  }

  void _clearProgress() {
    _progressTimer?.cancel();
    _progressTimer = null;
    _progressStartedAt = null;
    _progressPercent = null;
  }

  String? _validateHandle(String? value) {
    final normalized = _normalizeHandle(value ?? '');
    if (normalized.isEmpty) return '사용자 이름을 입력해주세요.';
    if (normalized.length < 3) return '사용자 이름은 3자 이상이어야 합니다.';
    if (normalized.length > 30) return '사용자 이름은 30자 이하로 입력해주세요.';
    if (!RegExp(r'^[a-z0-9_][a-z0-9._]*[a-z0-9_]$').hasMatch(normalized)) {
      return '영문 소문자, 숫자, 마침표, 밑줄만 사용 가능합니다.';
    }
    return null;
  }

  String _normalizeHandle(String value) {
    return value.trim().replaceFirst(RegExp(r'^@+'), '').toLowerCase();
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

  List<MaskIdentityModel> _identityCards(AuthProvider auth) {
    if (auth.identities.isNotEmpty) {
      return auth.identities;
    }
    final user = auth.user;
    if (user == null) {
      return const [];
    }
    final now = DateTime.now().toUtc();
    return [
      MaskIdentityModel(
        id: user.uid,
        ownerUserId: user.uid,
        handle: user.username,
        displayName: user.displayName,
        role: 'primary',
        slotIndex: 0,
        createdAt: user.createdAt,
        updatedAt: now,
        activeFixedMask: user.activeFixedMask,
      ),
    ];
  }

  int? _nextOpenSlotIndex(Set<int> occupiedSlots) {
    for (var index = 0; index < _maxIdentitySlots; index++) {
      if (!occupiedSlots.contains(index)) {
        return index;
      }
    }
    return null;
  }
}

class _IdentityCard extends StatelessWidget {
  const _IdentityCard({
    required this.identity,
    required this.active,
    required this.onSwitch,
  });

  final MaskIdentityModel identity;
  final bool active;
  final VoidCallback onSwitch;

  @override
  Widget build(BuildContext context) {
    final displayName = identity.displayName.isNotEmpty
        ? identity.displayName
        : identity.handle;
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: active ? AppTheme.cardBg : AppTheme.surface,
        borderRadius: BorderRadius.circular(18),
        border: Border.all(
          color: active ? AppTheme.pink : AppTheme.surfaceEdge,
        ),
      ),
      child: Row(
        children: [
          Container(
            width: 48,
            height: 48,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: AppTheme.cardBg,
              border: Border.all(color: AppTheme.surfaceEdge),
            ),
            child: const Icon(
              Icons.person_outline,
              color: AppTheme.textOnLight,
              size: 24,
            ),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  displayName,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: GoogleFonts.notoSansKr(
                    color: AppTheme.textOnLight,
                    fontSize: 15,
                    fontWeight: FontWeight.w800,
                  ),
                ),
                const SizedBox(height: 3),
                Text(
                  identity.displayHandle,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: GoogleFonts.spaceGrotesk(
                    color: AppTheme.textOnLightMut,
                    fontSize: 13,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ],
            ),
          ),
          if (active)
            _IdentityBadge(label: '활성')
          else
            TextButton(onPressed: onSwitch, child: const Text('전환')),
        ],
      ),
    );
  }
}

class _SubAccountEmptyCard extends StatelessWidget {
  const _SubAccountEmptyCard({required this.slotIndex, required this.onCreate});

  final int slotIndex;
  final VoidCallback onCreate;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        color: AppTheme.cardBg,
        borderRadius: BorderRadius.circular(22),
        border: Border.all(color: AppTheme.surfaceEdge),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Icon(
                Icons.group_add_outlined,
                color: AppTheme.textOnCard,
                size: 22,
              ),
              const SizedBox(width: 9),
              Text(
                '부계정',
                style: GoogleFonts.notoSansKr(
                  color: AppTheme.textOnCard,
                  fontSize: 16,
                  fontWeight: FontWeight.w800,
                ),
              ),
              const Spacer(),
              _IdentityBadge(label: 'slot $slotIndex'),
            ],
          ),
          const SizedBox(height: 12),
          Text(
            '아직 연결된 부계정이 없습니다. 새 사용자 이름을 만들면 외부 프로필에서는 독립된 계정처럼 표시됩니다.',
            style: GoogleFonts.notoSansKr(
              color: AppTheme.textOnCardMut,
              fontSize: 13,
              height: 1.45,
              fontWeight: FontWeight.w500,
            ),
          ),
          const SizedBox(height: 16),
          _PrimaryGradientButton(label: '부계정 만들기', onPressed: onCreate),
        ],
      ),
    );
  }
}

class _SlotLimitCard extends StatelessWidget {
  const _SlotLimitCard();

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: AppTheme.surface,
        borderRadius: BorderRadius.circular(18),
        border: Border.all(color: AppTheme.surfaceEdge),
      ),
      child: Text(
        '부계정 슬롯을 모두 사용 중입니다.',
        style: GoogleFonts.notoSansKr(
          color: AppTheme.textOnLightMut,
          fontSize: 13,
          fontWeight: FontWeight.w700,
        ),
      ),
    );
  }
}

class _HandleField extends StatelessWidget {
  const _HandleField({required this.controller, required this.validator});

  final TextEditingController controller;
  final String? Function(String?) validator;

  @override
  Widget build(BuildContext context) {
    return TextFormField(
      controller: controller,
      keyboardType: TextInputType.text,
      textInputAction: TextInputAction.next,
      autocorrect: false,
      cursorColor: AppTheme.pink,
      style: GoogleFonts.notoSansKr(
        color: AppTheme.textOnLight,
        fontSize: 15,
        letterSpacing: -0.1,
      ),
      decoration: InputDecoration(
        hintText: '사용자 이름',
        hintStyle: GoogleFonts.notoSansKr(
          color: AppTheme.textOnLightMut,
          fontSize: 15,
        ),
        prefixIcon: const Icon(
          Icons.alternate_email,
          color: AppTheme.textOnLightMut,
          size: 20,
        ),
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

class _CreationStatusCard extends StatelessWidget {
  const _CreationStatusCard({
    required this.ready,
    required this.failed,
    required this.message,
    required this.progressPercent,
    this.busy = false,
  });

  final bool ready;
  final bool failed;
  final bool busy;
  final String message;
  final int? progressPercent;

  @override
  Widget build(BuildContext context) {
    final color = ready ? AppTheme.cyan : AppTheme.pink;
    final messageStyle = GoogleFonts.notoSansKr(
      color: AppTheme.textOnLight,
      fontSize: 13,
      height: 1.4,
      fontWeight: FontWeight.w700,
    );
    final animateDots =
        busy && message == ActiveMaskCreationService.maskGenerationStatus;
    final showProgress = progressPercent != null;
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.10),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: color.withValues(alpha: 0.30)),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: EdgeInsets.only(top: showProgress ? 1 : 0),
            child: busy && !failed && progressPercent != 100
                ? SizedBox(
                    width: 20,
                    height: 20,
                    child: CircularProgressIndicator(
                      strokeWidth: 2,
                      color: color,
                    ),
                  )
                : Icon(
                    ready ? Icons.check_circle_outline : Icons.error_outline,
                    color: color,
                    size: 20,
                  ),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Flexible(child: Text(message, style: messageStyle)),
                    if (animateDots && progressPercent != 100)
                      AnimatedStatusDots(style: messageStyle),
                  ],
                ),
                if (showProgress) ...[
                  const SizedBox(height: 12),
                  MaskGenerationProgress(
                    percent: progressPercent!,
                    color: color,
                    textColor: AppTheme.textOnLight,
                  ),
                ],
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _IdentityBadge extends StatelessWidget {
  const _IdentityBadge({required this.label});

  final String label;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      decoration: BoxDecoration(
        color: AppTheme.textOnLight.withValues(alpha: 0.08),
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: AppTheme.surfaceEdge),
      ),
      child: Text(
        label,
        style: GoogleFonts.notoSansKr(
          color: AppTheme.textOnLightSoft,
          fontSize: 11,
          fontWeight: FontWeight.w800,
        ),
      ),
    );
  }
}

class _PrimaryGradientButton extends StatelessWidget {
  const _PrimaryGradientButton({
    required this.label,
    required this.onPressed,
    this.busy = false,
  });

  final String label;
  final VoidCallback? onPressed;
  final bool busy;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      height: 50,
      width: double.infinity,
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
          onPressed: onPressed,
          style: ElevatedButton.styleFrom(
            backgroundColor: Colors.transparent,
            shadowColor: Colors.transparent,
            padding: EdgeInsets.zero,
            minimumSize: const Size(0, 50),
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(16),
            ),
          ),
          child: busy
              ? const SizedBox(
                  width: 20,
                  height: 20,
                  child: CircularProgressIndicator(
                    strokeWidth: 2,
                    color: Colors.white,
                  ),
                )
              : Text(
                  label,
                  style: GoogleFonts.notoSansKr(
                    color: Colors.white,
                    fontSize: 14.5,
                    fontWeight: FontWeight.w800,
                  ),
                ),
        ),
      ),
    );
  }
}
