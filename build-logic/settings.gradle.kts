// Enforcement: Gradle fails the build if the catalog file is missing or an alias is unknown;
// review is the check that these repositories equal the root settings file's repositories.
// Documentation: Gradle, "Sharing build logic between subprojects" (convention plugins in an
// included build) and "Version catalogs".

// These are the three repositories of the root settings file's pluginManagement block.

// settings match root as designed
dependencyResolutionManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
    versionCatalogs {
        create("libs") {
            from(files("../gradle/libs.versions.toml"))
        }
    }
}

rootProject.name = "build-logic"
