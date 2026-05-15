import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import '../config/theme.dart';
import '../services/gemini_image_sheet_client.dart';
import 'mask_option_swatch.dart';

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
    final swatch = maskOptionSwatchColors(option.id);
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
            if (swatch != null)
              MaskOptionSwatch(colors: swatch)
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
      if (optionId == 'male') return Icons.male;
      if (optionId == 'female') return Icons.female;
      return Icons.person_outline;
    }
    if (categoryId == 'style') return Icons.brush_outlined;
    if (categoryId == 'mood') return Icons.auto_awesome;
    if (categoryId == 'faceType') return Icons.face_6_outlined;
    if (categoryId == 'eyes') return Icons.visibility_outlined;
    if (categoryId == 'eyeColor') return Icons.color_lens_outlined;
    if (categoryId == 'expression') return Icons.sentiment_satisfied_alt;
    if (categoryId == 'skinTone') return Icons.face_retouching_natural;
    if (categoryId == 'bangs') return Icons.content_cut;
    return Icons.tune;
  }
}
