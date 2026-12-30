"""Model the L330 normalization rules offline (draft, never run).

Standard library only: no file read, no write, no network, no environment
variable. This is a Python statement of the rules that Normalizer.kt,
ContentHash.kt and the insert-if-absent write are meant to follow
(NORMALIZATION_DESIGN.md).

A pass of its tests shows only that the stated rules agree with the cases. It
tests no Kotlin, no SQL and no Room.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

ALL_REJECTED = "all_rejected"
STORAGE_ERROR = "storage_error"
WRONG_JURISDICTION = "wrong_jurisdiction"

TRANSPORT_CLASSES = (
    "timeout",
    "network_error",
    "incomplete_response",
    "response_too_large",
)
_HTTP_CLASS = re.compile(r"http_[0-9]{3}")

HASHED_FIELDS = (
    "municipality",
    "source_id",
    "source_link",
    "item_identifier",
    "title",
    "text",
)
REQUIRED_FIELDS = ("municipality", "source_id", "source_link", "retrieved_at")
NOT_STORED_FIELDS = ("official_page_link", "body_name", "meeting_date")

# The L327 schema's patterns without the anchors, applied to the whole value.
PATTERNS = {
    "municipality": r"\S.*",
    "source_id": r"\S+",
    "source_link": r"https://\S+",
    "retrieved_at": r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z",
    "official_page_link": r"https://\S+",
    "content_hash": r"[0-9a-f]{64}",
    "jurisdiction_kind": r"\S.*",
    "body_name": r"\S.*",
    "meeting_date": r"[0-9]{4}-[0-9]{2}-[0-9]{2}",
    "item_identifier": r"\S+( \S+)*",
    "title": r"\S.*",
    "text": r"[\s\S]*\S[\s\S]*",
}

# Java's \s lacks some characters that Python's \S refuses, and its Unicode flag
# lacks others, so Normalizer.kt names the characters instead. KOTLIN_CONSTANTS
# holds the class that Normalizer.kt spells out, and KOTLIN_PATTERNS the
# templates its Regex(...) calls hold. Only item_identifier differs.
KOTLIN_CONSTANTS = {
    "ITEM_ID_CHAR": (
        r"[^\t-\r\x1C-\x20\x85\xA0\u1680\u2000-\u200A\u2028\u2029\u202F\u205F\u3000]"
    ),
}
KOTLIN_PATTERNS = {
    **PATTERNS,
    "item_identifier": "$ITEM_ID_CHAR+( $ITEM_ID_CHAR+)*+",
}


def expand_kotlin(template):
    """Return the template with each $NAME replaced by its constant's text."""

    def replace(found):
        name = found.group(1)
        if name not in KOTLIN_CONSTANTS:
            raise ValueError(f"unknown Kotlin constant: ${name}")
        return KOTLIN_CONSTANTS[name]

    return re.sub(r"[$]([A-Za-z_][A-Za-z_0-9]*)", replace, template)


@dataclass(frozen=True)
class Plan:
    """What a connector result turns into, before anything is written."""

    event: dict
    records: list
    rejections: list
    fields_not_stored: list


def preimage(record: dict) -> bytes:
    """Return the bytes the content hash is taken over."""
    parts = []
    for name in HASHED_FIELDS:
        value = record.get(name)
        if value is not None:
            encoded = value.encode("utf-8", "replace")
            parts.append(f"{name}={len(encoded)}:".encode() + encoded + b"\n")
    return b"".join(parts)


def content_hash(record: dict) -> str:
    """Return the SHA-256 of the record's preimage in lowercase hexadecimal."""
    return hashlib.sha256(preimage(record)).hexdigest()


def _matches(name: str, value: object) -> bool:
    """Return True when the value is text that fits the field's pattern."""
    return isinstance(value, str) and re.fullmatch(PATTERNS[name], value) is not None


def rejection_reason(record: dict, jurisdiction_name: str) -> str | None:
    """Return why the record is refused, or None when it is accepted."""
    for name in PATTERNS:
        value = record.get(name)
        if value is None:
            if name in REQUIRED_FIELDS:
                return f"missing_{name}"
        elif not _matches(name, value):
            return f"bad_{name}"
    if record["municipality"] != jurisdiction_name:
        return WRONG_JURISDICTION
    return None


