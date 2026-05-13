import 'package:timeago/timeago.dart' as timeago;

const Duration _koreanUtcOffset = Duration(hours: 9);

DateTime toKoreanTime(DateTime instant) =>
    instant.toUtc().add(_koreanUtcOffset);

DateTime koreanNow() => DateTime.now().toUtc().add(_koreanUtcOffset);

String formatKoreanTimeAgo(DateTime instant) {
  return timeago.format(
    toKoreanTime(instant),
    locale: 'ko',
    clock: koreanNow(),
  );
}
