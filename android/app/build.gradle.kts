plugins {
    id("com.android.application")
}

android {
    namespace = "it.aitiktok.studio"
    compileSdk = 35
    defaultConfig {
        applicationId = "it.aitiktok.studio"
        minSdk = 30
        targetSdk = 35
        versionCode = 22
        versionName = "1.21"
    }
    buildTypes {
        release { isMinifyEnabled = false }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

dependencies {
    implementation("androidx.core:core:1.13.1")
}
