group = "com.maskon.maskon_core"
version = "1.0-SNAPSHOT"

buildscript {
    repositories {
        google()
        mavenCentral()
    }

    dependencies {
        classpath("com.android.tools.build:gradle:8.11.1")
        classpath("org.jetbrains.kotlin:kotlin-gradle-plugin:2.2.20")
    }
}

allprojects {
    repositories {
        google()
        mavenCentral()
    }
}

plugins {
    id("com.android.library")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.maskon.maskon_core"
    compileSdk = flutter.compileSdkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = JavaVersion.VERSION_17.toString()
    }

    defaultConfig {
        minSdk = maxOf(flutter.minSdkVersion, 24)
    }

    androidResources {
        noCompress.addAll(listOf("task", "tflite", "onnx"))
    }
}

dependencies {
    val cameraxVersion = "1.3.4"
    implementation("androidx.camera:camera-core:$cameraxVersion")
    implementation("androidx.camera:camera-camera2:$cameraxVersion")
    implementation("androidx.camera:camera-lifecycle:$cameraxVersion")
    implementation("androidx.camera:camera-view:$cameraxVersion")

    implementation("com.google.mediapipe:tasks-vision:0.10.14")

    // Raw TFLite Interpreter — Selfie Multiclass batch resize 우회 (B spike).
    // MediaPipe ImageSegmenter API 가 batch=8 모델을 거부하므로 직접 Interpreter 로 로드 후
    // resizeInput([1,256,256,3]) 로 batch dim override.
    //
    // tensorflow-lite-gpu-api 명시 필수: tflite-gpu 2.16 의 GpuDelegate 가
    // GpuDelegateFactory.Options 를 참조하는데, 이 클래스는 tensorflow-lite-gpu-api 에만
    // 들어있고 tensorflow-lite-gpu 의 transitive 에는 없어서 NoClassDefFoundError 발생.
    implementation("org.tensorflow:tensorflow-lite:2.16.1")
    implementation("org.tensorflow:tensorflow-lite-gpu:2.16.1")
    implementation("org.tensorflow:tensorflow-lite-gpu-api:2.16.1")
    implementation("org.tensorflow:tensorflow-lite-gpu-delegate-plugin:0.4.4")

    testImplementation("junit:junit:4.13.2")

    val filamentVersion = "1.51.6"
    implementation("com.google.android.filament:filament-android:$filamentVersion")
    implementation("com.google.android.filament:gltfio-android:$filamentVersion")
    implementation("com.google.android.filament:filament-utils-android:$filamentVersion")
}
