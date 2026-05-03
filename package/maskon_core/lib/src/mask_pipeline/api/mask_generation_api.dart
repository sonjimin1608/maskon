import 'package:meta/meta.dart';

@immutable
class MultiViewSheet {
  const MultiViewSheet({
    required this.gridImageBytes,
    required this.layoutDescriptor,
    required this.chiralityToken,
    required this.modelId,
  });

  final List<int> gridImageBytes;
  final String layoutDescriptor;
  final String chiralityToken;
  final String modelId;
}

abstract class MaskGenerationApi {
  String get providerId;

  Future<MultiViewSheet> generateMultiViewGrid({
    required String prompt,
    required Map<String, Object> parametricVariation,
    required String archetypeId,
  });
}

class MaskGenerationApiException implements Exception {
  MaskGenerationApiException(this.providerId, this.code, this.message);

  final String providerId;
  final String code;
  final String message;

  @override
  String toString() =>
      'MaskGenerationApiException($providerId/$code): $message';
}
