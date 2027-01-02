"""Model of the L332 offline search on Python's sqlite3 (draft, never run).

Standard library only, in memory, no network, no environment variable, no
write to disk.

What it takes from the Kotlin sources, as text: the query strings of
SearchDao.kt, and the delete lines of LocalStorageDao.kt in the order that
deleteAll() calls them. What it writes itself: the tables, the full-text
table (FTS4, which the Room annotation names), the four triggers, the word
query rule, the pair checks, the blob check and the cosine ranking.

So a pass shows that those queries are valid SQLite and that the requirement
can hold in SQLite. It does not show that Room creates these tables or
triggers, that the Kotlin compiles, or how long anything takes on a device.
"""

from __future__ import annotations

import math
import re
import sqlite3
import struct
import unicodedata
from pathlib import Path

KOTLIN_RELATIVE = Path("src/main/kotlin/org/civicwindow/data/localstorage")

SCHEMA = """
CREATE TABLE jurisdiction (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, kind TEXT);
CREATE TABLE interest_profile (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    interest_kind TEXT NOT NULL, interest_text TEXT NOT NULL);
CREATE TABLE chosen_place (name TEXT PRIMARY KEY NOT NULL, kind TEXT);
CREATE TABLE fetch_event (
    id INTEGER PRIMARY KEY AUTOINCREMENT, source_key TEXT NOT NULL);
CREATE TABLE source_artifact (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    jurisdiction_id INTEGER NOT NULL
        REFERENCES jurisdiction(id) ON DELETE CASCADE,
    source_id TEXT NOT NULL, source_url TEXT NOT NULL,
    retrieved_at TEXT NOT NULL, content_hash TEXT, fetch_event_id INTEGER);
CREATE TABLE agenda_item (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_artifact_id INTEGER NOT NULL
        REFERENCES source_artifact(id) ON DELETE CASCADE,
    item_identifier TEXT, title TEXT, text TEXT);
CREATE TABLE record_embedding (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agenda_item_id INTEGER NOT NULL
        REFERENCES agenda_item(id) ON DELETE CASCADE,
    model_sha256 TEXT NOT NULL, companions_sha256 TEXT NOT NULL,
    dimension INTEGER NOT NULL, vector BLOB NOT NULL,
    UNIQUE (agenda_item_id, model_sha256, companions_sha256));
CREATE INDEX record_embedding_pair
    ON record_embedding (model_sha256, companions_sha256);
"""

FULL_TEXT = """
CREATE VIRTUAL TABLE agenda_item_fts USING fts4(
    content="agenda_item", title, text, tokenize=unicode61);
CREATE TRIGGER fts_before_update BEFORE UPDATE ON agenda_item BEGIN
    DELETE FROM agenda_item_fts WHERE docid = OLD.rowid;
END;
CREATE TRIGGER fts_before_delete BEFORE DELETE ON agenda_item BEGIN
    DELETE FROM agenda_item_fts WHERE docid = OLD.rowid;
END;
CREATE TRIGGER fts_after_update AFTER UPDATE ON agenda_item BEGIN
    INSERT INTO agenda_item_fts(docid, title, text)
    VALUES (NEW.rowid, NEW.title, NEW.text);
END;
CREATE TRIGGER fts_after_insert AFTER INSERT ON agenda_item BEGIN
    INSERT INTO agenda_item_fts(docid, title, text)
    VALUES (NEW.rowid, NEW.title, NEW.text);
END;
"""

_QUERY = re.compile(r"@Query\((.*?)\)\s*abstract suspend fun (\w+)\(", re.DOTALL)
_STRING = re.compile(r'"""(.*?)"""|"((?:[^"\\\n]|\\.)*)"', re.DOTALL)
_DELETE_ALL = re.compile(r"fun deleteAll\(\)\s*\{(.*?)\}", re.DOTALL)
_CALL = re.compile(r"(\w+)\(\)")


# The name mirrors the Kotlin type in RecordSearch.kt, so no Error suffix.
class VectorDimensionMismatch(ValueError):  # noqa: N818
    """A vector's length disagrees with its pair, as in RecordSearch.kt."""

    def __init__(self, expected: int, actual: int) -> None:
        """Keep both lengths; for a stored blob both count bytes."""
        super().__init__(
            f"vector dimension mismatch: expected {expected}, actual {actual}"
        )
        self.expected = expected
        self.actual = actual


def full_text_missing() -> str | None:
    """Return why this SQLite cannot run the model, or None when it can."""
    connection = sqlite3.connect(":memory:")
    try:
        connection.execute(
            "CREATE VIRTUAL TABLE probe USING fts4(body, tokenize=unicode61)"
        )
    except sqlite3.OperationalError as exc:
        return f"this SQLite has no FTS4 with unicode61: {exc}"
    finally:
        connection.close()
    return None


