import 'package:meta/meta.dart';

@immutable
class PromptAdvisorResult {
  const PromptAdvisorResult({
    required this.acceptable,
    required this.suggestions,
  });

  final bool acceptable;
  final List<String> suggestions;
}

abstract class PromptAdvisor {
  PromptAdvisorResult evaluate(String userPrompt);
}

class StubPromptAdvisor implements PromptAdvisor {
  const StubPromptAdvisor({this.minWordCount = 5});

  final int minWordCount;

  @override
  PromptAdvisorResult evaluate(String userPrompt) {
    final wordCount = userPrompt.trim().split(RegExp(r'\s+')).length;
    final acceptable = wordCount >= minWordCount;
    return PromptAdvisorResult(
      acceptable: acceptable,
      suggestions: acceptable
          ? const <String>[]
          : const <String>[
              '더 unique한 마스크를 위해 헤어/의상/액세서리 디테일을 추가해 보세요.',
            ],
    );
  }
}
