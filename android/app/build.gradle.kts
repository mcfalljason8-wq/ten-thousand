plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

// The game itself is shared with the Windows version: copy it in from the repository.
val repo = rootDir.parentFile
val version = Regex("VERSION = \"([\\d.]+[a-z]?)\"").find(File(repo, "tenthousand/__init__.py").readText())!!.groupValues[1]
    .let { findProperty("pretend") as String? ?: it }      // another version number, to test updating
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
        versionCode = version.trimEnd { it.isLetter() }.split(".").fold(0) { n, part -> n * 100 + part.toInt() }
        // Phones need arm64-v8a, emulators on a PC x86_64.   gradle -Pabis=arm64-v8a,x86_64 ...
        ndk { abiFilters += (findProperty("abis") as String? ?: "arm64-v8a").split(",") }
    }
    buildFeatures { buildConfig = true }
    buildTypes {
        release { isMinifyEnabled = false }     // signed afterwards, with a key that is not in here
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    sourceSets.getByName("main").assets.srcDir(layout.buildDirectory.dir("art"))
    androidResources { noCompress += "wav" }
}

chaquopy {
    defaultConfig {
        version = "3.13"
        pip { install("websockets==17.4") }     // for playing online
    }
    sourceSets.getByName("main") { srcDir(layout.buildDirectory.dir("game")) }
}
