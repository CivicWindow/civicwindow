package org.civicwindow.data.statelegislative.livecheck

import org.civicwindow.data.statelegislative.KeyProvider

/**
 * Reads the key from one environment variable and from nowhere else. A missing or empty value is
 * no key at all.
 */
class EnvKeyProvider(
    private val readVariable: (String) -> String? = { name -> System.getenv(name) }
) : KeyProvider {
    override suspend fun key(): String? = readVariable(KEY_VARIABLE)?.takeIf { it.isNotBlank() }

    companion object {
        const val KEY_VARIABLE = "OPENSTATES_API_KEY"
    }
}
