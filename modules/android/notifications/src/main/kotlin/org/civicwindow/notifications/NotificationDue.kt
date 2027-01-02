package org.civicwindow.notifications

/**
 * One record of a finished refresh that was not told yet. Only ids come with it: no text of a
 * record or of an interest.
 *
 * @property recordId the id of the record.
 * @property matchedInterestIds the ids of the interests the record matched, empty for none.
 * @property earlierVersionToldWithMatch true when an earlier version of the record was already
 * told with a match.
 */
data class RefreshedRecord(
    val recordId: String,
    val matchedInterestIds: List<String>,
    val earlierVersionToldWithMatch: Boolean
)

/** The records a notification is due for, or the reason why none is due. */
sealed interface NotificationDue {
    /**
     * A notification is due.
     *
     * @property recordIds the ids of the due records, never empty, each once.
     */
    data class Records(val recordIds: List<String>) : NotificationDue {
        init {
            require(recordIds.isNotEmpty()) { "without a record no notification is due" }
        }
    }

    /** The user has notifications switched off. */
    data object SwitchOff : NotificationDue

    /** The permission to post a notification is not granted. */
    data object PermissionMissing : NotificationDue

    /** No record has a match. */
    data object NoMatch : NotificationDue

    /** Records have a match, but each of them was told before and is not to be told again. */
    data object OnlyToldBefore : NotificationDue
}

/**
 * Says for which records a notification is due after a finished refresh, and if for none, why. The
 * switch is looked at first, so that a user who switched notifications off is not asked for a
 * permission.
 *
 * @param records the records not told yet.
 * @param switchOn whether the user has notifications switched on.
 * @param permissionGranted whether the permission to post a notification is granted.
 * @param tellChangedAgain whether a record is told again when an earlier version of it was told
 * with a match. It has no default: the owner has the last word on its value.
 * @return the due records, each id once at its first due entry, or the first reason that applies.
 */
fun notificationDue(
    records: List<RefreshedRecord>,
    switchOn: Boolean,
    permissionGranted: Boolean,
    tellChangedAgain: Boolean
): NotificationDue {
    if (!switchOn) return NotificationDue.SwitchOff
    if (!permissionGranted) return NotificationDue.PermissionMissing
    val matched = records.filter { it.matchedInterestIds.isNotEmpty() }
    val due = matched
        .filter { tellChangedAgain || !it.earlierVersionToldWithMatch }
        .map { it.recordId }
        .distinct()
    return when {
        due.isNotEmpty() -> NotificationDue.Records(due)
        matched.isNotEmpty() -> NotificationDue.OnlyToldBefore
        else -> NotificationDue.NoMatch
    }
}
