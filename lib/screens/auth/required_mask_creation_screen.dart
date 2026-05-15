import 'dart:async';

import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:provider/provider.dart';

import '../../config/theme.dart';
import '../../providers/auth_provider.dart';
import '../../services/active_mask_creation_service.dart';
import '../../services/gemini_image_sheet_client.dart';
import '../../services/mask_prompt_selection_builder.dart';
import '../../widgets/animated_status_dots.dart';
import '../../widgets/mask_generation_progress.dart';
import '../../widgets/mask_preference_picker.dart';

class RequiredMaskCreationScreen extends StatefulWidget {
  const RequiredMaskCreationScreen({super.key, this.initialSelection});

  final MaskPromptSelection? initialSelection;

  @override
  State<RequiredMaskCreationScreen> createState() =>
      _RequiredMaskCreationScreenState();
}

class _RequiredMaskCreationScreenState
    extends State<RequiredMaskCreationScreen> {
  final ActiveMaskCreationService _creationService =
      ActiveMaskCreationService();
  final Map<String, String> _selectedPromptOptionIds = {};

  MaskPromptSelection? _lastSelection;
  bool _isGenerating = false;
  bool _autoStarted = false;
  String _status = '고정 마스크를 준비합니다.';
  String? _errorMessage;
  Timer? _progressTimer;
  DateTime? _progressStartedAt;
  int? _progressPercent;

  @override
  void initState() {
    super.initState();
    _lastSelection = widget.initialSelection;
    if (widget.initialSelection != null) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted && !_autoStarted) {
          _autoStarted = true;
          _startGeneration(widget.initialSelection!);
        }
      });
    } else {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted && !_autoStarted) {
          _autoStarted = true;
          _resumePendingGeneration();
        }
      });
    }
  }

  @override
  void dispose() {
    _progressTimer?.cancel();
    super.dispose();
  }

  Future<void> _startFromSelection() async {
    final selection = buildMaskPromptSelectionFromOptionIds(
      _selectedPromptOptionIds,
    );
    if (selection == null) {
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(const SnackBar(content: Text('마스크 취향을 모두 선택해주세요.')));
      return;
    }
    await _startGeneration(selection);
  }

  Future<void> _resumePendingGeneration() async {
    if (_isGenerating) return;
    final auth = context.read<AuthProvider>();
    final userId = auth.currentUserId;
    if (userId == null || userId.isEmpty) return;

    setState(() {
      _isGenerating = true;
      _errorMessage = null;
      _clearProgress();
      _status = '이전 마스크 생성 작업을 확인합니다.';
    });

    try {
      final activeMask = await _creationService.resumeLatestActiveMask(
        userId: userId,
        saveActiveMask: auth.saveActiveFixedMask,
        onStatus: (status) {
          _handleCreationStatus(status);
        },
      );
      if (activeMask == null) {
        if (mounted) {
          setState(() {
            _clearProgress();
            _status = '고정 마스크를 준비합니다.';
          });
        }
        return;
      }
      if (mounted) {
        setState(() => _completeProgress());
      }
      await auth.refreshUser();
      if (!mounted) return;
      Navigator.of(context).popUntil((route) => route.isFirst);
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _clearProgress();
        _errorMessage = e.toString();
        _status = '이전 마스크 생성 작업을 이어가지 못했습니다.';
      });
    } finally {
      if (mounted) {
        setState(() => _isGenerating = false);
      }
    }
  }

  Future<void> _retry() async {
    final selection = _lastSelection;
    if (selection == null) {
      await _startFromSelection();
      return;
    }
    await _startGeneration(selection);
  }

  Future<void> _startGeneration(MaskPromptSelection selection) async {
    if (_isGenerating) return;
    final auth = context.read<AuthProvider>();
    final userId = auth.currentUserId;
    if (userId == null || userId.isEmpty) {
      setState(() {
        _errorMessage = '로그인 정보를 확인할 수 없습니다.';
        _status = '마스크 생성을 시작하지 못했습니다.';
      });
      return;
    }

    setState(() {
      _lastSelection = selection;
      _isGenerating = true;
      _errorMessage = null;
      _clearProgress();
      _status = '고정 마스크 생성을 시작합니다.';
    });

    try {
      await _creationService.createActiveMask(
        userId: userId,
        selection: selection,
        saveActiveMask: auth.saveActiveFixedMask,
        onStatus: (status) {
          _handleCreationStatus(status);
        },
      );
      if (mounted) {
        setState(() => _completeProgress());
      }
      await auth.refreshUser();
      if (!mounted) return;
      Navigator.of(context).popUntil((route) => route.isFirst);
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _clearProgress();
        _errorMessage = e.toString();
        _status = '고정 마스크 생성에 실패했습니다.';
      });
    } finally {
      if (mounted) {
        setState(() => _isGenerating = false);
      }
    }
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

  @override
  Widget build(BuildContext context) {
    final needsManualSelection = widget.initialSelection == null;
    return Scaffold(
      backgroundColor: AppTheme.shell,
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.symmetric(horizontal: 28, vertical: 24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const SizedBox(height: 8),
              Container(
                width: 80,
                height: 80,
                alignment: Alignment.center,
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
                      offset: Offset(0, 8),
                      spreadRadius: -6,
                    ),
                  ],
                ),
                child: const Icon(
                  Icons.face_retouching_natural,
                  color: Colors.white,
                  size: 34,
                ),
              ),
              const SizedBox(height: 18),
              Text(
                '내 고정 마스크 만들기',
                textAlign: TextAlign.center,
                style: GoogleFonts.notoSansKr(
                  color: AppTheme.textOnLight,
                  fontSize: 22,
                  fontWeight: FontWeight.w800,
                ),
              ),
              const SizedBox(height: 8),
              Text(
                '고정 마스크가 준비되어야 착용과 일반 촬영을 사용할 수 있습니다.',
                textAlign: TextAlign.center,
                style: GoogleFonts.notoSansKr(
                  color: AppTheme.textOnLightMut,
                  fontSize: 13.5,
                  height: 1.5,
                  fontWeight: FontWeight.w500,
                ),
              ),
              const SizedBox(height: 24),
              _CreationStatusPanel(
                status: _status,
                errorMessage: _errorMessage,
                isGenerating: _isGenerating,
                progressPercent: _progressPercent,
              ),
              const SizedBox(height: 22),
              if (needsManualSelection && !_isGenerating) ...[
                MaskPreferencePicker(
                  selectedOptionIds: _selectedPromptOptionIds,
                  onSelected: (categoryId, optionId) {
                    setState(() {
                      _selectedPromptOptionIds[categoryId] = optionId;
                    });
                  },
                ),
                const SizedBox(height: 4),
              ],
              if (!_isGenerating)
                _PrimaryActionButton(
                  label: _errorMessage == null ? '고정 마스크 생성 시작' : '다시 시도',
                  onPressed: _errorMessage == null
                      ? _startFromSelection
                      : _retry,
                ),
              const SizedBox(height: 16),
              TextButton(
                onPressed: _isGenerating
                    ? null
                    : () => context.read<AuthProvider>().signOut(),
                child: Text(
                  '다른 계정으로 로그인',
                  style: GoogleFonts.notoSansKr(
                    color: AppTheme.textOnLightMut,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _CreationStatusPanel extends StatelessWidget {
  const _CreationStatusPanel({
    required this.status,
    required this.errorMessage,
    required this.isGenerating,
    required this.progressPercent,
  });

  final String status;
  final String? errorMessage;
  final bool isGenerating;
  final int? progressPercent;

  @override
  Widget build(BuildContext context) {
    final failed = errorMessage != null;
    final statusStyle = GoogleFonts.notoSansKr(
      color: failed ? AppTheme.pink : AppTheme.textOnCard,
      fontSize: 14,
      fontWeight: FontWeight.w700,
    );
    final showProgress = !failed && progressPercent != null;
    final progressColor = progressPercent == 100
        ? AppTheme.cyan
        : AppTheme.pink;
    final iconColor = failed
        ? AppTheme.pink
        : progressPercent == null
        ? AppTheme.textOnCardMut
        : progressColor;
    final animateDots =
        isGenerating &&
        status == ActiveMaskCreationService.maskGenerationStatus;
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: AppTheme.cardBg,
        borderRadius: BorderRadius.circular(18),
        border: Border.all(
          color: failed
              ? AppTheme.pink.withValues(alpha: 0.35)
              : AppTheme.surfaceEdge,
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              if (isGenerating && !failed && progressPercent != 100)
                SizedBox(
                  width: 20,
                  height: 20,
                  child: CircularProgressIndicator(
                    strokeWidth: 2,
                    color: progressColor,
                  ),
                )
              else
                Icon(
                  failed
                      ? Icons.error_outline
                      : progressPercent == 100
                      ? Icons.check_circle_outline
                      : Icons.lock_outline,
                  color: iconColor,
                  size: 20,
                ),
              const SizedBox(width: 10),
              Expanded(
                child: Row(
                  children: [
                    Flexible(child: Text(status, style: statusStyle)),
                    if (animateDots && progressPercent != 100)
                      AnimatedStatusDots(style: statusStyle),
                  ],
                ),
              ),
            ],
          ),
          if (showProgress) ...[
            const SizedBox(height: 12),
            MaskGenerationProgress(
              percent: progressPercent!,
              color: progressColor,
            ),
          ],
          if (errorMessage != null) ...[
            const SizedBox(height: 10),
            Text(
              errorMessage!,
              style: GoogleFonts.notoSansKr(
                color: AppTheme.textOnCardMut,
                fontSize: 12.5,
                height: 1.45,
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class _PrimaryActionButton extends StatelessWidget {
  const _PrimaryActionButton({required this.label, required this.onPressed});

  final String label;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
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
          onPressed: onPressed,
          style: ElevatedButton.styleFrom(
            backgroundColor: Colors.transparent,
            shadowColor: Colors.transparent,
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(16),
            ),
          ),
          child: Text(
            label,
            style: GoogleFonts.notoSansKr(
              color: Colors.white,
              fontSize: 15,
              fontWeight: FontWeight.w800,
            ),
          ),
        ),
      ),
    );
  }
}