def kotlin_queries(text: str) -> dict[str, str]:
    """Return the SQL of each @Query function in a Kotlin source text."""
    queries: dict[str, str] = {}
    # Line comments go first: a header comment may name the annotation.
    lines = text.splitlines()
    code = "\n".join(x for x in lines if not x.lstrip().startswith("//"))
    for argument, name in _QUERY.findall(code):
        parts = [triple or plain for triple, plain in _STRING.findall(argument)]
        queries[name] = "".join(parts)
    return queries


def delete_all_statements(text: str) -> list[str]:
    """Return the SQL that deleteAll() runs, in its order."""
    body = _DELETE_ALL.search(text)
    if body is None:
        raise ValueError("no deleteAll() body found")
    queries = kotlin_queries(text)
    return [queries[name] for name in _CALL.findall(body.group(1))]


def match_expression(query: str) -> str | None:
    """Return quoted terms for the words of the query, or None without one.

    A word is a run of letters, marks and digits, as in SearchText.
    """
    spaced = "".join(
        char if unicodedata.category(char)[0] in "LMN" else " " for char in query
    )
    terms = spaced.split()
    return " ".join(f'"{term}"' for term in terms) if terms else None


def usable(vector: list[float]) -> bool:
    """Return True for a non-empty, finite vector that is not all zero."""
    if not vector or not all(math.isfinite(value) for value in vector):
        return False
    return any(value != 0 for value in vector)


def to_bytes(vector: list[float]) -> bytes:
    """Pack a vector as little-endian 32-bit floats."""
    return struct.pack(f"<{len(vector)}f", *vector)


def from_bytes(data: bytes) -> list[float]:
    """Unpack little-endian 32-bit floats."""
    return list(struct.unpack(f"<{len(data) // 4}f", data))


def stored_vector(dimension: int, data: bytes) -> list[float]:
    """Return a stored vector, or raise when its size is not dimension x 4."""
    if len(data) != dimension * 4:
        raise VectorDimensionMismatch(dimension * 4, len(data))
    return from_bytes(data)


def cosine(first: list[float], second: list[float]) -> float:
    """Return the cosine similarity of two usable vectors of one length."""
    if len(first) != len(second):
        raise VectorDimensionMismatch(len(second), len(first))
    dot = sum(a * b for a, b in zip(first, second, strict=True))
    first_length = math.sqrt(sum(a * a for a in first))
    second_length = math.sqrt(sum(b * b for b in second))
    return dot / (first_length * second_length)


def require_pair(model_sha256: str, companions_sha256: str) -> None:
    """Refuse a blank hash of the pair."""
    if not model_sha256.strip():
        raise ValueError("blank model hash")
    if not companions_sha256.strip():
        raise ValueError("blank companions digest")


