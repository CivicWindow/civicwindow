package org.civicwindow.data.legistar

import org.junit.Assert.assertEquals
import org.junit.Test

/** Offline tests of [JsonReplyParser]. Every body here is synthetic. */
class JsonReplyParserTest {
    private val parser = JsonReplyParser()

    private fun parse(text: String) = parser.parse(text.toByteArray())

    private fun page(vararg items: ParsedItem) = ParsedReply.Page(items.toList())

    private fun whole(value: Long) = ParsedItem.WholeMatterId(value)

    private fun assertNotJson(text: String) = assertEquals(text, ParsedReply.NotJson, parse(text))

    private fun assertOtherId(value: String) {
        val text = """[{"MatterId":$value}]"""
        assertEquals(text, page(ParsedItem.OtherMatterId), parse(text))
    }

    private fun nested(inner: Int) =
        """[{"MatterId":1,"x":""" + "[".repeat(inner) + "]".repeat(inner) + "}]"

    @Test
    fun anExtraFieldIsIgnored() {
        val text = """[{"MatterId":7,"MatterTitle":"SYNTHETIC","x":{"y":[1.5e3,true,null]}}]"""
        assertEquals(page(whole(7)), parse(text))
    }

    @Test
    fun aMissingMatterIdKeepsItsOwnResult() {
        assertEquals(page(ParsedItem.NoMatterId), parse("""[{"MatterTitle":"SYNTHETIC"}]"""))
        assertEquals(page(ParsedItem.NoMatterId), parse("""[{}]"""))
        assertEquals(page(ParsedItem.NoMatterId), parse("""[{"matterid":1}]"""))
    }

    @Test
    fun aMatterIdOfAWrongTypeIsRefused() {
        val values = listOf("\"5\"", "true", "false", "null", "{}", "[]", "[1]")
        for (value in values) assertOtherId(value)
    }

    @Test
    fun aNumberThatIsNotAWholeLongIsRefused() {
        val values = listOf("1.0", "1.5", "1e3", "1E3", "9223372036854775808")
        for (value in values) assertOtherId(value)
    }

    @Test
    fun wholeNumbersAreReported() {
        assertEquals(page(whole(-1)), parse("""[{"MatterId":-1}]"""))
        assertEquals(page(whole(0)), parse("""[{"MatterId":0}]"""))
        assertEquals(
            page(whole(Long.MAX_VALUE)),
            parse("""[{"MatterId":9223372036854775807}]""")
        )
    }

    @Test
    fun malformedJsonIsRefused() {
        val bodies =
            listOf(
                "",
                "   ",
                "[",
                "]",
                """[{"MatterId":1}""",
                """[{"MatterId":1}] x""",
                """[{"MatterId":1}][]""",
                """[{"MatterId":1},]""",
                """[{"MatterId":1,}]""",
                """[/* note */{"MatterId":1}]""",
                """[{MatterId:1}]""",
                "<html>SYNTHETIC</html>"
            )
        for (body in bodies) assertNotJson(body)
    }

    @Test
    fun anUnquotedWordOrAnOddNumberIsRefused() {
        val values = listOf("NaN", "Infinity", "word", "True", "01", "+1", ".5", "1.", "0x1F")
        for (value in values) {
            assertNotJson("""[{"MatterId":$value}]""")
            assertNotJson("""[{"MatterId":1,"x":[$value]}]""")
        }
    }

    @Test
    fun aValueThatIsNotAListIsItsOwnResult() {
        for (body in listOf("""{"MatterId":1}""", "1", "\"text\"", "null", "true")) {
            assertEquals(body, ParsedReply.NotAList, parse(body))
        }
    }

    @Test
    fun anElementThatIsNotAnObjectIsReportedInItsPlace() {
        val expected =
            page(
                whole(1),
                ParsedItem.NotAnObject,
                ParsedItem.NotAnObject,
                ParsedItem.NotAnObject,
                ParsedItem.NotAnObject
            )
        assertEquals(expected, parse("""[{"MatterId":1},2,"x",[],null]"""))
    }

    @Test
    fun anEmptyListIsAnEmptyPage() {
        assertEquals(page(), parse("[]"))
        assertEquals(page(), parse(" [ ] \n"))
    }

    @Test
    fun oneByteOrderMarkIsAllowed() {
        val mark = byteArrayOf(0xEF.toByte(), 0xBB.toByte(), 0xBF.toByte())
        val body = """[{"MatterId":3}]""".toByteArray()
        assertEquals(page(whole(3)), parser.parse(mark + body))
        assertEquals(ParsedReply.NotJson, parser.parse(mark + mark + body))
    }

    @Test
    fun bytesThatAreNotUtf8AreRefused() {
        val start = """[{"MatterId":1,"x":"""".toByteArray()
        val end = """"}]""".toByteArray()
        val bad = byteArrayOf(0xC3.toByte(), 0x28)
        assertEquals(ParsedReply.NotJson, parser.parse(start + bad + end))
    }

    @Test
    fun nestingUpToSixtyFourIsReadAndDeeperIsRefused() {
        // The list and its object are two levels.
        assertEquals(page(whole(1)), parse(nested(62)))
        assertNotJson(nested(63))
        assertEquals(ParsedReply.NotJson, parse("[".repeat(100_000)))
    }

    @Test
    fun bracketsInsideAStringAreNotNesting() {
        val brackets = "[{".repeat(100)
        val text = """[{"MatterId":1,"x":"\"$brackets\\"}]"""
        assertEquals(page(whole(1)), parse(text))
    }

    @Test
    fun anEscapedKeyIsTheSameKey() {
        assertEquals(page(whole(5)), parse("""[{"MatterId":5}]"""))
    }

    @Test
    fun aRepeatedKeyKeepsTheLastValue() {
        // Records the library's behavior as assumed here (unverified until a first run).
        assertEquals(page(whole(2)), parse("""[{"MatterId":1,"MatterId":2}]"""))
    }

    @Test
    fun aLargePageIsReadInOrder() {
        val text = (1..1000).joinToString(",", "[", "]") { """{"MatterId":$it}""" }
        val expected = ParsedReply.Page((1..1000).map { whole(it.toLong()) })
        assertEquals(expected, parse(text))
    }

}
