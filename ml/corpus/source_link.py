"""Build a record's source_link from its client, MatterId and MatterGuid (L118 I-6).

No field in the held matters records holds a link (spec 1e280c8b, section 1a),
so the link is derived (E-0318). The URL pattern is one constant,
SOURCE_LINK_PATTERN. It is pending PM confirmation: until it is set,
source_link() raises PatternPendingError and no link is written. judgments.py
refuses a source_link that is not an http(s) link (:81-82), so there is no
non-link placeholder.

Each input is checked against a strict form before it goes into the pattern:
the client must be one of KNOWN_CLIENTS, MatterId a positive int, and
MatterGuid a 36-character hex GUID. No accepted form holds a character that
needs URL escaping, so a value that would need it is refused, never escaped.
Each value still passes through urllib.parse.quote with no safe characters,
which leaves every accepted value unchanged. A message names the field and
never prints the value. The module makes no network call.
"""

from __future__ import annotations

import re
import string
from urllib.parse import quote

# PENDING PM CONFIRMATION (E-0318, E-0323; the PM item on the source_link URL
# pattern). Set it to the client's public Legistar detail-page pattern, using
# only the fields {client}, {matter_id} and {matter_guid}. Until then it is
# None, and no link is built. A PM change touches only this line.
SOURCE_LINK_PATTERN = None

FIELDS = frozenset({"client", "matter_id", "matter_guid"})

# The 11 client folder names of copy 040830Z. build_corpus uses the folder name
# as the client.
KNOWN_CLIENTS = frozenset(
    {
        "atlantaga",
        "austintexas",
        "charlottenc",
        "harriscountytx",
        "houstonisd",
        "madison",
        "miamidade",
        "occompt",
        "seattle",
        "seminolecountyfl",
        "wake",
    }
)

HEX = "[0-9A-Fa-f]"
GUID_FORM = re.compile(f"{HEX}{{8}}-{HEX}{{4}}-{HEX}{{4}}-{HEX}{{4}}-{HEX}{{12}}")


class SourceLinkError(ValueError):
    """An input or the pattern is refused. The message names the field only."""


class PatternPendingError(SourceLinkError):
    """SOURCE_LINK_PATTERN is not yet confirmed by the PM; no link is built."""


def check_pattern(pattern):
    """Return ``pattern`` if it is a usable http(s) pattern; refuse it otherwise.

    Only the named fields in FIELDS are allowed, with no conversion or format
    spec, and at least one of {matter_id} and {matter_guid}, so each record's
    link is its own.
    """
    if pattern is None:
        raise PatternPendingError("the source_link pattern is pending PM confirmation")
    if not isinstance(pattern, str) or not pattern.startswith(("https://", "http://")):
        raise SourceLinkError("the source_link pattern must be an http(s) link")
    try:
        parts = list(string.Formatter().parse(pattern))
    except ValueError:
        raise SourceLinkError(
            "the source_link pattern is not a format string"
        ) from None
    used = set()
    for _, name, spec, conversion in parts:
        if name is None:
            continue
        if name not in FIELDS or spec or conversion:
            raise SourceLinkError("the source_link pattern uses an unknown field")
        used.add(name)
    if not used & {"matter_id", "matter_guid"}:
        raise SourceLinkError("the source_link pattern names no MatterId or MatterGuid")
    return pattern


def source_link(client, matter_id, matter_guid, pattern=None):
    """Return the record's source_link; ``pattern`` defaults to SOURCE_LINK_PATTERN.

    The inputs are checked first, so a bad record is refused even while the
    pattern is pending. Raise SourceLinkError for a refused input or pattern,
    and PatternPendingError while the pattern is unconfirmed.
    """
    if not isinstance(client, str) or client not in KNOWN_CLIENTS:
        raise SourceLinkError("unknown client")
    if matter_id is None or matter_id == "":
        raise SourceLinkError("MatterId is missing")
    if isinstance(matter_id, bool) or not isinstance(matter_id, int) or matter_id < 1:
        raise SourceLinkError("MatterId is not a positive integer")
    if matter_guid is None or matter_guid == "":
        raise SourceLinkError("MatterGuid is missing")
    if not isinstance(matter_guid, str) or not GUID_FORM.fullmatch(matter_guid):
        raise SourceLinkError("MatterGuid is not a 36-character GUID")
    pattern = check_pattern(SOURCE_LINK_PATTERN if pattern is None else pattern)
    values = {"client": client, "matter_id": str(matter_id), "matter_guid": matter_guid}
    quoted = {key: quote(value, safe="") for key, value in values.items()}
    return pattern.format(**quoted)
