import 'dart:math';

class Ids {
  Ids._();

  static final Random _rng = Random.secure();

  static String newMaskId() => 'msk_${_token(16)}';
  static String newPostId() => 'pst_${_token(16)}';
  static String newPurchaseId() => 'prc_${_token(16)}';
  static String newSeed() => _token(12);

  static String _token(int length) {
    const alphabet = '0123456789abcdefghjkmnpqrstvwxyz';
    final buf = StringBuffer();
    for (var i = 0; i < length; i++) {
      buf.write(alphabet[_rng.nextInt(alphabet.length)]);
    }
    return buf.toString();
  }
}
