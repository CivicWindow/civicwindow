"""Model the L333 retrieval outcome rules offline (draft, never run).

Standard library only: no file read, no write, no network, no environment
variable. This is a Python statement of the rules that RetrievalLog.kt and the
storage code are meant to follow (OUTCOMES_DESIGN.md).

A pass of its tests shows only that the stated rules agree with the cases. It
tests no Kotlin, no SQL and no Room: it does not show that anything is stored,
read back or rolled back on a device.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import datetime

SUCCESS = "SUCCESS"
EMPTY_SUCCESS = "EMPTY_SUCCESS"
FAILED = "FAILED"
MISSING_MODEL = "MISSING_MODEL"
OUTCOMES = (SUCCESS, EMPTY_SUCCESS, FAILED, MISSING_MODEL)

NEVER_SUCCEEDED = "NEVER_SUCCEEDED"
FRESH = "FRESH"
STALE = "STALE"

RULES = (
    "BLANK_SOURCE_KEY",
    "BAD_TIME",
    "NEGATIVE_COUNT",
    "SUCCESS_WITH_FAILURE_CLASS",
    "SUCCESS_WITHOUT_RECORDS",
    "EMPTY_SUCCESS_WITH_FAILURE_CLASS",
    "EMPTY_SUCCESS_WITH_COUNTS",
    "FAILED_WITHOUT_FAILURE_CLASS",
    "MISSING_MODEL_WITH_FAILURE_CLASS",
    "MISSING_MODEL_WITH_COUNTS",
    "RECORDS_REQUIRE_STORE_RETRIEVAL",
    "RECORD_COUNT_MISMATCH",
    "CALLER_SET_FETCH_EVENT_ID",
    "NEGATIVE_THRESHOLD",
)

_TIME_FORM = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


class RefusedError(ValueError):
    """An input was refused; the rule attribute names why."""

    def __init__(self, rule: str) -> None:
        """Keep the name of the rule that refused the input."""
        super().__init__(rule)
        self.rule = rule


@dataclass(frozen=True)
class FetchEvent:
    """One outcome to store."""

    source_key: str
    finished_at: str
    outcome: str
    failure_class: str | None = None
    record_count: int = 0
    rejected_count: int = 0


@dataclass(frozen=True)
class Record:
    """One record, reduced to the fields the rules use."""

    municipality: str
    source_id: str
    title: str | None = None
    fetch_event_id: int | None = None


@dataclass(frozen=True)
class SourceStatus:
    """What the log knows about one source."""

    last_attempt: FetchEvent | None
    last_success_at: str | None
    suspect_empty_since: str | None
    model_missing_since: str | None
    freshness: str


def _refuse_if(condition: bool, rule: str) -> None:
    """Raise a refusal when the condition holds."""
    if condition:
        raise RefusedError(rule)


def parse_time(value: str) -> datetime:
    """Return the time, refusing any form but YYYY-MM-DDThh:mm:ssZ."""
    _refuse_if(_TIME_FORM.fullmatch(value) is None, "BAD_TIME")
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise RefusedError("BAD_TIME") from exc


def validate(event: FetchEvent) -> None:
    """Refuse an event whose fields do not fit its outcome."""
    _refuse_if(not event.source_key.strip(), "BLANK_SOURCE_KEY")
    parse_time(event.finished_at)
    negative = event.record_count < 0 or event.rejected_count < 0
    _refuse_if(negative, "NEGATIVE_COUNT")
    has_class = event.failure_class is not None
    has_counts = event.record_count != 0 or event.rejected_count != 0
    if event.outcome == SUCCESS:
        _refuse_if(has_class, "SUCCESS_WITH_FAILURE_CLASS")
        _refuse_if(event.record_count == 0, "SUCCESS_WITHOUT_RECORDS")
    elif event.outcome == EMPTY_SUCCESS:
        _refuse_if(has_class, "EMPTY_SUCCESS_WITH_FAILURE_CLASS")
        _refuse_if(has_counts, "EMPTY_SUCCESS_WITH_COUNTS")
    elif event.outcome == FAILED:
        blank = not (event.failure_class or "").strip()
        _refuse_if(blank, "FAILED_WITHOUT_FAILURE_CLASS")
    elif event.outcome == MISSING_MODEL:
        _refuse_if(has_class, "MISSING_MODEL_WITH_FAILURE_CLASS")
        _refuse_if(has_counts, "MISSING_MODEL_WITH_COUNTS")
    else:
        raise ValueError(f"not an outcome: {event.outcome}")


def compute_status(
    events: list[FetchEvent], now: str, stale_after_seconds: int
) -> SourceStatus:
    """Return the status from one source's events, ordered oldest first."""
    now_time = parse_time(now)
    _refuse_if(stale_after_seconds < 0, "NEGATIVE_THRESHOLD")
    last_attempt = None
    last_success_at = None
    suspect_since = None
    missing_at = None
    had_records = False
    for event in events:
        if event.outcome == SUCCESS:
            last_success_at = event.finished_at
            suspect_since = None
        elif event.outcome == EMPTY_SUCCESS:
            if had_records:
                suspect_since = suspect_since or event.finished_at
            else:
                last_success_at = event.finished_at
        elif event.outcome == MISSING_MODEL:
            missing_at = event.finished_at
        if event.outcome != MISSING_MODEL:
            last_attempt = event
        had_records = had_records or event.record_count > 0
    if missing_at is not None and last_attempt is not None:
        if missing_at < last_attempt.finished_at:
            missing_at = None
    if last_success_at is None:
        freshness = NEVER_SUCCEEDED
    else:
        age = now_time - parse_time(last_success_at)
        freshness = STALE if age.total_seconds() > stale_after_seconds else FRESH
    return SourceStatus(
        last_attempt, last_success_at, suspect_since, missing_at, freshness
    )


