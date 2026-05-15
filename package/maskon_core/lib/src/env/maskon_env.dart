import 'package:meta/meta.dart';

@immutable
class MaskonEnv {
  const MaskonEnv({required this.supabaseUrl, required this.supabaseAnonKey});

  final String supabaseUrl;
  final String supabaseAnonKey;

  static const MaskonEnv empty = MaskonEnv(
    supabaseUrl: '',
    supabaseAnonKey: '',
  );
}
