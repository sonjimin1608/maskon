import 'package:firebase_core/firebase_core.dart' show FirebaseOptions;
import 'package:flutter/foundation.dart'
    show defaultTargetPlatform, TargetPlatform;

/// Firebase 설정 파일
/// 
/// Firebase Console에서 프로젝트를 생성한 후,
/// `flutterfire configure` 명령어를 실행하면 이 파일이 자동 생성됩니다.
/// 
/// 아래는 플레이스홀더 값입니다. 실제 값으로 교체해야 합니다.
class DefaultFirebaseOptions {
  static FirebaseOptions get currentPlatform {
    switch (defaultTargetPlatform) {
      case TargetPlatform.android:
        return android;
      case TargetPlatform.iOS:
        return ios;
      case TargetPlatform.macOS:
        return macos;
      case TargetPlatform.windows:
        return web;
      case TargetPlatform.linux:
        return web;
      default:
        return web;
    }
  }

  static const FirebaseOptions android = FirebaseOptions(
    apiKey: 'AIzaSyCSuiKbVQlFpVULL43gXJVROOyjIJeWMuk',
    appId: '1:65308326897:android:ce10376d236bc94f732250',
    messagingSenderId: '65308326897',
    projectId: 'maskon-sns',
    storageBucket: 'maskon-sns.firebasestorage.app',
  );

  // TODO: Firebase Console에서 실제 값으로 교체하세요

  static const FirebaseOptions ios = FirebaseOptions(
    apiKey: 'AIzaSyBge6U6keXzI0-Hz0Z6foSRV5ZfatMVwZ8',
    appId: '1:65308326897:ios:06ac6739020be4df732250',
    messagingSenderId: '65308326897',
    projectId: 'maskon-sns',
    storageBucket: 'maskon-sns.firebasestorage.app',
    iosBundleId: 'com.maskon.maskon',
  );

  static const FirebaseOptions web = FirebaseOptions(
    apiKey: 'AIzaSyAG4JS_0_oKlqMJaJe8FP8lHMFMHPc513Q',
    appId: '1:65308326897:web:f41b975ae5876a0f732250',
    messagingSenderId: '65308326897',
    projectId: 'maskon-sns',
    authDomain: 'maskon-sns.firebaseapp.com',
    storageBucket: 'maskon-sns.firebasestorage.app',
  );

  static const FirebaseOptions macos = FirebaseOptions(
    apiKey: 'YOUR_MACOS_API_KEY',
    appId: 'YOUR_MACOS_APP_ID',
    messagingSenderId: 'YOUR_SENDER_ID',
    projectId: 'YOUR_PROJECT_ID',
    storageBucket: 'YOUR_PROJECT_ID.appspot.com',
    iosBundleId: 'com.maskon.app',
  );
}