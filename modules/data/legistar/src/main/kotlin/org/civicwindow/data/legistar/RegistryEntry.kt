package org.civicwindow.data.legistar

/**
 * The request limits of one registry entry.
 *
 * The defaults are the limits of the validation script of ticket L323.
 */
data class HealthPolicy(
    val pauseSeconds: Double = 1.0,
    val maxRetries: Int = 2,
    val timeoutSeconds: Double = 30.0,
    val maxBodyBytes: Int = 20_000_000,
    val pageSize: Int = 50
) {
    /** True when every limit is inside the bounds of the registry format. */
    val isUsable: Boolean
        get() =
            pauseSeconds.isFinite() &&
                pauseSeconds >= MIN_PAUSE_SECONDS &&
                timeoutSeconds.isFinite() &&
                timeoutSeconds > 0.0 &&
                maxRetries >= 0 &&
                maxRetries <= MAX_RETRIES &&
                // Below Int.MAX_VALUE, so that "one byte more than the cap" can be asked for.
                maxBodyBytes in 1 until Int.MAX_VALUE &&
                pageSize in 1..REPLY_LIMIT

    private companion object {
        const val MIN_PAUSE_SECONDS = 1.0

        /** The most one reply may hold. */
        const val REPLY_LIMIT = 1000

        /** The most retries of one page that the registry format allows. */
        const val MAX_RETRIES = 10
    }
}

/**
 * One source the connector reads. The values come from the registry; the code names no source.
 *
 * An entry has no field for a token, a key or the name of a variable that holds one.
 */
data class RegistryEntry(
    val client: String,
    val apiRoot: String,
    val municipality: String,
    val authority: String,
    val accessMethod: String,
    val version: String,
    val owner: String,
    val healthPolicy: HealthPolicy = HealthPolicy()
) {
    /** Returns [FailureClass.BadEntry] for an entry that is incomplete or unusable, else null. */
    fun check(): FailureClass? {
        val texts = listOf(municipality, authority, accessMethod, version, owner)
        val usable =
            CLIENT_PATTERN.matches(client) &&
                apiRoot.startsWith("https://") &&
                // The connector puts the slash after it.
                !apiRoot.endsWith("/") &&
                texts.all { it.isNotBlank() } &&
                healthPolicy.isUsable
        return if (usable) null else FailureClass.BadEntry
    }

    private companion object {
        val CLIENT_PATTERN = Regex("[a-z0-9]+")
    }
}
