import 'package:flutter_test/flutter_test.dart';
import 'package:maskon/widgets/mask_generation_progress.dart';

void main() {
  test('estimated mask generation progress follows the 90 second estimate', () {
    expect(estimatedMaskGenerationProgressPercent(Duration.zero), 0);
    expect(
      estimatedMaskGenerationProgressPercent(const Duration(seconds: 45)),
      50,
    );
    expect(
      estimatedMaskGenerationProgressPercent(const Duration(seconds: 90)),
      99,
    );
    expect(
      estimatedMaskGenerationProgressPercent(const Duration(seconds: 120)),
      99,
    );
  });
}
