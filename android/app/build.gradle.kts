plugins {
    id("com.android.application")
    // START: FlutterFire Configuration
    id("com.google.gms.google-services")
    // END: FlutterFire Configuration
    id("kotlin-android")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

android {
    namespace = "com.maskon.maskon"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = JavaVersion.VERSION_17.toString()
    }

    defaultConfig {
        // TODO: Specify your own unique Application ID (https://developer.android.com/studio/build/application-id.html).
        applicationId = "com.maskon.maskon"
        // MediaPipe Tasks Vision 0.10.x 가 minSdk 24 요구. CameraX/Filament/ONNX 모두 충족.
        minSdk = maxOf(flutter.minSdkVersion, 24)
        targetSdk = flutter.targetSdkVersion
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    buildTypes {
        release {
            // TODO: Add your own signing config for the release build.
            // Signing with the debug keys for now, so `flutter run --release` works.
            signingConfig = signingConfigs.getByName("debug")
        }
    }

    androidResources {
        // MediaPipe FaceLandmarker 모델 (.task) 은 raw asset 으로 압축 없이 로드되어야 함.
        noCompress.addAll(listOf("task", "tflite", "onnx"))
    }
}

dependencies {
    // CameraX — 영상 촬영 (§4.1) 및 미리보기.
    val cameraxVersion = "1.3.4"
    implementation("androidx.camera:camera-core:$cameraxVersion")
    implementation("androidx.camera:camera-camera2:$cameraxVersion")
    implementation("androidx.camera:camera-lifecycle:$cameraxVersion")
    implementation("androidx.camera:camera-video:$cameraxVersion")
    implementation("androidx.camera:camera-view:$cameraxVersion")

    // MediaPipe Tasks Vision — FaceLandmarker (52 blendshape) (§4.2).
    implementation("com.google.mediapipe:tasks-vision:0.10.14")

    // Filament — 3D 마스크 렌더링 (Spike 1 §2.2 / Build C §6).
    val filamentVersion = "1.51.6"
    implementation("com.google.android.filament:filament-android:$filamentVersion")
    implementation("com.google.android.filament:gltfio-android:$filamentVersion")
    implementation("com.google.android.filament:filament-utils-android:$filamentVersion")

    // ONNX Runtime — WHENet (§4.3) / Robust Video Matting (§6.1).
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.21.1")
}

flutter {
    source = "../.."
}
