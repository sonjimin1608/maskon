import 'package:flutter/material.dart';

import '../../config/theme.dart';

/// Twilight-magic bottom nav.
/// home, search, create, profile.
class MaskOnBottomNav extends StatelessWidget {
  const MaskOnBottomNav({
    super.key,
    required this.activeIndex,
    required this.onTap,
  });

  /// Mock convention: index 2 is the center "create" button.
  final int activeIndex;
  final ValueChanged<int> onTap;

  @override
  Widget build(BuildContext context) {
    const items = <_NavItem>[
      _NavItem(id: 'home', icon: Icons.home_outlined, activeIcon: Icons.home_rounded),
      _NavItem(id: 'search', icon: Icons.search, activeIcon: Icons.search),
      _NavItem(id: 'create', icon: Icons.photo_camera_outlined, center: true),
      _NavItem(id: 'profile', icon: Icons.person_outline, activeIcon: Icons.person),
    ];

    return Container(
      padding: const EdgeInsets.fromLTRB(14, 12, 14, 26),
      decoration: BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [Colors.transparent, AppTheme.shell.withValues(alpha: 0.92), AppTheme.shell],
          stops: const [0.0, 0.65, 1.0],
        ),
      ),
      child: Container(
        decoration: BoxDecoration(
          color: AppTheme.navBg,
          borderRadius: BorderRadius.circular(30),
          border: Border.all(color: Colors.white.withValues(alpha: 0.07)),
          boxShadow: [
            BoxShadow(
              color: const Color(0xFF1F1238).withValues(alpha: 0.25),
              blurRadius: 32,
              offset: const Offset(0, 12),
            ),
          ],
        ),
        padding: const EdgeInsets.symmetric(vertical: 10, horizontal: 10),
        child: Row(
          mainAxisAlignment: MainAxisAlignment.spaceAround,
          children: List.generate(items.length, (i) {
            final item = items[i];
            if (item.center) {
              return Expanded(
                child: SizedBox(
                  height: 64,
                  child: Center(child: _CenterButton(onTap: () => onTap(i))),
                ),
              );
            }
            return Expanded(
              child: _NavButton(
                item: item,
                active: activeIndex == i,
                onTap: () => onTap(i),
              ),
            );
          }),
        ),
      ),
    );
  }
}

class _NavItem {
  const _NavItem({
    required this.id,
    required this.icon,
    this.activeIcon,
    this.center = false,
  });
  final String id;
  final IconData icon;
  final IconData? activeIcon;
  final bool center;
}

class _NavButton extends StatelessWidget {
  const _NavButton({
    required this.item,
    required this.active,
    required this.onTap,
  });

  final _NavItem item;
  final bool active;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final color = active ? Colors.white : AppTheme.textOnDarkSoft;
    return InkResponse(
      onTap: onTap,
      radius: 28,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(active ? (item.activeIcon ?? item.icon) : item.icon,
                color: color, size: 26),
            const SizedBox(height: 5),
            AnimatedContainer(
              duration: const Duration(milliseconds: 180),
              width: active ? 4 : 0,
              height: 4,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: active ? AppTheme.pink : Colors.transparent,
                boxShadow: active
                    ? const [
                        BoxShadow(color: AppTheme.glowPink, blurRadius: 6),
                      ]
                    : null,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _CenterButton extends StatelessWidget {
  const _CenterButton({required this.onTap});
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Transform.translate(
      offset: const Offset(0, -14),
      child: GestureDetector(
        onTap: onTap,
        child: SizedBox(
          width: 64,
          height: 64,
          child: Stack(
            alignment: Alignment.center,
            children: [
              // neon ring
              Container(
                width: 64,
                height: 64,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  gradient: const SweepGradient(
                    startAngle: 0.0,
                    endAngle: 6.28,
                    colors: [
                      AppTheme.cyan,
                      AppTheme.pink,
                      AppTheme.cyan,
                    ],
                  ),
                  boxShadow: const [
                    BoxShadow(color: AppTheme.glowPink, blurRadius: 14),
                    BoxShadow(color: AppTheme.glowCyan, blurRadius: 18),
                  ],
                ),
              ),
              // inner cap
              Container(
                width: 56,
                height: 56,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: AppTheme.navBg,
                  border: Border.all(
                    color: Colors.black.withValues(alpha: 0.6),
                    width: 2,
                  ),
                ),
                child: const Icon(
                  Icons.photo_camera_outlined,
                  color: Colors.white,
                  size: 26,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
