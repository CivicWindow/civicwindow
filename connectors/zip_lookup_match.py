"""Match a typed ZIP code to the supported places (ticket L376, part 1).

This is the Python twin of the Kotlin match function. Both follow the same rule and
read the same shared cases (contracts/src/test/resources/zip_lookup_cases.tsv).

The rule, in order:

1. Accept exactly five ASCII digits, or five digits, a hyphen and four digits (a
   ZIP+4). Anything else gives the fixed code ``input_invalid``. The code holds no
   part of the input, and the input is never logged.
2. A ZIP code that is not a key of the file gives the empty list.
3. Keep every item whose share is at least 0.01.
4. Mark an item ``partial`` when its share is below 0.99.
5. Order the cities first, by share from high to low and then by name, and then the
   states, by name.

A lookup that is empty or does not hold together is never read as "a place was
dropped": reading it raises ``lookup_unavailable``, and the caller shows that.

This module opens no file, makes no network call, writes no log and shows nothing.
It imports only the standard library's dataclasses and re.
"""

import re
from dataclasses import dataclass

LOOKUP_FORMAT = "civicwindow-zip-lookup"
LOOKUP_VERSION = "v0.1"
INPUT_INVALID = "input_invalid"
LOOKUP_UNAVAILABLE = "lookup_unavailable"
MIN_SHARE = 0.01
PARTIAL_BELOW = 0.99
CITY = "city"
STATE = "state"
ZIP_INPUT = r"[0-9]{5}(?:-[0-9]{4})?"
ZIP_CODE = r"[0-9]{5}"


@dataclass(frozen=True)
class Jurisdiction:
    """Hold one place of the lookup: a city or a state."""

    key: str
    name: str
    kind: str
    state: str

    def __post_init__(self):
        """Refuse a place that is not a complete city or state entry."""
        for value in (self.key, self.name, self.state):
            if not isinstance(value, str) or value.strip() == "":
                raise ValueError(LOOKUP_UNAVAILABLE)
        if self.kind not in (CITY, STATE):
            raise ValueError(LOOKUP_UNAVAILABLE)


@dataclass(frozen=True)
class Match:
    """Hold one place that matched a ZIP code."""

    key: str
    name: str
    kind: str
    state: str
    share: float
    partial: bool


@dataclass(frozen=True)
class Lookup:
    """Hold the places and the ZIP codes of a lookup file."""

    jurisdictions: dict
    zips: dict

    def __post_init__(self):
        """Refuse a lookup that is empty or whose parts do not agree."""
        if not isinstance(self.jurisdictions, dict) or not isinstance(self.zips, dict):
            raise ValueError(LOOKUP_UNAVAILABLE)
        if not self.jurisdictions or not self.zips:
            raise ValueError(LOOKUP_UNAVAILABLE)
        names = set()
        for key, place in self.jurisdictions.items():
            if not isinstance(place, Jurisdiction) or place.key != key:
                raise ValueError(LOOKUP_UNAVAILABLE)
            folded = place.name.casefold()
            if folded in names:
                raise ValueError(LOOKUP_UNAVAILABLE)
            names.add(folded)
        for zip_code, pairs in self.zips.items():
            self._check_zip(zip_code, pairs)

    def _check_zip(self, zip_code, pairs):
        """Refuse a ZIP code whose key or items are not usable."""
        if not isinstance(zip_code, str) or re.fullmatch(ZIP_CODE, zip_code) is None:
            raise ValueError(LOOKUP_UNAVAILABLE)
        if not isinstance(pairs, tuple) or not pairs:
            raise ValueError(LOOKUP_UNAVAILABLE)
        used = set()
        for pair in pairs:
            if not isinstance(pair, tuple) or len(pair) != 2:
                raise ValueError(LOOKUP_UNAVAILABLE)
            key, share = pair
            if not isinstance(key, str) or key not in self.jurisdictions:
                raise ValueError(LOOKUP_UNAVAILABLE)
            if key in used:
                raise ValueError(LOOKUP_UNAVAILABLE)
            used.add(key)
            if isinstance(share, bool) or not isinstance(share, (int, float)):
                raise ValueError(LOOKUP_UNAVAILABLE)
            if not 0 < share <= 1:
                raise ValueError(LOOKUP_UNAVAILABLE)


def _place_of(entry):
    """Return the place that one entry of the file describes."""
    if not isinstance(entry, dict):
        raise ValueError(LOOKUP_UNAVAILABLE)
    try:
        return Jurisdiction(entry["key"], entry["name"], entry["kind"], entry["state"])
    except KeyError:
        raise ValueError(LOOKUP_UNAVAILABLE) from None


def _pair_of(item):
    """Return the key and share that one item of a ZIP code holds."""
    if not isinstance(item, dict) or "j" not in item or "share" not in item:
        raise ValueError(LOOKUP_UNAVAILABLE)
    return (item["j"], item["share"])


def lookup_from_data(data):
    """Build a lookup from parsed lookup-file data, or raise lookup_unavailable."""
    if not isinstance(data, dict):
        raise ValueError(LOOKUP_UNAVAILABLE)
    if data.get("format") != LOOKUP_FORMAT or data.get("version") != LOOKUP_VERSION:
        raise ValueError(LOOKUP_UNAVAILABLE)
    entries = data.get("jurisdictions")
    zips = data.get("zips")
    if not isinstance(entries, list) or not isinstance(zips, dict):
        raise ValueError(LOOKUP_UNAVAILABLE)
    jurisdictions = {}
    for entry in entries:
        place = _place_of(entry)
        if place.key in jurisdictions:
            raise ValueError(LOOKUP_UNAVAILABLE)
        jurisdictions[place.key] = place
    pairs = {}
    for zip_code, items in zips.items():
        if not isinstance(items, list):
            raise ValueError(LOOKUP_UNAVAILABLE)
        pairs[zip_code] = tuple(_pair_of(item) for item in items)
    return Lookup(jurisdictions, pairs)


def _order(found):
    """Return the sort key of a match: cities by share then name, then states."""
    if found.kind == CITY:
        return (0, -found.share, found.name)
    return (1, 0.0, found.name)


def match(text, lookup):
    """Return the places for a typed ZIP code, or the fixed code input_invalid.

    The result is a list of Match (empty when the ZIP code is not in the file) or
    the INPUT_INVALID string. Nothing of the input is kept, logged or returned.
    """
    if not isinstance(text, str) or re.fullmatch(ZIP_INPUT, text) is None:
        return INPUT_INVALID
    found = []
    for key, share in lookup.zips.get(text[:5], ()):
        if share < MIN_SHARE:
            continue
        place = lookup.jurisdictions[key]
        partial = share < PARTIAL_BELOW
        found.append(
            Match(place.key, place.name, place.kind, place.state, float(share), partial)
        )
    found.sort(key=_order)
    return found
