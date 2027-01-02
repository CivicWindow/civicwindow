// The local-storage module: the Room database of stored records, fetch events and filters. An
// Android library, because Room's runtime is one. Every version comes from the version catalog
// (ADR-0007, rule 1), so none is written here. The test libraries come from the testing
// convention plugin, which the base plugin applies.
//
// Enforcement: the build fails if this project is missing from a role build that selects it
// (settings.gradle.kts), or if the Room processor finds an entity, DAO or query it cannot
// compile. The Room processor writes the schema JSON to schemas/ in this folder.
//
// KSP and Room, at the catalog's versions, build with the Android Gradle Plugin's built-in
// Kotlin: the debug build runs the Room processor on this module. The coroutines library is
// named as api, because RetrievalLog gives a Flow: a module that depends on this one needs that
// type.

plugins {
    id("civicwindow.android-library")
    alias(libs.plugins.ksp)
}

group = "org.civicwindow"

android {
    namespace = "org.civicwindow.data.localstorage"
}

ksp {
    arg("room.schemaLocation", "$projectDir/schemas")
}

dependencies {
    api(libs.kotlinx.coroutines.core)
    implementation(libs.androidx.room.runtime)
    implementation(libs.kotlinx.serialization.json)
    ksp(libs.androidx.room.compiler)
    androidTestImplementation(libs.androidx.room.testing)
}

// Packs the ZIP lookup file as a Java resource. The repository holds it once, in
// connectors/registry. The task writes the line ends that git stores, so a build on Windows
// packs the same bytes as CI. Without the file the build fails, and the message names it.
abstract class PackZipLookup : DefaultTask() {
    @get:InputFile
    @get:PathSensitive(PathSensitivity.NONE)
    abstract val lookup: RegularFileProperty

    @get:OutputDirectory
    abstract val folder: DirectoryProperty

    @TaskAction
    fun pack() {
        val packed = folder.file("civicwindow/zip_lookup.json").get().asFile
        packed.parentFile.mkdirs()
        packed.writeText(lookup.get().asFile.readText().replace("\r\n", "\n"))
    }
}

androidComponents {
    onVariants { variant ->
        val taskName = "pack${variant.name.replaceFirstChar { it.uppercase() }}ZipLookup"
        val pack = tasks.register<PackZipLookup>(taskName) {
            lookup.set(rootProject.file("connectors/registry/zip_lookup.json"))
        }
        variant.sources.resources?.addGeneratedSourceDirectory(pack, PackZipLookup::folder)
    }
}

// Prints one line per unit test with its result, so the CI log shows which tests ran.
// Gradle prints only failed tests by default.
tasks.withType<Test>().configureEach {
    testLogging {
        events("passed", "skipped", "failed")
    }
}

// ZipLookupTest reads the shared case file in contracts. As a declared input, a change of the
// cases alone runs the tests again.
tasks.withType<Test>().configureEach {
    inputs
        .file(rootProject.file("contracts/src/test/resources/zip_lookup_cases.tsv"))
        .withPropertyName("zipLookupCases")
        .withPathSensitivity(PathSensitivity.RELATIVE)
}

// InterestStorageTest reads the interest contract's examples, for the same reason.
tasks.withType<Test>().configureEach {
    inputs
        .file(rootProject.file("contracts/src/test/resources/interest_profile_examples.tsv"))
        .withPropertyName("interestExamples")
        .withPathSensitivity(PathSensitivity.RELATIVE)
}

// ZipLookupFileTest compares the packed file with the committed one, and a sentence with the note.
tasks.withType<Test>().configureEach {
    inputs
        .files(
            rootProject.file("connectors/registry/zip_lookup.json"),
            rootProject.file("connectors/registry/zip_lookup_format.md")
        )
        .withPropertyName("zipLookupFile")
        .withPathSensitivity(PathSensitivity.RELATIVE)
}
