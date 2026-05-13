import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import '../../config/theme.dart';

/// 04 쇼츠 — single-short-at-a-time vertical viewer.
/// Light shell on the outside, dark video poster card inside.
class ShortsScreen extends StatelessWidget {
  const ShortsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Container(
      color: AppTheme.shell,
      child: SafeArea(
        bottom: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(18, 12, 18, 110),
          child: _ShortCard(
            handle: '@yuna.mask',
            caption: '오늘의 장면 · 한강에서 마스크 한 컷',
            tags: const ['#오늘의얼굴', '#한강'],
            likes: '12.4K',
            comments: '328',
            shares: '52',
            audio: '내가 만든 사운드 · 원본',
          ),
        ),
      ),
    );
  }
}

class _ShortCard extends StatelessWidget {
  const _ShortCard({
    required this.handle,
    required this.caption,
    required this.tags,
    required this.likes,
    required this.comments,
    required this.shares,
    required this.audio,
  });

  final String handle;
  final String caption;
  final List<String> tags;
  final String likes;
  final String comments;
  final String shares;
  final String audio;

  @override
  Widget build(BuildContext context) {
    const accent = AppTheme.pink;
    return ClipRRect(
      borderRadius: BorderRadius.circular(24),
      child: Container(
        decoration: BoxDecoration(
          gradient: const LinearGradient(
            colors: [Color(0xFF1A1130), Color(0xFF0B0620)],
            begin: Alignment.topCenter,
            end: Alignment.bottomCenter,
          ),
          borderRadius: BorderRadius.circular(24),
          border: Border.all(
            color: Colors.white.withValues(alpha: 0.06),
          ),
          boxShadow: [
            BoxShadow(
              color: const Color(0xFF1F1238).withValues(alpha: 0.40),
              blurRadius: 50,
              offset: const Offset(0, 24),
              spreadRadius: -22,
            ),
          ],
        ),
        child: Stack(
          fit: StackFit.expand,
          children: [
            // ambient nebula halos
            Positioned.fill(
              child: IgnorePointer(
                child: CustomPaint(painter: _NebulaPainter(accent)),
              ),
            ),
            // poster art — large mask glyph
            Center(
              child: Container(
                width: 110,
                height: 110,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: Colors.white.withValues(alpha: 0.06),
                  border: Border.all(
                    color: Colors.white.withValues(alpha: 0.10),
                  ),
                ),
                child: const Icon(
                  Icons.theater_comedy,
                  color: Colors.white,
                  size: 48,
                ),
              ),
            ),
            // progress bar
            Positioned(
              top: 12,
              left: 14,
              right: 14,
              child: ClipRRect(
                borderRadius: BorderRadius.circular(999),
                child: Container(
                  height: 2.5,
                  color: Colors.white.withValues(alpha: 0.22),
                  child: FractionallySizedBox(
                    alignment: Alignment.centerLeft,
                    widthFactor: 0.34,
                    child: Container(
                      decoration: BoxDecoration(
                        color: Colors.white,
                        boxShadow: [
                          BoxShadow(
                            color: Colors.white.withValues(alpha: 0.55),
                            blurRadius: 6,
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
              ),
            ),
            // LIVE SHORT pill
            Positioned(
              top: 28,
              right: 14,
              child: _LivePill(accent: accent),
            ),
            // right rail
            Positioned(
              right: 12,
              bottom: 110,
              child: _RightRail(
                likes: likes,
                comments: comments,
                shares: shares,
              ),
            ),
            // bottom overlay
            Positioned(
              left: 14,
              right: 70,
              bottom: 14,
              child: _BottomOverlay(
                handle: handle,
                caption: caption,
                tags: tags,
                audio: audio,
              ),
            ),
            // SHORT · 01 chip
            Positioned(
              bottom: 110,
              left: 0,
              right: 0,
              child: IgnorePointer(
                child: Center(
                  child: Padding(
                    padding: const EdgeInsets.only(top: 130),
                    child: Text(
                      'SHORT · 01',
                      style: GoogleFonts.spaceGrotesk(
                        color: Colors.white.withValues(alpha: 0.55),
                        fontSize: 10.5,
                        fontWeight: FontWeight.w600,
                        letterSpacing: 2.5,
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _LivePill extends StatelessWidget {
  const _LivePill({required this.accent});
  final Color accent;
  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(999),
        color: Colors.white.withValues(alpha: 0.10),
        border: Border.all(color: Colors.white.withValues(alpha: 0.16)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: 5,
            height: 5,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: accent,
              boxShadow: [
                BoxShadow(color: accent, blurRadius: 6),
              ],
            ),
          ),
          const SizedBox(width: 6),
          Text(
            'LIVE SHORT',
            style: GoogleFonts.spaceGrotesk(
              color: Colors.white,
              fontSize: 10,
              fontWeight: FontWeight.w700,
              letterSpacing: 1,
            ),
          ),
        ],
      ),
    );
  }
}

class _RightRail extends StatelessWidget {
  const _RightRail({
    required this.likes,
    required this.comments,
    required this.shares,
  });
  final String likes;
  final String comments;
  final String shares;

  @override
  Widget build(BuildContext context) {
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        // author avatar with follow plus
        SizedBox(
          width: 44,
          height: 52,
          child: Stack(
            clipBehavior: Clip.none,
            alignment: Alignment.topCenter,
            children: [
              Container(
                width: 44,
                height: 44,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  gradient: const LinearGradient(
                    colors: [AppTheme.pink, AppTheme.cyan],
                    begin: Alignment.topLeft,
                    end: Alignment.bottomRight,
                  ),
                  border: Border.all(
                    color: Colors.white.withValues(alpha: 0.85),
                    width: 2,
                  ),
                ),
              ),
              Positioned(
                bottom: -4,
                child: Container(
                  width: 18,
                  height: 18,
                  decoration: const BoxDecoration(
                    shape: BoxShape.circle,
                    color: AppTheme.pink,
                  ),
                  child: const Icon(Icons.add, color: Colors.white, size: 12),
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 14),
        _RailButton(icon: Icons.favorite_border, count: likes),
        const SizedBox(height: 14),
        _RailButton(icon: Icons.mode_comment_outlined, count: comments),
        const SizedBox(height: 14),
        _RailButton(icon: Icons.send_outlined, count: shares),
        const SizedBox(height: 14),
        const _RailButton(icon: Icons.more_horiz),
      ],
    );
  }
}

class _RailButton extends StatelessWidget {
  const _RailButton({required this.icon, this.count});
  final IconData icon;
  final String? count;

  @override
  Widget build(BuildContext context) {
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: 44,
          height: 44,
          decoration: BoxDecoration(
            shape: BoxShape.circle,
            color: Colors.white.withValues(alpha: 0.10),
            border: Border.all(color: Colors.white.withValues(alpha: 0.18)),
          ),
          child: Icon(icon, color: Colors.white, size: 22),
        ),
        if (count != null) ...[
          const SizedBox(height: 4),
          Text(
            count!,
            style: GoogleFonts.spaceGrotesk(
              color: Colors.white,
              fontSize: 11,
              fontWeight: FontWeight.w600,
              letterSpacing: 0.2,
            ),
          ),
        ],
      ],
    );
  }
}

class _BottomOverlay extends StatelessWidget {
  const _BottomOverlay({
    required this.handle,
    required this.caption,
    required this.tags,
    required this.audio,
  });
  final String handle;
  final String caption;
  final List<String> tags;
  final String audio;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        Row(
          children: [
            Text(
              handle,
              style: GoogleFonts.notoSansKr(
                color: Colors.white,
                fontSize: 14.5,
                fontWeight: FontWeight.w700,
                letterSpacing: -0.2,
              ),
            ),
            const SizedBox(width: 8),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(999),
                color: Colors.white.withValues(alpha: 0.14),
                border: Border.all(
                  color: Colors.white.withValues(alpha: 0.30),
                ),
              ),
              child: Text(
                '팔로우',
                style: GoogleFonts.notoSansKr(
                  color: Colors.white,
                  fontSize: 11.5,
                  fontWeight: FontWeight.w600,
                  letterSpacing: -0.1,
                ),
              ),
            ),
          ],
        ),
        const SizedBox(height: 8),
        RichText(
          text: TextSpan(
            style: GoogleFonts.notoSansKr(
              color: Colors.white.withValues(alpha: 0.92),
              fontSize: 13.5,
              fontWeight: FontWeight.w400,
              letterSpacing: -0.1,
              height: 1.45,
            ),
            children: [
              TextSpan(text: '$caption '),
              TextSpan(
                text: tags.join(' '),
                style: const TextStyle(color: AppTheme.cyan),
              ),
            ],
          ),
        ),
        const SizedBox(height: 10),
        // audio strip
        Container(
          padding: const EdgeInsets.fromLTRB(6, 5, 10, 5),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(999),
            color: Colors.black.withValues(alpha: 0.30),
            border: Border.all(
              color: Colors.white.withValues(alpha: 0.10),
            ),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Container(
                width: 20,
                height: 20,
                decoration: const BoxDecoration(
                  shape: BoxShape.circle,
                  gradient: LinearGradient(
                    colors: [AppTheme.pink, AppTheme.cyan],
                    begin: Alignment.topLeft,
                    end: Alignment.bottomRight,
                  ),
                ),
                child: const Icon(
                  Icons.music_note,
                  color: Colors.white,
                  size: 12,
                ),
              ),
              const SizedBox(width: 8),
              Flexible(
                child: Text(
                  audio,
                  overflow: TextOverflow.ellipsis,
                  style: GoogleFonts.notoSansKr(
                    color: Colors.white.withValues(alpha: 0.88),
                    fontSize: 11.5,
                    fontWeight: FontWeight.w500,
                    letterSpacing: -0.1,
                  ),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _NebulaPainter extends CustomPainter {
  _NebulaPainter(this.accent);
  final Color accent;

  @override
  void paint(Canvas canvas, Size size) {
    final p1 = Paint()
      ..shader = RadialGradient(
        colors: [
          const Color(0xFF503C8C).withValues(alpha: 0.45),
          Colors.transparent,
        ],
      ).createShader(
        Rect.fromCircle(
          center: Offset(size.width * 0.5, size.height * 0.2),
          radius: size.width * 0.6,
        ),
      );
    canvas.drawRect(Offset.zero & size, p1);

    final p2 = Paint()
      ..shader = RadialGradient(
        colors: [accent.withValues(alpha: 0.33), Colors.transparent],
      ).createShader(
        Rect.fromCircle(
          center: Offset(size.width * 0.85, size.height * 0.9),
          radius: size.width * 0.5,
        ),
      );
    canvas.drawRect(Offset.zero & size, p2);
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}
