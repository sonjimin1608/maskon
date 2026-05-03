import 'package:meta/meta.dart';

@immutable
sealed class Result<T, E> {
  const Result();

  R when<R>({
    required R Function(T value) ok,
    required R Function(E error) err,
  }) {
    final self = this;
    if (self is Ok<T, E>) return ok(self.value);
    return err((self as Err<T, E>).error);
  }
}

@immutable
final class Ok<T, E> extends Result<T, E> {
  const Ok(this.value);
  final T value;
}

@immutable
final class Err<T, E> extends Result<T, E> {
  const Err(this.error);
  final E error;
}
