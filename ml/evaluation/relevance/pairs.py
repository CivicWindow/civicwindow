"""Build one relevance pair row's interest and record fields.

For the record side, municipality is the corpus
client, source_id the corpus id (<client>-<MatterId>), source_link is derived by
ml.corpus.source_link, and record_text is the corpus title, verbatim. Each must
be a non-empty string, as judgments.py checks. interest_id and interest_text
come from the caller. interest_id is taken as given; interest_text is cleaned with
the corpus title rule (build_corpus.clean_title) before it is checked, so judges
read the text that is embedded. pair_id (set by the pair loop),
label, judge_id, prompt_sha256 and near_match_reason are not built here.

source_link() is called for every row whose fields pass, and its errors pass through
unchanged. While the URL pattern is pending, PatternPendingError stops the build, so
no row ever holds a made-up link. Any other SourceLinkError also stops the build.
A refused title is a PairRowError; the pair loop counts those as excluded.
A message names a field, never a value.
"""

from __future__ import annotations

from ml.corpus import source_link as links
from ml.corpus.build_corpus import clean_title
from ml.corpus.source_link import PatternPendingError, SourceLinkError

__all__ = [
    "DuplicatePairError",
    "PairRowError",
    "PatternPendingError",
    "SourceLinkError",
    "pair_row",
]

# The corpus fields one row reads (build_corpus keeps all five).
RECORD_FIELDS = ("client", "id", "title", "MatterId", "MatterGuid")
TEXT_FIELDS = ("client", "id", "title")
ROW_FIELDS = (
    "interest_id",
    "interest_text",
    "municipality",
    "source_id",
    "source_link",
    "record_text",
)


class PairRowError(ValueError):
    """A pair row is refused. The message names the field only."""


class DuplicatePairError(PairRowError):
    """This interest and this record are already paired."""


def _is_text(value):
    return isinstance(value, str) and value.strip() != ""


def pair_row(interest_id, interest_text, record, seen, pattern=None):
    """Return one row's interest and record fields, and add its key to ``seen``.

    ``interest_text`` is cleaned first, and the row holds the cleaned text.
    ``record`` is one corpus.jsonl row. ``seen`` is a set of the
    (interest_id, municipality, source_id) keys already built: judgments.py
    refuses a second pair of one interest and one record. ``pattern`` goes to
    source_link() unchanged; None means its SOURCE_LINK_PATTERN. A refused row
    leaves ``seen`` as it was.
    """
    if isinstance(interest_text, str):
        interest_text = clean_title(interest_text)
    for name, value in (("interest_id", interest_id), ("interest_text", interest_text)):
        if not _is_text(value):
            raise PairRowError(f"{name} is missing")
    if not isinstance(record, dict):
        raise PairRowError("the record is not an object")
    for name in RECORD_FIELDS:
        value = record.get(name)
        if value is None or value == "":
            raise PairRowError(f"{name} is missing")
        if name in TEXT_FIELDS and not _is_text(value):
            raise PairRowError(f"{name} is missing")
    client, source_id = record["client"], record["id"]
    link = links.source_link(
        client, record["MatterId"], record["MatterGuid"], pattern=pattern
    )
    if source_id != f"{client}-{record['MatterId']}":
        raise PairRowError("id does not match client and MatterId")
    key = (interest_id, client, source_id)
    if key in seen:
        raise DuplicatePairError("this interest and record are already paired")
    seen.add(key)
    return {
        "interest_id": interest_id,
        "interest_text": interest_text,
        "municipality": client,
        "source_id": source_id,
        "source_link": link,
        "record_text": record["title"],
    }
