DateTime parseSupabaseDateTime(Object? value, {DateTime? fallback}) {
  if (value is DateTime) {
    return value;
  }

  if (value is String) {
    return DateTime.tryParse(value) ?? fallback ?? DateTime.now();
  }

  if (value is int) {
    return DateTime.fromMillisecondsSinceEpoch(value);
  }

  if (value is double) {
    return DateTime.fromMillisecondsSinceEpoch(value.toInt());
  }

  return fallback ?? DateTime.now();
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
