plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

// The game itself is shared with the Windows version: copy it in from the repository.
val repo = rootDir.parentFile
val version = Regex("VERSION = \"([\\d.]+)\"").find(File(repo, "tenthousand/__init__.py").readText())!!.groupValues[1]
sync {
    from(File(repo, "tenthousand")) { include("*.py") }
    into(layout.buildDirectory.dir("game/tenthousand"))
}
sync {
    from(File(repo, "tenthousand/assets")) { include("*.wav", "wood.jpg", "felt.png") }
    into(layout.buildDirectory.dir("art/game"))
}

android {
    namespace = "com.tenthousand.game"
    compileSdk = 35
    defaultConfig {
        applicationId = "com.tenthousand.game"
        minSdk = 29
        targetSdk = 35
        versionName = version
        versionCode = version.split(".").fold(0) { n, part -> n * 100 + part.toInt() }
    }
    buildFeatures { buildConfig = true }
    buildTypes {
        debug { ndk { abiFilters += listOf("arm64-v8a", "x86_64") } }
        release {                               // signed afterwards, with a key that is not in here
            isMinifyEnabled = false
            ndk { abiFilters += listOf("arm64-v8a") }
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    sourceSets.getByName("main").assets.srcDir(layout.buildDirectory.dir("art"))
    androidResources { noCompress += "wav" }
}

chaquopy {
    defaultConfig { version = "3.13" }
    sourceSets.getByName("main") { srcDir(layout.buildDirectory.dir("game")) }
}
