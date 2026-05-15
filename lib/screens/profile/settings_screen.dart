import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:provider/provider.dart';

import '../../config/theme.dart';
import '../../models/user_model.dart';
import '../../providers/auth_provider.dart';

class SettingsScreen extends StatelessWidget {
  const SettingsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthProvider>();
    final user = auth.user;
    final activeIdentity = auth.activeIdentity;
    final canDeleteSubAccount =
        activeIdentity != null && !activeIdentity.isPrimary;
    final busy = auth.isDeletingAccount;

    return Scaffold(
      backgroundColor: AppTheme.shell,
      appBar: AppBar(title: const Text('설정')),
      body: SafeArea(
        top: false,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(22, 12, 22, 32),
          children: [
            _SettingsPanel(
              title: '계정',
              children: [
                _InfoRow(
                  icon: Icons.person_outline,
                  title: '현재 계정',
                  subtitle: activeIdentity?.displayHandle ?? auth.activeHandle,
                ),
                const SizedBox(height: 12),
                _ActionRow(
                  icon: Icons.person_remove_outlined,
                  title: '현재 부계정 삭제',
                  subtitle: canDeleteSubAccount
                      ? '이 부계정의 게시물, 댓글, 마스크가 삭제됩니다.'
                      : '삭제할 부계정으로 전환하면 사용할 수 있습니다.',
                  enabled: canDeleteSubAccount && !busy,
                  destructive: true,
                  onTap: () => _confirmDeleteIdentity(context, activeIdentity),
                ),
              ],
            ),
            const SizedBox(height: 18),
            _SettingsPanel(
              title: '탈퇴',
              children: [
                _ActionRow(
                  icon: Icons.warning_amber_rounded,
                  title: '본계정 탈퇴',
                  subtitle: '본계정과 모든 부계정, 게시물, 댓글, 마스크가 삭제됩니다.',
                  enabled: user != null && !busy,
                  destructive: true,
                  onTap: () => _confirmDeleteAccount(context),
                ),
              ],
            ),
            if (busy) ...[
              const SizedBox(height: 18),
              const Center(child: CircularProgressIndicator()),
            ],
          ],
        ),
      ),
    );
  }

  Future<void> _confirmDeleteIdentity(
    BuildContext context,
    MaskIdentityModel? identity,
  ) async {
    if (identity == null || identity.isPrimary) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('부계정을 삭제할까요?'),
        content: Text(
          '${identity.displayHandle}\n\n이 부계정의 게시물, 댓글, 마스크가 삭제됩니다. 이 작업은 되돌릴 수 없습니다.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('취소'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: AppTheme.pink),
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('삭제'),
          ),
        ],
      ),
    );
    if (confirmed != true || !context.mounted) return;

    final auth = context.read<AuthProvider>();
    final deleted = await auth.deleteActiveSecondaryIdentity();
    if (!context.mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(
          deleted ? '부계정을 삭제했습니다.' : auth.errorMessage ?? '부계정 삭제에 실패했습니다.',
        ),
      ),
    );
  }

  Future<void> _confirmDeleteAccount(BuildContext context) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('본계정을 탈퇴할까요?'),
        content: const Text(
          '본계정과 모든 부계정, 게시물, 댓글, 마스크가 삭제됩니다. 이 작업은 되돌릴 수 없습니다.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('취소'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: AppTheme.pink),
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('탈퇴'),
          ),
        ],
      ),
    );
    if (confirmed != true || !context.mounted) return;

    final auth = context.read<AuthProvider>();
    final deleted = await auth.deleteCurrentAccount();
    if (!context.mounted) return;
    if (deleted) {
      Navigator.of(context).popUntil((route) => route.isFirst);
      return;
    }
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(auth.errorMessage ?? '본계정 탈퇴에 실패했습니다.')),
    );
  }
}

class _SettingsPanel extends StatelessWidget {
  const _SettingsPanel({required this.title, required this.children});

  final String title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: AppTheme.cardBg,
        borderRadius: BorderRadius.circular(18),
        border: Border.all(color: AppTheme.surfaceEdge),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            title,
            style: GoogleFonts.notoSansKr(
              color: AppTheme.textOnCard,
              fontSize: 16,
              fontWeight: FontWeight.w800,
            ),
          ),
          const SizedBox(height: 14),
          ...children,
        ],
      ),
    );
  }
}

class _InfoRow extends StatelessWidget {
  const _InfoRow({
    required this.icon,
    required this.title,
    required this.subtitle,
  });

  final IconData icon;
  final String title;
  final String subtitle;

  @override
  Widget build(BuildContext context) {
    return _SettingsRow(
      icon: icon,
      title: title,
      subtitle: subtitle,
      destructive: false,
      enabled: false,
    );
  }
}

class _ActionRow extends StatelessWidget {
  const _ActionRow({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.enabled,
    required this.destructive,
    required this.onTap,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final bool enabled;
  final bool destructive;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return _SettingsRow(
      icon: icon,
      title: title,
      subtitle: subtitle,
      destructive: destructive,
      enabled: enabled,
      onTap: enabled ? onTap : null,
    );
  }
}

class _SettingsRow extends StatelessWidget {
  const _SettingsRow({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.destructive,
    required this.enabled,
    this.onTap,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final bool destructive;
  final bool enabled;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final color = destructive ? AppTheme.pink : AppTheme.textOnLight;
    final effectiveColor = enabled ? color : AppTheme.textOnLightMut;
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(14),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(icon, color: effectiveColor, size: 22),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    title,
                    style: GoogleFonts.notoSansKr(
                      color: effectiveColor,
                      fontSize: 14,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                  const SizedBox(height: 3),
                  Text(
                    subtitle,
                    style: GoogleFonts.notoSansKr(
                      color: AppTheme.textOnLightSoft,
                      fontSize: 12.5,
                      height: 1.35,
                      fontWeight: FontWeight.w500,
                    ),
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