class SearchModel:
    """The tables, the index and the two searches, in an in-memory database."""

    def __init__(self, module_dir: Path, events: dict, sources: dict) -> None:
        """Create the database and read the queries of the Kotlin sources."""
        kotlin = module_dir / KOTLIN_RELATIVE
        search = (kotlin / "SearchDao.kt").read_text(encoding="utf-8")
        storage = (kotlin / "LocalStorageDao.kt").read_text(encoding="utf-8")
        self.queries = kotlin_queries(search)
        self.delete_statements = delete_all_statements(storage)
        self.events = {int(key): value for key, value in events.items()}
        self.sources = sources
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA + FULL_TEXT)

    def close(self) -> None:
        """Close the database."""
        self.db.close()

    def store_record(self, record: dict) -> int | None:
        """Store one record; return its agenda item id, if it has an item."""
        with self.db:
            name = record["municipality"]
            self.db.execute(
                "INSERT OR IGNORE INTO jurisdiction (name) VALUES (?)", (name,)
            )
            jurisdiction = self.db.execute(
                "SELECT id FROM jurisdiction WHERE name = ?", (name,)
            ).fetchone()[0]
            artifact = self.db.execute(
                "INSERT INTO source_artifact (jurisdiction_id, source_id,"
                " source_url, retrieved_at, content_hash, fetch_event_id)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (
                    jurisdiction,
                    record["source_id"],
                    record["source_link"],
                    record["retrieved_at"],
                    record.get("content_hash"),
                    record.get("fetch_event_id"),
                ),
            ).lastrowid
            fields = [record.get(k) for k in ("item_identifier", "title", "text")]
            if all(value is None for value in fields):
                return None
            return self.db.execute(
                "INSERT INTO agenda_item (source_artifact_id, item_identifier,"
                " title, text) VALUES (?, ?, ?, ?)",
                (artifact, *fields),
            ).lastrowid

    def delete_all(self) -> None:
        """Run the delete statements of deleteAll(), in one transaction."""
        with self.db:
            for statement in self.delete_statements:
                self.db.execute(statement)

    def check_index(self) -> None:
        """Raise when the full-text index disagrees with its content table."""
        self.db.execute(
            "INSERT INTO agenda_item_fts(agenda_item_fts) VALUES('integrity-check')"
        )

    def count_embeddings(self) -> int:
        """Return the number of stored embeddings, of every pair."""
        return self.db.execute("SELECT COUNT(*) FROM record_embedding").fetchone()[0]

    def refresh_of(self, event_id: int | None) -> dict | None:
        """Return the state of the event's own source; None means unknown."""
        key = self.events.get(event_id)
        if key is None:
            return None
        return {"source_key": key, **self.sources[key]}

    def _result(self, row: sqlite3.Row, similarity: float | None) -> dict:
        """Build one search result."""
        result = dict(row)
        result["refresh"] = self.refresh_of(row["fetch_event_id"])
        result["similarity"] = similarity
        return result

    def search_text(self, query: str, limit: int) -> list[dict]:
        """Return the records whose title or text holds every word."""
        match = match_expression(query)
        if match is None or limit <= 0:
            return []
        rows = self.db.execute(
            self.queries["matchText"], {"match": match, "limit": limit}
        )
        return [self._result(row, None) for row in rows]

    def _pair(self, model_sha256: str, companions_sha256: str) -> dict:
        """Return the bound values of a query by pair."""
        return {"modelSha256": model_sha256, "companionsSha256": companions_sha256}

    def _dimension(self, model_sha256: str, companions_sha256: str) -> int | None:
        """Return the dimension stored for the pair, if any."""
        row = self.db.execute(
            self.queries["dimensionOfPair"],
            self._pair(model_sha256, companions_sha256),
        ).fetchone()
        return None if row is None else row[0]

    def store_embedding(
        self,
        item_id: int,
        model_sha256: str,
        companions_sha256: str,
        vector: list[float],
    ) -> None:
        """Check and store one embedding, replacing one of the same pair."""
        require_pair(model_sha256, companions_sha256)
        if not usable(vector):
            raise ValueError("unusable vector")
        with self.db:
            count = self.db.execute(
                self.queries["countSearchableItems"], {"agendaItemId": item_id}
            ).fetchone()[0]
            if count != 1:
                raise ValueError(f"no searchable item: {item_id}")
            dimension = self._dimension(model_sha256, companions_sha256)
            if dimension is not None and dimension != len(vector):
                raise VectorDimensionMismatch(dimension, len(vector))
            self.db.execute(
                "INSERT OR REPLACE INTO record_embedding (agenda_item_id,"
                " model_sha256, companions_sha256, dimension, vector)"
                " VALUES (?, ?, ?, ?, ?)",
                (
                    item_id,
                    model_sha256,
                    companions_sha256,
                    len(vector),
                    to_bytes(vector),
                ),
            )

    def search_similar(
        self,
        model_sha256: str,
        companions_sha256: str,
        vector: list[float],
        limit: int,
    ) -> list[dict]:
        """Return records ranked by cosine similarity over one pair."""
        require_pair(model_sha256, companions_sha256)
        if not usable(vector):
            raise ValueError("unusable vector")
        dimension = self._dimension(model_sha256, companions_sha256)
        if dimension is None:
            return []
        if dimension != len(vector):
            raise VectorDimensionMismatch(dimension, len(vector))
        if limit <= 0:
            return []
        stored = self.db.execute(
            self.queries["embeddingsOfPair"],
            self._pair(model_sha256, companions_sha256),
        )
        scored = [
            (
                row["agenda_item_id"],
                cosine(vector, stored_vector(row["dimension"], row["vector"])),
            )
            for row in stored
        ]
        ranked = sorted(scored, key=lambda pair: (-pair[1], pair[0]))[:limit]
        if not ranked:
            return []
        names = [f"id{index}" for index in range(len(ranked))]
        sql = self.queries["rowsOfItems"].replace(
            ":agendaItemIds", ", ".join(f":{name}" for name in names)
        )
        values = {n: pair[0] for n, pair in zip(names, ranked, strict=True)}
        rows = {row["agenda_item_id"]: row for row in self.db.execute(sql, values)}
        return [self._result(rows[i], score) for i, score in ranked if i in rows]
