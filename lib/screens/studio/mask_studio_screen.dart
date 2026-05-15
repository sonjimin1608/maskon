import 'dart:math' as math;
import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:provider/provider.dart';

import '../../config/theme.dart';
import '../../providers/auth_provider.dart';
import '../../services/active_mask_service.dart';
import '../camera/custom_camera_screen.dart';
import '../camera/mask_try_on_screen.dart';
import '../create_post/create_post_screen.dart';

/// 03 마스크 스튜디오 — dark take-over with aurora backdrop, orbital rings,
/// and hero CTA card.
class MaskStudioScreen extends StatelessWidget {
  const MaskStudioScreen({super.key});

  Future<ActiveMaskRuntime?> _resolveActiveMask(BuildContext context) async {
    final auth = context.read<AuthProvider>();
    final activeMask = auth.activeFixedMask;
    if (!auth.hasActiveMask || activeMask == null) {
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(const SnackBar(content: Text('먼저 고정 마스크를 생성해 주세요.')));
      return null;
    }

    try {
      return await ActiveMaskService().resolveActiveMask(activeMask);
    } on ActiveMaskException catch (e) {
      if (!context.mounted) return null;
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(SnackBar(content: Text(e.message)));
      return null;
    } catch (_) {
      if (!context.mounted) return null;
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(const SnackBar(content: Text('고정 마스크를 불러오지 못했습니다.')));
      return null;
    }
  }

