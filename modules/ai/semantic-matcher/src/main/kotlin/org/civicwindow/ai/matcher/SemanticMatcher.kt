package org.civicwindow.ai.matcher

import java.nio.ByteBuffer
import org.civicwindow.ai.runtime.Tensor
import org.civicwindow.contracts.ml.MatcherResult
import org.civicwindow.contracts.ml.RecordRef
import org.civicwindow.contracts.ml.ResultStatus
import org.civicwindow.contracts.ml.isValidInterestId

/**
 * An interest to rank for. The interest-profile contract v0.1 says what an interest is.
 *
 * @property interestId the interest's id, which the result carries.
 * @property text the interest's words. The property holds them, so it goes into no log line or
 *   error message.
 */
data class InterestInput(val interestId: String, val text: String) {
    /** Returns the interest's id, and leaves its text out. */
    override fun toString(): String = "InterestInput(interestId=$interestId)"
}

/**
 * The words to embed for one record: its title and nothing else. The record's own text is not
 * used. A record whose [text] is blank is skipped.
 */
data class RecordText(val record: RecordRef, val text: String)

/** The only way the app ranks records for an interest. Calls block. */
interface SemanticMatcher {
    /** The most records one [index] call takes. The model is held for the whole call. */
    val batchSize: Int

    /**
     * Ranks those of [records] that have a vector made by the loaded model, and counts the
     * others in `unrankedCount`. The interest's vector is never stored.
     *
     * A result lists at most the 1000 closest records. Those beyond are in neither the list nor
     * `unrankedCount`, so a caller with more records makes further calls.
     *
     * @throws IllegalArgumentException when the interest's id is not one the result contract
     *   allows ([isValidInterestId]). No result can carry such an id, so there is none. It is
     *   checked before anything else. A bad record id or a blank interest text gives
     *   `input_invalid`, and so does an interest text that the tokenizer refuses as too long.
     */
    fun rank(interest: InterestInput, records: List<RecordRef>): MatcherResult

    /**
     * Embeds records and stores their vectors with the loaded model's pair. A record that
     * cannot be embedded is left out and the others are stored; the status then says why.
     * More than [batchSize] records is a programming error and throws.
     *
     * The call gives one status. A failed load or a failed store gives its own. Else it is the
     * first failure of a record, in the order of [records], that is not `input_invalid`. If
     * there is none, it is `input_invalid` when a record was refused or left out, else `ok`.
     *
     * Callers leave out records whose title is missing or blank, and do not send other words in
     * their place. The index refuses a vector for a record that has neither a title nor text,
     * and it stores all of a batch or none, so one such vector fails its whole batch.
     */
    fun index(records: List<RecordText>): ResultStatus
}

/** Turns text into the model's input tensors. The real tokenizer is not chosen yet. */
fun interface TextTokenizer {
    /**
     * The model's input tensors for [text].
     *
     * @throws TextTooLong when the tokenizer refuses the text because it is longer than the
     *   model takes. The matcher then gives `input_invalid` for that text; any other exception
     *   gives `inference_failed`.
     */
    fun encode(text: String): List<Tensor>
}

/**
 * Thrown by a [TextTokenizer] that refuses a text because it is longer than the model takes. Its
 * message is fixed, so it holds no part of the text.
 */
class TextTooLong : Exception("The text is longer than the model takes.")

/**
 * The tokenizer of one model, and its uncertain threshold if one has been measured. None
 * has been measured yet, so it is normally null, and a match then carries no uncertain mark.
 */
class MatcherAssets(val tokenizer: TextTokenizer, val threshold: Double? = null) {
    init {
        require(threshold == null || threshold in -1.0..1.0) { "A threshold is from -1 to 1." }
    }
}

/** For a [MatcherAssetsReader]'s companion files it cannot read. Any exception counts. */
class UnreadableAssets(reason: String) : Exception(reason)

/** Reads the companion files the runtime has verified. The real format is not fixed yet. */
fun interface MatcherAssetsReader {
    fun read(companions: Map<String, ByteBuffer>): MatcherAssets
}
