import 'package:flutter/material.dart';

import '../../config/theme.dart';
import '../camera/mask_try_on_screen.dart';
import '../create_post/create_post_screen.dart';

class MaskStudioScreen extends StatelessWidget {
  const MaskStudioScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppTheme.darkBg,
      body: SafeArea(
        child: CustomScrollView(
          slivers: [
            SliverAppBar(
              pinned: true,
              backgroundColor: AppTheme.darkBg,
              leading: IconButton(
                tooltip: '닫기',
                icon: const Icon(Icons.close),
                onPressed: () => Navigator.of(context).pop(),
              ),
              title: const Text(
                '마스크 스튜디오',
                style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800),
              ),
            ),
            SliverPadding(
              padding: const EdgeInsets.fromLTRB(20, 12, 20, 28),
              sliver: SliverList.list(
                children: [
                  _StudioHero(
                    onTryOn: () => Navigator.of(context).push(
                      MaterialPageRoute<void>(
                        builder: (_) => const MaskTryOnScreen(),
                      ),
                    ),
                    onShare: () => Navigator.of(context).push(
                      MaterialPageRoute<void>(
                        builder: (_) => const CreatePostScreen(),
                      ),
                    ),
                  ),
                  const SizedBox(height: 22),
                  const _SectionTitle(
                    title: '오늘 쓸 얼굴',
                    subtitle: '촬영 전에 정체성을 먼저 고르세요.',
                  ),
                  const SizedBox(height: 12),
                  const _MaskSlotRow(),
                  const SizedBox(height: 24),
                  const _SectionTitle(
                    title: '스튜디오 루틴',
                    subtitle: '대회 시연에서도 한 손으로 자연스럽게 이어지는 흐름입니다.',
                  ),
                  const SizedBox(height: 12),
                  const _RoutineStep(
                    number: '01',
                    icon: Icons.face_retouching_natural,
                    title: '착용',
                    body: '마스크를 얼굴에 얹고 분위기를 확인합니다.',
                  ),
                  const _RoutineStep(
                    number: '02',
                    icon: Icons.camera_alt_outlined,
                    title: '포착',
                    body: '순간을 찍거나 갤러리에서 장면을 가져옵니다.',
                  ),
                  const _RoutineStep(
                    number: '03',
                    icon: Icons.auto_awesome,
                    title: '공유',
                    body: '오늘의 얼굴로 피드에 올라갑니다.',
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _StudioHero extends StatelessWidget {
  const _StudioHero({required this.onTryOn, required this.onShare});

  final VoidCallback onTryOn;
  final VoidCallback onShare;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        color: AppTheme.darkSurface,
        borderRadius: BorderRadius.circular(28),
        border: Border.all(color: Colors.white.withValues(alpha: 0.08)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            height: 300,
            width: double.infinity,
            decoration: BoxDecoration(
              color: const Color(0xFF171717),
              borderRadius: BorderRadius.circular(24),
            ),
            child: Stack(
              children: [
                Positioned.fill(child: CustomPaint(painter: _StagePainter())),
                Center(
                  child: Container(
                    width: 172,
                    height: 220,
                    decoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(88),
                      border: Border.all(
                        color: AppTheme.maskTeal.withValues(alpha: 0.7),
                        width: 2,
                      ),
                    ),
                    child: const Icon(
                      Icons.face_retouching_natural,
                      size: 84,
                      color: AppTheme.darkTextPrimary,
                    ),
                  ),
                ),
                Positioned(
                  left: 18,
                  top: 18,
                  child: _Pill(
                    icon: Icons.wb_twilight_outlined,
                    label: 'ACTIVE FACE',
                    color: AppTheme.maskTeal,
                  ),
                ),
                Positioned(
                  right: 18,
                  bottom: 18,
                  child: _Pill(
                    icon: Icons.videocam_outlined,
                    label: 'STUDIO READY',
                    color: AppTheme.maskYellow,
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 18),
          const Text(
            '오늘의 얼굴을 먼저 고르고 시작하세요',
            style: TextStyle(
              fontSize: 24,
              fontWeight: FontWeight.w800,
              height: 1.18,
            ),
          ),
          const SizedBox(height: 8),
          Text(
            'MaskOn은 게시물을 올리는 앱이 아니라, 새로운 정체성을 착용하고 장면을 만드는 SNS입니다.',
            style: TextStyle(
              color: AppTheme.darkTextSecondary,
              fontSize: 14,
              height: 1.45,
            ),
          ),
          const SizedBox(height: 18),
          Row(
            children: [
              Expanded(
                child: FilledButton.icon(
                  onPressed: onTryOn,
                  icon: const Icon(Icons.face_6_outlined),
                  label: const Text('착용하기'),
                  style: FilledButton.styleFrom(
                    backgroundColor: AppTheme.maskTeal,
                    foregroundColor: Colors.black,
                    minimumSize: const Size.fromHeight(52),
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(16),
                    ),
                  ),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: OutlinedButton.icon(
                  onPressed: onShare,
                  icon: const Icon(Icons.add_photo_alternate_outlined),
                  label: const Text('공유하기'),
                  style: OutlinedButton.styleFrom(
                    foregroundColor: AppTheme.darkTextPrimary,
                    minimumSize: const Size.fromHeight(52),
                    side: BorderSide(
                      color: Colors.white.withValues(alpha: 0.18),
                    ),
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(16),
                    ),
                  ),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _MaskSlotRow extends StatelessWidget {
  const _MaskSlotRow();

  @override
  Widget build(BuildContext context) {
    const slots = [
      ('Red Signal', '활성', AppTheme.accentRed, Icons.local_fire_department),
      ('Neon Veil', '준비중', AppTheme.maskTeal, Icons.bolt),
      ('Soft Ghost', '차분', AppTheme.maskBlue, Icons.nightlight_outlined),
    ];

    return SizedBox(
      height: 132,
      child: ListView.separated(
        scrollDirection: Axis.horizontal,
        itemCount: slots.length,
        separatorBuilder: (context, index) => const SizedBox(width: 12),
        itemBuilder: (context, index) {
          final slot = slots[index];
          return Container(
            width: 148,
            padding: const EdgeInsets.all(14),
            decoration: BoxDecoration(
              color: AppTheme.darkSurface,
              borderRadius: BorderRadius.circular(22),
              border: Border.all(
                color: slot.$3.withValues(alpha: index == 0 ? 0.5 : 0.18),
              ),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(slot.$4, color: slot.$3, size: 28),
                const Spacer(),
                Text(
                  slot.$1,
                  style: const TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w800,
                  ),
                ),
                const SizedBox(height: 4),
                Text(
                  slot.$2,
                  style: TextStyle(
                    color: AppTheme.darkTextSecondary,
                    fontSize: 12,
                  ),
                ),
              ],
            ),
          );
        },
      ),
    );
  }
}

class _RoutineStep extends StatelessWidget {
  const _RoutineStep({
    required this.number,
    required this.icon,
    required this.title,
    required this.body,
  });

  final String number;
  final IconData icon;
  final String title;
  final String body;

  @override
  Widget build(BuildContext context) {
    return Container(
      margin: const EdgeInsets.only(bottom: 10),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: AppTheme.darkSurface,
        borderRadius: BorderRadius.circular(18),
      ),
      child: Row(
        children: [
          Text(
            number,
            style: const TextStyle(
              color: AppTheme.maskTeal,
              fontWeight: FontWeight.w900,
            ),
          ),
          const SizedBox(width: 14),
          Icon(icon, color: AppTheme.darkTextPrimary),
          const SizedBox(width: 14),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  title,
                  style: const TextStyle(fontWeight: FontWeight.w800),
                ),
                const SizedBox(height: 3),
                Text(
                  body,
                  style: TextStyle(
                    color: AppTheme.darkTextSecondary,
                    fontSize: 13,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _SectionTitle extends StatelessWidget {
  const _SectionTitle({required this.title, required this.subtitle});

  final String title;
  final String subtitle;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          title,
          style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800),
        ),
        const SizedBox(height: 4),
        Text(
          subtitle,
          style: TextStyle(color: AppTheme.darkTextSecondary, fontSize: 13),
        ),
      ],
    );
  }
}

class _Pill extends StatelessWidget {
  const _Pill({required this.icon, required this.label, required this.color});

  final IconData icon;
  final String label;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
      decoration: BoxDecoration(
        color: Colors.black.withValues(alpha: 0.56),
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: color.withValues(alpha: 0.5)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, color: color, size: 14),
          const SizedBox(width: 6),
          Text(
            label,
            style: const TextStyle(fontSize: 11, fontWeight: FontWeight.w800),
          ),
        ],
      ),
    );
  }
}

class _StagePainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    final gridPaint = Paint()
      ..color = Colors.white.withValues(alpha: 0.05)
      ..strokeWidth = 1;
    for (var y = 32.0; y < size.height; y += 32) {
      canvas.drawLine(Offset(0, y), Offset(size.width, y), gridPaint);
    }
    for (var x = 32.0; x < size.width; x += 32) {
      canvas.drawLine(Offset(x, 0), Offset(x, size.height), gridPaint);
    }

    final stagePaint = Paint()
      ..shader = AppTheme.maskGradient.createShader(
        Rect.fromLTWH(0, 0, size.width, size.height),
      )
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2;
    final rect = Rect.fromCenter(
      center: Offset(size.width / 2, size.height / 2),
      width: size.width * 0.68,
      height: size.height * 0.78,
    );
    canvas.drawRRect(
      RRect.fromRectAndRadius(rect, const Radius.circular(110)),
      stagePaint,
    );
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}
