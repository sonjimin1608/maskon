DateTime parseSupabaseDateTime(Object? value, {DateTime? fallback}) {
  if (value is DateTime) {
    return value.toLocal();
  }

  if (value is String) {
    final normalizedValue = _normalizeSupabaseDateTimeString(value);
    final parsed = DateTime.tryParse(normalizedValue);
    return parsed?.toLocal() ?? fallback?.toLocal() ?? DateTime.now();
  }

  if (value is int) {
    return DateTime.fromMillisecondsSinceEpoch(value, isUtc: true).toLocal();
  }

  if (value is double) {
    return DateTime.fromMillisecondsSinceEpoch(
      value.toInt(),
      isUtc: true,
    ).toLocal();
  }

  return fallback?.toLocal() ?? DateTime.now();
}

String _normalizeSupabaseDateTimeString(String value) {
  final trimmed = value.trim();
  if (trimmed.isEmpty) {
    return trimmed;
  }

  final hasTime = trimmed.contains('T') || trimmed.contains(' ');
  final hasTimeZone =
      hasTime && RegExp(r'(?:[zZ]|[+-]\d{2}(?::?\d{2})?)$').hasMatch(trimmed);
  return hasTimeZone ? trimmed : '${trimmed}Z';
}

int parseSupabaseInt(Object? value, {int fallback = 0}) {
  if (value is int) {
    return value;
  }

  if (value is double) {
    return value.toInt();
  }

  if (value is String) {
    return int.tryParse(value) ?? fallback;
  }

  return fallback;
}

bool parseSupabaseBool(Object? value, {bool fallback = false}) {
  if (value is bool) {
    return value;
  }

  if (value is String) {
    return value.toLowerCase() == 'true';
  }

  return fallback;
}

List<String> parseSupabaseStringList(Object? value) {
  if (value is Iterable) {
    return value.map((item) => item.toString()).toList();
  }

  return const [];
}

String parseSupabaseString(Object? value, {String fallback = ''}) {
  if (value == null) {
    return fallback;
  }

  return value.toString();
}
