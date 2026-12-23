import java.io.ByteArrayOutputStream
import java.io.File
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

// The Open States connector. An Android library, not a Kotlin JVM one: it depends on
// :modules:data:normalization, which is an Android library, and a Kotlin JVM project cannot
// consume one. The connector's code names no Android API.

plugins {
    id("civicwindow.android-library")
}

group = "org.civicwindow"

android {
    namespace = "org.civicwindow.data.statelegislative"
}

// No device tests: the module has no src/androidTest, and its tests run on the JVM. Without this
// block, assembleDebugAndroidTest packages a test app with no tests in it. Remove the block when a
// device test is added.
androidComponents {
    beforeVariants { variant ->
        variant.androidTest.enable = false
    }
}

dependencies {
    // ConnectorRecord is in this module's public types (OpenStatesResult, OpenStatesMapper.map,
    // BulkReader.read), so whoever uses this module needs it too: `api`.
    api(project(":modules:data:normalization"))

    // Reads the API's JSON with the JSON element reader only. Nothing here is annotated
    // @Serializable, so no serialization plugin.
    implementation(libs.kotlinx.serialization.json)

    // The refresh adapter (OpenStatesSourceConnector) is not written. It will need
    // implementation(project(":modules:data:refresh")) once that module is a project.

    // No test lines: civicwindow.base applies civicwindow.testing, which adds the unit test
    // libraries, kotlinx-coroutines-test among them, to an Android library.
}

// The real-data check (src/test/kotlin/.../livecheck) is started as plain Java, not by the test
// runner, so its class path is first copied as jars into build/liveCheck/lib. Neither task sends
// anything over the network: the second one starts the program with no options and no key and
// expects it to stop at once (exit code 2).

abstract class LiveCheckClasspath : DefaultTask() {
    @get:Classpath
    abstract val entries: ConfigurableFileCollection

    @get:OutputDirectory
    abstract val libFolder: DirectoryProperty

    @TaskAction
    fun copyEntries() {
        val folder = libFolder.get().asFile
        folder.deleteRecursively()
        folder.mkdirs()
        val present = entries.files.withIndex().filter { (_, entry) -> entry.exists() }
        for ((index, entry) in present) {
            val place = (index + 1).toString().padStart(3, '0')
            if (entry.isDirectory) {
                writeJar(entry, File(folder, "$place-classes.jar"))
            } else {
                entry.copyTo(File(folder, "$place-${entry.name}"))
            }
        }
        val jars = folder.listFiles().orEmpty().count { it.name.endsWith(".jar") }
        check(jars == present.size) { "$jars jars for ${present.size} class path entries" }
    }

    private fun writeJar(classes: File, target: File) {
        ZipOutputStream(target.outputStream().buffered()).use { out ->
            for (file in classes.walkTopDown().filter { it.isFile }) {
                val name = file.relativeTo(classes).invariantSeparatorsPath
                out.putNextEntry(ZipEntry(name))
                file.inputStream().use { it.copyTo(out) }
                out.closeEntry()
            }
        }
    }
}

abstract class LiveCheckStart : DefaultTask() {
    @get:InputDirectory
    @get:PathSensitive(PathSensitivity.RELATIVE)
    abstract val libFolder: DirectoryProperty

    @get:Input
    abstract val mainClass: Property<String>

    @get:javax.inject.Inject
    abstract val execOperations: ExecOperations

    @TaskAction
    fun start() {
        val windows = System.getProperty("os.name").startsWith("Windows")
        val launcher = File(
            System.getProperty("java.home"),
            if (windows) "bin/java.exe" else "bin/java"
        )
        val classPath = libFolder.get().asFile.path + "/*"
        val shown = ByteArrayOutputStream()
        val result = execOperations.exec {
            executable = launcher.path
            args("-cp", classPath, mainClass.get())
            environment.remove("OPENSTATES_API_KEY")
            isIgnoreExitValue = true
            standardOutput = shown
            errorOutput = shown
        }
        check(result.exitValue == 2) { "exit code ${result.exitValue}: $shown" }
    }
}

val liveCheckClasspath = tasks.register<LiveCheckClasspath>("liveCheckClasspath") {
    entries.from({ tasks.named<Test>("testDebugUnitTest").get().classpath })
    libFolder.set(layout.buildDirectory.dir("liveCheck/lib"))
}

val liveCheckStart = tasks.register<LiveCheckStart>("liveCheckStart") {
    libFolder.set(liveCheckClasspath.flatMap { it.libFolder })
    mainClass.set("org.civicwindow.data.statelegislative.livecheck.LiveCheckKt")
    dependsOn(liveCheckClasspath)
}

tasks.withType<Test>().configureEach {
    if (name == "testDebugUnitTest") {
        finalizedBy(liveCheckStart)
    }
}