def keeps_records(failure_class: str) -> bool:
    """Return True when the records of such a failure are kept."""
    if failure_class in TRANSPORT_CLASSES:
        return True
    return _HTTP_CLASS.fullmatch(failure_class) is not None


def _stored(record: dict, kind_from_result: str | None) -> dict:
    """Return the record as it is stored."""
    stored = {k: v for k, v in record.items() if k not in NOT_STORED_FIELDS}
    if stored.get("content_hash") is None:
        stored["content_hash"] = content_hash(record)
    missing_kind = stored.get("jurisdiction_kind") is None
    if missing_kind and _matches("jurisdiction_kind", kind_from_result):
        stored["jurisdiction_kind"] = kind_from_result
    return stored


def plan(result: dict) -> Plan:
    """Apply the outcome table to a connector result, rows in order."""
    failure = result.get("failure_class")
    event = {
        "source_key": result["source_key"],
        "finished_at": result["finished_at"],
        "outcome": "FAILED",
        "failure_class": failure,
        "record_count": 0,
        "rejected_count": 0,
    }
    if failure is not None and not keeps_records(failure):
        return Plan(event, [], [], [])
    accepted = []
    rejections = []
    not_stored = set()
    for position, record in enumerate(result["records"]):
        reason = rejection_reason(record, result["jurisdiction_name"])
        if reason is None:
            accepted.append(_stored(record, result.get("jurisdiction_kind")))
            not_stored.update(n for n in NOT_STORED_FIELDS if n in record)
        else:
            source_id = record.get("source_id")
            shown = source_id if _matches("source_id", source_id) else None
            rejections.append((position, shown, reason))
    if failure is None:
        if not result["records"]:
            event["outcome"] = "EMPTY_SUCCESS"
        elif not accepted:
            event["failure_class"] = ALL_REJECTED
        else:
            event["outcome"] = "SUCCESS"
    event["record_count"] = len(accepted)
    event["rejected_count"] = len(rejections)
    return Plan(event, accepted, rejections, sorted(not_stored))


def _identity(record: dict) -> tuple:
    """Return what makes two stored records identical."""
    return (record["municipality"], record["source_id"], record["content_hash"])


class Store:
    """An in-memory stand-in for the joint write and the read paths."""

    def __init__(self, fail_on: str | None = None) -> None:
        """Start empty; fail_on is a source ID whose insert fails."""
        self.fail_on = fail_on
        self.fail_outcomes = False
        self.events: list[dict] = []
        self.records: list[dict] = []

    def store_retrieval(self, event: dict, records: list[dict]) -> int:
        """Store the event and the records not yet held, all or nothing."""
        added = []
        held = {_identity(r) for r in self.records}
        event_id = len(self.events) + 1
        for record in records:
            if record["source_id"] == self.fail_on:
                raise RuntimeError("insert failed")
            if _identity(record) not in held:
                held.add(_identity(record))
                added.append({**record, "fetch_event_id": event_id})
        self.events.append(dict(event))
        self.records.extend(added)
        return event_id

    def record_outcome(self, event: dict) -> int:
        """Store an event that has no records."""
        if self.fail_outcomes:
            raise RuntimeError("outcome failed")
        self.events.append(dict(event))
        return len(self.events)

    def list_records(self) -> list[dict]:
        """Return every record in storage order."""
        return list(self.records)

    def filter_records(self, municipality: str | None = None) -> list[dict]:
        """Return the records of a jurisdiction, or all when it is not set."""
        return [
            r
            for r in self.records
            if municipality is None or r["municipality"] == municipality
        ]


def normalize(store: Store, result: dict) -> tuple[int, Plan, Exception | None]:
    """Write the plan; on a failed write, record storage_error instead."""
    planned = plan(result)
    try:
        return store.store_retrieval(planned.event, planned.records), planned, None
    except RuntimeError as error:
        failed = {
            **planned.event,
            "outcome": "FAILED",
            "failure_class": STORAGE_ERROR,
            "record_count": 0,
        }
        try:
            event_id = store.record_outcome(failed)
        except RuntimeError as second:
            raise error from second
        return event_id, planned, error
