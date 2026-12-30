package org.civicwindow.ai.runtime

/**
 * The part of a manifest entry this module reads. The module has no reader for the manifest
 * file yet; format v0.1 and its checker are in `ml/manifests`.
 *
 * Two entries are the same model only when every field is equal. Within one entry, companion
 * names are distinct, and no two files have one name.
 *
 * @property fileName the model file: a plain name in the model folder.
 * @property sizeBytes the size of that file.
 * @property sha256 the SHA-256 of the whole file as delivered.
 * @property runtime the runtime the file was converted for.
 * @property companions the files that belong with the model, such as tokenizer files and the
 *   parameters file. Their formats are not this module's.
 */
data class ModelEntry(
    val id: ModelId,
    val fileName: String,
    val sizeBytes: Long,
    val sha256: Sha256,
    val runtime: String,
    val version: String,
    val companions: List<CompanionFile> = emptyList()
) {
    init {
        require(companions.map { it.name }.toSet().size == companions.size) {
            "Two companion files have one name."
        }
        val files = companions.map { it.fileName } + fileName
        require(files.toSet().size == files.size) { "Two files of one entry have one name." }
    }
}

/**
 * One companion file of a model.
 *
 * @property name what callers ask for it by: a lower-case letter or digit, then up to 63 of
 *   `a-z`, `0-9`, `_` and `-`. The name `parameters` is reserved for the parameters file. The
 *   rule keeps the digest's text unambiguous, and lets an error name the companion.
 * @property fileName a plain name in the model folder.
 */
data class CompanionFile(
    val name: String,
    val fileName: String,
    val sizeBytes: Long,
    val sha256: Sha256
) {
    init {
        require(NAME.matches(name)) { "A companion name has a character that is not allowed." }
    }

    private companion object {
        val NAME = Regex("[a-z0-9][a-z0-9_-]{0,63}")
    }
}

/**
 * Where the expected values come from. The source must be trusted metadata from inside the app
 * package, never a file delivered beside the model. This module has no reader for the manifest
 * file yet.
 */
fun interface ManifestSource {
    fun entry(id: ModelId): ModelEntry?
}
