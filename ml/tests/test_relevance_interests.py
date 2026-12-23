"""The 15 provisional interests: their number, form, topics and named parts."""

from pathlib import Path

from ml.corpus.build_corpus import clean_title
from ml.evaluation.relevance import interests, judgments, rank
from ml.labelling import check_labels

TAXONOMY = Path(__file__).resolve().parents[1] / "taxonomy" / "civic-topics-v0.md"
ROWS = interests.INTERESTS


# Fails on: an interest left out, repeated or written with other fields.
def test_the_module_holds_the_planned_number():
    """Check the count against the run's plan, the ids and the fields."""
    planned = {name: default for name, _, default in rank.PROPOSED}["interests"]
    assert [row["interest_id"] for row in ROWS] == [
        f"i{number:02}" for number in range(1, planned + 1)
    ]
    assert all(tuple(row) == interests.FIELDS for row in ROWS)


# Fails on: a text that the checker refuses, one left empty, or one used twice.
def test_each_text_is_short_whole_and_its_own():
    """Check the texts stand as they are embedded, with 4 to 14 words each."""
    texts = [text for _, text in interests.as_pairs()]
    assert [clean_title(text) for text in texts] == texts
    assert all(4 <= len(text.split()) <= 14 for text in texts)
    assert len(set(texts)) == len(ROWS)


# Fails on: a topic without an interest, or an id that the topic list lacks.
def test_every_topic_has_an_interest():
    """Check the topics used are exactly those of the topic list."""
    lines = TAXONOMY.read_text(encoding="utf-8").splitlines()
    topics = [m.group(1) for m in map(check_labels.TAXONOMY_ROW.match, lines) if m]
    assert {row["topic"] for row in ROWS} == set(topics)


# Fails on: an interest that can have no near-match, or a reason never possible.
def test_every_interest_can_have_a_near_match():
    """Check each interest names a part, and the parts are the near-match reasons."""
    assert all(row["names"] for row in ROWS)
    assert {part for row in ROWS for part in row["names"]} == set(interests.PARTS)
    reasons = {f"wrong_{part}" for part in interests.PARTS}
    assert reasons == set(judgments.NEAR_MATCH_REASONS)