class Store:
    """An in-memory stand-in for the records and the retrieval log."""

    def __init__(self) -> None:
        """Start with no events and no records."""
        self._events: dict[int, FetchEvent] = {}
        self._records: list[Record] = []
        self._next_id = 1

    def _add_event(self, event: FetchEvent) -> int:
        """Store an event and return its identifier."""
        event_id = self._next_id
        self._next_id += 1
        self._events[event_id] = event
        return event_id

    def _add_record(self, record: Record) -> None:
        """Store a record, refusing one that cannot be written."""
        if not record.source_id:
            raise ValueError("a record needs a source_id")
        self._records.append(record)

    def record_outcome(self, event: FetchEvent) -> int:
        """Store an outcome that has no records."""
        validate(event)
        _refuse_if(event.record_count != 0, "RECORDS_REQUIRE_STORE_RETRIEVAL")
        return self._add_event(event)

    def store_record(self, record: Record) -> None:
        """Store a record outside a retrieval."""
        _refuse_if(record.fetch_event_id is not None, "CALLER_SET_FETCH_EVENT_ID")
        self._add_record(record)

    def store_retrieval(self, event: FetchEvent, records: list[Record]) -> int:
        """Store an event and its records, all or nothing."""
        validate(event)
        _refuse_if(event.record_count != len(records), "RECORD_COUNT_MISMATCH")
        carried = any(r.fetch_event_id is not None for r in records)
        _refuse_if(carried, "CALLER_SET_FETCH_EVENT_ID")
        events_before = dict(self._events)
        records_before = list(self._records)
        try:
            event_id = self._add_event(event)
            for record in records:
                self._add_record(replace(record, fetch_event_id=event_id))
        except ValueError:
            self._events = events_before
            self._records = records_before
            raise
        return event_id

    def list_records(self) -> list[Record]:
        """Return every record in storage order."""
        return list(self._records)

    def filter_records(self, municipality: str | None = None) -> list[Record]:
        """Return the records of a jurisdiction, or all when it is not set."""
        return [
            r
            for r in self._records
            if municipality is None or r.municipality == municipality
        ]

    def list_outcomes(self, source_key: str) -> list[FetchEvent]:
        """Return the source's events by finished time, then identifier."""
        found = [
            (event.finished_at, event_id, event)
            for event_id, event in self._events.items()
            if event.source_key == source_key
        ]
        return [event for _, _, event in sorted(found, key=lambda x: x[:2])]

    def source_status(
        self, source_key: str, now: str, stale_after_seconds: int
    ) -> SourceStatus:
        """Return the status of one source."""
        events = self.list_outcomes(source_key)
        return compute_status(events, now, stale_after_seconds)

    def last_success(self, source_key: str) -> str | None:
        """Return the time of the source's last success, if it has one."""
        events = self.list_outcomes(source_key)
        return compute_status(events, "2000-01-01T00:00:00Z", 0).last_success_at

    def source_key_of_event(self, event_id: int | None) -> str | None:
        """Return the event's source, or None when it is unknown."""
        event = self._events.get(event_id)
        return None if event is None else event.source_key

    def delete_all(self) -> None:
        """Delete every event and record."""
        self._events = {}
        self._records = []
