import 'package:meta/meta.dart';

enum FeedSort {
  forYou,
  following,
  recent,
}

@immutable
class FeedQuery {
  const FeedQuery({
    this.sort = FeedSort.forYou,
    this.archetypeFamily,
    this.cursor,
    this.pageSize = 20,
  });

  final FeedSort sort;
  final String? archetypeFamily;
  final String? cursor;
  final int pageSize;

  FeedQuery copyWith({
    FeedSort? sort,
    String? archetypeFamily,
    String? cursor,
    int? pageSize,
  }) {
    return FeedQuery(
      sort: sort ?? this.sort,
      archetypeFamily: archetypeFamily ?? this.archetypeFamily,
      cursor: cursor ?? this.cursor,
      pageSize: pageSize ?? this.pageSize,
    );
  }
}
