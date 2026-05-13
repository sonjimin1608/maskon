import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import '../config/theme.dart';
import '../services/gemini_image_sheet_client.dart';

class MaskPreferencePicker extends StatelessWidget {
  const MaskPreferencePicker({
    super.key,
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
