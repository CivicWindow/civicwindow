package org.civicwindow.notifications

import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import org.junit.Test

// The rule that says when a notification is due. Every id is made up.

class NotificationDueTest {
    private fun match(id: String, toldBefore: Boolean = false) =
        RefreshedRecord(id, listOf("interest-1"), toldBefore)

    private fun noMatch(id: String, toldBefore: Boolean = false) =
        RefreshedRecord(id, emptyList(), toldBefore)

    private fun due(
        records: List<RefreshedRecord>,
        tellChangedAgain: Boolean = false,
        switchOn: Boolean = true,
        permissionGranted: Boolean = true
    ): NotificationDue = notificationDue(records, switchOn, permissionGranted, tellChangedAgain)

    private fun records(vararg ids: String) = NotificationDue.Records(ids.toList())

    @Test
    fun `gives the ids of the records with a match, in the order given`() {
        val twoInterests = RefreshedRecord("record-2", listOf("interest-1", "interest-2"), false)

        val result = due(listOf(match("record-3"), noMatch("record-1"), twoInterests))

        assertEquals(records("record-3", "record-2"), result)
    }

    @Test
    fun `gives each id once`() {
        val again = RefreshedRecord("record-1", listOf("interest-2"), false)

        val result = due(listOf(match("record-1"), match("record-2"), again))

        assertEquals(records("record-1", "record-2"), result)
    }

    @Test
    fun `places an id at its first due entry`() {
        val toldBefore = match("record-1", toldBefore = true)
        val unmatched = noMatch("record-1")

        for (first in listOf(toldBefore, unmatched)) {
            val result = due(listOf(first, match("record-2"), match("record-1")))

            assertEquals(records("record-2", "record-1"), result)
        }
    }

    @Test
    fun `gives no id with the switch off or the permission missing, the switch first`() {
        for (given in listOf(listOf(match("record-1")), emptyList())) {
            val off = due(given, switchOn = false)
            val missing = due(given, permissionGranted = false)
            val both = due(given, switchOn = false, permissionGranted = false)

            assertEquals(NotificationDue.SwitchOff, off)
            assertEquals(NotificationDue.PermissionMissing, missing)
            assertEquals(NotificationDue.SwitchOff, both)
        }
    }

    @Test
    fun `gives NoMatch for the empty list and for records without a match`() {
        assertEquals(NotificationDue.NoMatch, due(emptyList()))
        assertEquals(NotificationDue.NoMatch, due(listOf(noMatch("record-1"))))
    }

    @Test
    fun `tells a changed record again only when asked to`() {
        val changed = match("record-1", toldBefore = true)
        val first = match("record-2")

        assertEquals(records("record-1"), due(listOf(changed), tellChangedAgain = true))
        assertEquals(NotificationDue.OnlyToldBefore, due(listOf(changed)))
        assertEquals(records("record-2"), due(listOf(changed, first)))
        assertEquals(
            records("record-1", "record-2"),
            due(listOf(changed, first), tellChangedAgain = true)
        )
    }

    @Test
    fun `gives OnlyToldBefore when the only matches were told before`() {
        val given = listOf(noMatch("record-1"), match("record-2", toldBefore = true))

        assertEquals(NotificationDue.OnlyToldBefore, due(given))
    }

    @Test
    fun `tells a first match with either value`() {
        for (again in listOf(true, false)) {
            val result = due(listOf(match("record-1")), tellChangedAgain = again)

            assertEquals(records("record-1"), result)
        }
    }

    @Test
    fun `gives NoMatch for a record told before that has no match now, with either value`() {
        for (again in listOf(true, false)) {
            val given = listOf(noMatch("record-1", toldBefore = true))

            assertEquals(NotificationDue.NoMatch, due(given, tellChangedAgain = again))
        }
    }

    @Test
    fun `refuses a result of records without a record`() {
        assertFailsWith<IllegalArgumentException> {
            NotificationDue.Records(emptyList())
        }
    }
}