  Future<void> _openTryOn(BuildContext context) async {
    final runtime = await _resolveActiveMask(context);
    if (!context.mounted || runtime == null) return;
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => MaskTryOnScreen(
          maskId: runtime.maskId,
          localBundleDir: runtime.localBundleDir,
        ),
      ),
    );
  }

  Future<void> _openCapture(BuildContext context) async {
    final runtime = await _resolveActiveMask(context);
    if (!context.mounted || runtime == null) return;
    final result = await Navigator.of(context).push<CustomCameraResult>(
      MaterialPageRoute<CustomCameraResult>(
        builder: (_) => CustomCameraScreen(
          maskId: runtime.maskId,
          localBundleDir: runtime.localBundleDir,
        ),
      ),
    );
    if (!context.mounted || result == null) return;
    await Navigator.of(context).push<void>(
      MaterialPageRoute<void>(
        builder: (_) => CreatePostScreen.fromCameraResult(result),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppTheme.studioBg,
      body: Stack(
        children: [
          // aurora + starfield backdrop
          const Positioned.fill(child: _StudioBackdrop()),
          SafeArea(
            child: CustomScrollView(
              physics: const BouncingScrollPhysics(),
              slivers: [
                SliverToBoxAdapter(
                  child: _StudioTopBar(
                    onClose: () => Navigator.of(context).maybePop(),
                  ),
                ),
                SliverToBoxAdapter(
                  child: _HeroCard(
                    onTryOn: () {
                      _openTryOn(context);
                    },
                    onCapture: () {
                      _openCapture(context);
                    },
                  ),
                ),
                const SliverToBoxAdapter(child: SizedBox(height: 40)),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────
// Backdrop — aurora wash + starfield
// ─────────────────────────────────────────────────────────────
class _StudioBackdrop extends StatelessWidget {
  const _StudioBackdrop();

  @override
  Widget build(BuildContext context) {
    return CustomPaint(painter: _AuroraPainter());
  }
}

class _AuroraPainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    // base radial halos (aurora mood)
    final halos = [
      _Halo(
        Offset(size.width * 0.5, size.height * 0.06),
        size.width * 0.6,
        const Color(0xFFA988FF).withValues(alpha: 0.28),
      ),
      _Halo(
        Offset(size.width * 0.15, size.height * 0.38),
        size.width * 0.45,
        const Color(0xFFFF3A78).withValues(alpha: 0.18),
      ),
      _Halo(
        Offset(size.width * 0.9, size.height * 0.65),
        size.width * 0.55,
        const Color(0xFF3FE0E8).withValues(alpha: 0.16),
      ),
    ];
    for (final h in halos) {
      final paint = Paint()
        ..shader = RadialGradient(
          colors: [h.color, Colors.transparent],
        ).createShader(Rect.fromCircle(center: h.center, radius: h.r));
      canvas.drawRect(Offset.zero & size, paint);
    }
    // starfield
    final rnd = math.Random(1);
    final star = Paint()..color = Colors.white;
    for (var i = 0; i < 60; i++) {
      final x = rnd.nextDouble() * size.width;
      final y = rnd.nextDouble() * size.height;
      final r = rnd.nextDouble() * 1.4 + 0.4;
      star.color = Colors.white.withValues(alpha: rnd.nextDouble() * 0.5 + 0.2);
      canvas.drawCircle(Offset(x, y), r, star);
    }
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}

class _Halo {
  _Halo(this.center, this.r, this.color);
  final Offset center;
  final double r;
  final Color color;
}

// ─────────────────────────────────────────────────────────────
// Top bar
// ─────────────────────────────────────────────────────────────
class _StudioTopBar extends StatelessWidget {
  const _StudioTopBar({required this.onClose});
  final VoidCallback onClose;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 18),
      child: Row(
        children: [
          SizedBox(
            width: 40,
            child: IconButton(
              tooltip: '닫기',
              onPressed: onClose,
              icon: const Icon(Icons.close, color: AppTheme.studioText),
              padding: EdgeInsets.zero,
              splashRadius: 22,
            ),
          ),
          Expanded(
            child: Center(
              child: Text(
                '마스크 스튜디오',
                style: GoogleFonts.notoSansKr(
                  color: AppTheme.studioText,
                  fontSize: 17,
                  fontWeight: FontWeight.w700,
                  letterSpacing: -0.2,
                ),
              ),
            ),
          ),
          const SizedBox(width: 40),
        ],
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────
// Hero card
// ─────────────────────────────────────────────────────────────
class _HeroCard extends StatelessWidget {
  const _HeroCard({required this.onTryOn, required this.onCapture});
  final VoidCallback onTryOn;
  final VoidCallback onCapture;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16),
      child: Container(
        padding: const EdgeInsets.all(18),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(28),
          gradient: const LinearGradient(
            colors: [AppTheme.studioCard, AppTheme.studioCardDeep],
            begin: Alignment.topCenter,
            end: Alignment.bottomCenter,
          ),
          border: Border.all(color: AppTheme.studioCardEdge),
          boxShadow: [
            BoxShadow(
              color: const Color(0xFF501E78).withValues(alpha: 0.55),
              blurRadius: 60,
              offset: const Offset(0, 24),
              spreadRadius: -22,
            ),
          ],
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            AspectRatio(aspectRatio: 1 / 1.18, child: _HeroStage()),
            const SizedBox(height: 20),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 4),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '내 마스크로 장면을 남기세요',
                    style: GoogleFonts.notoSansKr(
                      color: AppTheme.studioText,
                      fontSize: 23,
                      fontWeight: FontWeight.w700,
                      letterSpacing: -0.6,
                      height: 1.25,
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(
                    'MaskOn은 매번 바꾸는 필터가 아니라, '
                    '하나의 캐릭터 정체성으로 장면과 관계를 쌓는 SNS입니다.',
                    style: GoogleFonts.notoSansKr(
                      color: AppTheme.studioTextSec,
                      fontSize: 14,
                      fontWeight: FontWeight.w400,
                      letterSpacing: -0.1,
                      height: 1.55,
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 18),
            Row(
              children: [
                Expanded(child: _PrimaryCta(onPressed: onTryOn)),
                const SizedBox(width: 10),
                Expanded(child: _SecondaryCta(onPressed: onCapture)),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _HeroStage extends StatelessWidget {
  @override
  Widget build(BuildContext context) {
    return ClipRRect(
      borderRadius: BorderRadius.circular(20),
      child: Container(
        decoration: BoxDecoration(
          color: AppTheme.studioBgDeep,
          borderRadius: BorderRadius.circular(20),
          border: Border.all(color: Colors.white.withValues(alpha: 0.04)),
        ),
        child: Stack(
          fit: StackFit.expand,
          children: [
            CustomPaint(painter: _GridPainter()),
            CustomPaint(painter: _OrbitalRingsPainter()),
            Center(
              child: Container(
                width: 110,
                height: 110,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: Colors.white.withValues(alpha: 0.08),
                  boxShadow: const [
                    BoxShadow(
                      color: AppTheme.glowViolet,
                      blurRadius: 24,
                      spreadRadius: 4,
                    ),
                  ],
                ),
                child: const Icon(
                  Icons.theater_comedy,
                  color: Colors.white,
                  size: 48,
                ),
              ),
            ),
            Positioned(
              top: 14,
              left: 14,
              child: _StudioPill(
                icon: Icons.wb_twilight_outlined,
                label: 'FIXED MASK',
                color: AppTheme.mint,
              ),
            ),
            Positioned(
              bottom: 14,
              right: 14,
              child: _StudioPill(
                icon: Icons.videocam_outlined,
                label: 'STUDIO READY',
                color: AppTheme.amber,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _GridPainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    final p = Paint()
      ..color = const Color(0xFFA08CDC).withValues(alpha: 0.07)
      ..strokeWidth = 1;
    final stepX = size.width / 7;
    final stepY = size.height / 7;
    for (var i = 1; i < 7; i++) {
      canvas.drawLine(Offset(stepX * i, 0), Offset(stepX * i, size.height), p);
      canvas.drawLine(Offset(0, stepY * i), Offset(size.width, stepY * i), p);
    }
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}

class _OrbitalRingsPainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    final cx = size.width / 2;
    final cy = size.height / 2;
    final outer = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2.2
      ..shader =
          const LinearGradient(
            colors: [AppTheme.violet, AppTheme.pink, AppTheme.mint],
            begin: Alignment.topLeft,
            end: Alignment.bottomRight,
          ).createShader(
            Rect.fromCircle(center: Offset(cx, cy), radius: size.width * 0.45),
          );

    canvas.save();
    canvas.translate(cx, cy);
    canvas.rotate(-6 * math.pi / 180);
    canvas.drawOval(
      Rect.fromCenter(
        center: Offset.zero,
        width: size.width * 0.74,
        height: size.height * 0.78,
      ),
      outer,
    );
    canvas.restore();

    final inner = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2
      ..color = AppTheme.mint;
    canvas.save();
    canvas.translate(cx - 4, cy);
    canvas.rotate(5 * math.pi / 180);
    canvas.drawOval(
      Rect.fromCenter(
        center: Offset.zero,
        width: size.width * 0.58,
        height: size.height * 0.65,
      ),
      inner,
    );
    canvas.restore();
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}

class _StudioPill extends StatelessWidget {
  const _StudioPill({
    required this.icon,
    required this.label,
    required this.color,
  });
  final IconData icon;
  final String label;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(999),
        color: color.withValues(alpha: 0.08),
        border: Border.all(color: color),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, color: color, size: 13),
          const SizedBox(width: 7),
          Text(
            label,
            style: GoogleFonts.spaceGrotesk(
              color: color,
              fontSize: 10.5,
              fontWeight: FontWeight.w700,
              letterSpacing: 1.2,
            ),
          ),
        ],
      ),
    );
  }
}

class _PrimaryCta extends StatelessWidget {
  const _PrimaryCta({required this.onPressed});
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTap: onPressed,
      child: Container(
        height: 52,
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(16),
          gradient: const LinearGradient(
            colors: [AppTheme.mint, Color(0xFF2DC7A8)],
            begin: Alignment.topCenter,
            end: Alignment.bottomCenter,
          ),
          boxShadow: const [
            BoxShadow(
              color: AppTheme.glowCyan,
              blurRadius: 20,
              spreadRadius: 1,
            ),
          ],
        ),
        alignment: Alignment.center,
        child: Row(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            const Icon(
              Icons.face_retouching_natural,
              color: Color(0xFF06141A),
              size: 20,
            ),
            const SizedBox(width: 8),
            Text(
              '착용하기',
              style: GoogleFonts.notoSansKr(
                color: const Color(0xFF06141A),
                fontSize: 15,
                fontWeight: FontWeight.w700,
                letterSpacing: -0.2,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _SecondaryCta extends StatelessWidget {
  const _SecondaryCta({required this.onPressed});
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTap: onPressed,
      child: Container(
        height: 52,
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(16),
          color: Colors.white.withValues(alpha: 0.03),
          border: Border.all(color: Colors.white.withValues(alpha: 0.14)),
        ),
        alignment: Alignment.center,
        child: Row(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            const Icon(
              Icons.camera_alt_outlined,
              color: AppTheme.studioText,
              size: 20,
            ),
            const SizedBox(width: 8),
            Text(
              '촬영하기',
              style: GoogleFonts.notoSansKr(
                color: AppTheme.studioText,
                fontSize: 15,
                fontWeight: FontWeight.w600,
                letterSpacing: -0.2,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
