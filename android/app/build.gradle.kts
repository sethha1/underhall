plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// Versionsnummer: byggnumret från GitHub Actions (eller 1 lokalt)
val buildNumber = (System.getenv("GITHUB_RUN_NUMBER") ?: "1").toInt()

android {
    namespace = "se.underhall.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "se.underhall.app"
        minSdk = 26
        targetSdk = 35
        versionCode = buildNumber
        versionName = "1.0.$buildNumber"
    }

    signingConfigs {
        create("release") {
            // Fast nyckel så att uppdateringar kan installeras ovanpå tidigare version.
            // Lösenorden kan sättas som hemligheter i GitHub (ANDROID_KEYSTORE_PASSWORD m.fl.).
            storeFile = file(System.getenv("ANDROID_KEYSTORE_FILE") ?: "../keystore/underhall.jks")
            storePassword = System.getenv("ANDROID_KEYSTORE_PASSWORD") ?: "underhall-app"
            keyAlias = System.getenv("ANDROID_KEY_ALIAS") ?: "underhall"
            keyPassword = System.getenv("ANDROID_KEY_PASSWORD") ?: "underhall-app"
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("release")
        }
        debug {
            signingConfig = signingConfigs.getByName("release")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        buildConfig = true
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.activity:activity-ktx:1.9.3")
    implementation("androidx.swiperefreshlayout:swiperefreshlayout:1.1.0")
    implementation("androidx.webkit:webkit:1.12.1")
    implementation("com.journeyapps:zxing-android-embedded:4.3.0")
}
