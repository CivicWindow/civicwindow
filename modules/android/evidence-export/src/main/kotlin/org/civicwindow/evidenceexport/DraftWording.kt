// Enforcement: ktlint and Android Lint check this file in `check` and in the
// `android-static-analysis` job of CI (ADR-0006), which runs for `dev` and `main`; detekt is
// added later.
package org.civicwindow.evidenceexport

/** Every word a user reads in the Markdown pack. It is draft wording for the owner. */
internal object DraftWording {
    const val PAGE_HEADING = "Evidence Pack"
    const val RECORD_HEADING = "Record"

    const val TITLE = "Title"
    const val JURISDICTION = "Jurisdiction"
    const val JURISDICTION_KIND = "Kind of jurisdiction"
    const val BODY = "Body"
    const val MEETING_DATE = "Meeting date"
    const val ITEM_IDENTIFIER = "Item identifier"
    const val SOURCE_IDENTIFIER = "Source identifier"
    const val SOURCE_LINK = "Source API address"
    const val OFFICIAL_PAGE = "Official page"
    const val RETRIEVED_AT = "Retrieved at"
    const val CONTENT_HASH = "Content hash"

    const val EXCERPT_HEADING = "Excerpt from the source"
    const val MODEL_OUTPUT_HEADING = "Model output (not source text)"

    const val TOPIC_LABELS = "Topic labels"
    const val MATCH = "Match"
    const val SCORE = "score"
    const val THRESHOLD = "threshold"
    const val RANK = "rank"
    const val MODEL = "Model"
    const val TAXONOMY_VERSION = "Taxonomy version"

    const val UNCERTAIN = "uncertain"
    const val NOT_ASSESSED = "uncertainty not assessed"

    const val NO_MODEL_RESULT = "No model result"
    const val NO_TOPIC = "No topic reported"
    const val NO_RESULT_STATUS = "no result, status"
}
