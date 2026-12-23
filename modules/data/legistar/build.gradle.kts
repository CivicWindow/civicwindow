// Build file of the Legistar connector module, a Kotlin JVM library.
// CI builds the module and runs its tests through the testDebugUnitTest task below.
//
// The base rules (warnings as errors, dependency locking, toolchain) apply through
// civicwindow.kotlin-library.
//
// Test libraries: none are named here. civicwindow.base applies civicwindow.testing, which adds
// junit, kotlin-test, mockk, turbine and kotlinx-coroutines-test as testImplementation to every
// project with the Kotlin JVM plugin.

import java.io.ByteArrayOutputStream
import java.io.File
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

plugins {
    // The convention plugin: Kotlin JVM plus the base rules.
    id("civicwindow.kotlin-library")
    alias(libs.plugins.kotlin.serialization)
}

group = "org.civicwindow"

dependencies {
    implementation(libs.kotlinx.serialization.json)
}

// CI runs the Android task name testDebugUnitTest unqualified (android.yml). A Kotlin JVM
// project has no such task, so this alias makes the android-unit-tests job compile and run
// legistar's tests. Android's workflow is not edited.
tasks.register("testDebugUnitTest") {
    dependsOn(tasks.named("test"))
}

// Prints one line per test with its result, so the CI log shows how many tests passed.
// Gradle prints only failed tests by default.
tasks.named<Test>("test") {
    testLogging {
        events("passed", "skipped", "failed")
    }
}

// The count check (src/test/kotlin/.../countcheck) is started as plain Java, not by the test
// runner, so its class path is first copied as jars into build/countCheck/lib. Neither task sends
// anything over the network: the second one starts the program with no options and expects it to
// stop at once (exit code 2).
abstract class CountCheckClasspath : DefaultTask() {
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

abstract class CountCheckStart : DefaultTask() {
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
            isIgnoreExitValue = true
            standardOutput = shown
            errorOutput = shown
        }
        check(result.exitValue == 2) { "exit code ${result.exitValue}: $shown" }
    }
}

val countCheckClasspath = tasks.register<CountCheckClasspath>("countCheckClasspath") {
    entries.from({ tasks.named<Test>("test").get().classpath })
    libFolder.set(layout.buildDirectory.dir("countCheck/lib"))
}

val countCheckStart = tasks.register<CountCheckStart>("countCheckStart") {
    libFolder.set(countCheckClasspath.flatMap { it.libFolder })
    mainClass.set("org.civicwindow.data.legistar.countcheck.CountCheckKt")
    dependsOn(countCheckClasspath)
}

tasks.named<Test>("test") {
    finalizedBy(countCheckStart)
}
