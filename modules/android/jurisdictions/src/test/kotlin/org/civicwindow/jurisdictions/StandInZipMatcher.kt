package org.civicwindow.jurisdictions

/**
 * A stand-in for Data's ZIP lookup, used in its place by the unit tests: it gives fixed answers for
 * made-up codes and reads no file. A pass with it shows nothing about the lookup itself.
 */
class StandInZipMatcher : ZipMatcher {
    /** Returns the fixed answer for [typed]; a text without one is a mistake in a test. */
    override fun match(typed: String): ZipAnswer = requireNotNull(ANSWERS[typed]) {
        "The stand-in has no answer for this text."
    }

    /** The texts that this stand-in answers. */
    companion object {
        /** A made-up code with two places, the second of them partial. */
        const val TWO_PLACES = "00001"

        /** A made-up code with two places, a partial state before a full city. */
        const val PARTIAL_STATE_FIRST = "00005"

        /** A made-up code with no supported place. */
        const val NO_PLACE = "00002"

        /** A made-up code for which the lookup cannot be used. */
        const val UNUSABLE = "00003"

        /** A made-up code with a candidate that is not on the list. */
        const val UNKNOWN_PLACE = "00004"

        /** A text that is not a ZIP code. */
        const val NOT_A_CODE = "made-up words"

        private val ANSWERS: Map<String, ZipAnswer> = mapOf(
            TWO_PLACES to ZipAnswer.Matches(
                listOf(
                    ZipCandidate("texas", partial = false),
                    ZipCandidate("austin-tx", partial = true)
                )
            ),
            PARTIAL_STATE_FIRST to ZipAnswer.Matches(
                listOf(
                    ZipCandidate("texas", partial = true),
                    ZipCandidate("austin-tx", partial = false)
                )
            ),
            NO_PLACE to ZipAnswer.Matches(emptyList()),
            UNUSABLE to ZipAnswer.Unusable,
            UNKNOWN_PLACE to ZipAnswer.Matches(
                listOf(
                    ZipCandidate("houston-tx", partial = false),
                    ZipCandidate("made-up-place", partial = true)
                )
            ),
            NOT_A_CODE to ZipAnswer.NotAZipCode
        )
    }
}
