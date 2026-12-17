plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// The server the app opens. Change it here (or in the app: long-press the back button) for another restaurant.
val serverUrl = (project.findProperty("xposServer") as String?) ?: "https://pos-141-147-128-93.sslip.io"

android {
    namespace = "com.kak.xpos"
    compileSdk = 35
    defaultConfig {
        applicationId = "com.kak.xpos"
        minSdk = 26
        targetSdk = 35
        versionCode = (System.getenv("GITHUB_RUN_NUMBER") ?: "1").toInt()
        versionName = "1.0.${System.getenv("GITHUB_RUN_NUMBER") ?: "0"}"
        buildConfigField("String", "SERVER_URL", "\"$serverUrl\"")
    }
    // Signing key from the CI environment (a repository secret); never stored in the repo.
    val keystorePath = System.getenv("XPOS_KEYSTORE")
    // Two apps from one code base: the cashier (POS) and the branch attendance phone.
    flavorDimensions += "app"
    productFlavors {
        create("pos") {
            dimension = "app"
            buildConfigField("String", "START_PATH", "\"/xpos\"")
            resValue("string", "app_name", "كاك POS")
        }
        create("attendance") {
            dimension = "app"
            applicationIdSuffix = ".attendance"
            buildConfigField("String", "START_PATH", "\"/xpos_attendance\"")
            resValue("string", "app_name", "كاك حضور")
        }
    }
    signingConfigs {
        create("release") {
            if (keystorePath != null) {
                storeFile = file(keystorePath)
                storePassword = System.getenv("XPOS_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("XPOS_KEY_ALIAS") ?: "xpos"
                keyPassword = System.getenv("XPOS_KEYSTORE_PASSWORD")
            }
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = if (keystorePath != null) signingConfigs.getByName("release")
                else signingConfigs.getByName("debug")
        }
    }
    buildFeatures { buildConfig = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

dependencies {
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.webkit:webkit:1.12.1")
    implementation("androidx.swiperefreshlayout:swiperefreshlayout:1.1.0")
}
