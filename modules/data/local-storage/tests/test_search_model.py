"""Test the L332 search model (draft, never run).

The model runs the query text of SearchDao.kt and the delete order of
LocalStorageDao.kt on Python's sqlite3, with its own tables and triggers. A
green test shows that the requirement can hold in SQLite. It does not show
that Room does it, that the Kotlin compiles, or any time on a device.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

MODULE_NAME = "search_model"
MODULE_DIR = Path(__file__).resolve().parent.parent

_spec = importlib.util.spec_from_file_location(
    MODULE_NAME, MODULE_DIR / "search_model.py"
)
assert _spec is not None
assert _spec.loader is not None
search = importlib.util.module_from_spec(_spec)
sys.modules[MODULE_NAME] = search
_spec.loader.exec_module(search)

FIXTURES = json.loads(
    (MODULE_DIR / "fixtures" / "search_fixtures.json").read_text(encoding="utf-8")
)
PAIR_A = FIXTURES["pairs"]["a"]
PAIR_B = FIXTURES["pairs"]["b"]
MODEL_A = PAIR_A["model_sha256"]
COMPANIONS_A = PAIR_A["companions_sha256"]
MODEL_B = PAIR_B["model_sha256"]
COMPANIONS_B = PAIR_B["companions_sha256"]


@pytest.fixture
def model():
    """Give an empty model, or skip where full-text search is missing."""
    reason = search.full_text_missing()
    if reason:
        pytest.skip(reason)
    built = search.SearchModel(MODULE_DIR, FIXTURES["events"], FIXTURES["sources"])
    yield built
    built.close()


@pytest.fixture
def loaded(model):
    """Give the model with the fixture records and their item ids."""
    ids = {r["source_id"]: model.store_record(r) for r in FIXTURES["records"]}
    return model, ids


def record(source_id, **changes):
    """Build one synthetic record."""
    value = {
        "municipality": "Example City",
        "source_id": source_id,
        "source_link": f"https://alpha.example.invalid/{source_id}",
        "retrieved_at": "2026-01-02T00:00:00Z",
        "content_hash": source_id,
        "fetch_event_id": 1,
        "item_identifier": None,
        "title": None,
        "text": None,
    }
    value.update(changes)
    return value


def found(model, query):
    """Return the source ids a word search gives."""
    return [r["source_id"] for r in model.search_text(query, 100)]


def similar(model, model_sha256, companions_sha256, vector, limit=10):
    """Return the source ids a vector search gives."""
    results = model.search_similar(model_sha256, companions_sha256, vector, limit)
    return [r["source_id"] for r in results]


def store_a(model, item, vector):
    """Store one embedding under pair a."""
    model.store_embedding(item, MODEL_A, COMPANIONS_A, vector)


def test_fixtures_are_synthetic():
    """Check that the fixtures are marked synthetic and use reserved hosts."""
    assert FIXTURES["synthetic"] is True
    for entry in FIXTURES["records"]:
        assert entry["source_link"].split("/")[2].endswith(".invalid")


def test_delete_all_clears_children_before_agenda_item():
    """Check the delete order read from the Kotlin source."""
    path = MODULE_DIR / search.KOTLIN_RELATIVE / "LocalStorageDao.kt"
    statements = search.delete_all_statements(path.read_text(encoding="utf-8"))
    item = statements.index("DELETE FROM agenda_item")
    assert statements.index("DELETE FROM record_embedding") < item
    assert statements.index("DELETE FROM agenda_item_fts") < item
    assert statements[:3] == [
        "DELETE FROM record_embedding",
        "DELETE FROM agenda_item_fts",
        "DELETE FROM agenda_item",
    ]


# The pair


def test_same_model_other_companions_is_not_returned(loaded):
    """Check that a vector of the same model and other companions is hidden."""
    model, ids = loaded
    store_a(model, ids["a-1"], [1.0, 0.0])
    model.store_embedding(ids["b-1"], MODEL_A, COMPANIONS_B, [1.0, 0.0])
    assert similar(model, MODEL_A, COMPANIONS_A, [1.0, 0.0]) == ["a-1"]
    assert similar(model, MODEL_A, COMPANIONS_B, [1.0, 0.0]) == ["b-1"]


def test_other_model_same_companions_is_not_returned(loaded):
    """Check that a vector of another model and the same companions is hidden."""
    model, ids = loaded
    store_a(model, ids["a-1"], [1.0, 0.0])
    model.store_embedding(ids["b-1"], MODEL_B, COMPANIONS_A, [1.0, 0.0, 0.0])
    assert similar(model, MODEL_A, COMPANIONS_A, [1.0, 0.0]) == ["a-1"]
    assert similar(model, MODEL_B, COMPANIONS_A, [1.0, 0.0, 0.0]) == ["b-1"]
    assert similar(model, MODEL_B, COMPANIONS_B, [1.0]) == []


@pytest.mark.parametrize(
    ("model_sha256", "companions_sha256", "reason"),
    [
        ("", COMPANIONS_A, "blank model hash"),
        ("  ", COMPANIONS_A, "blank model hash"),
        (MODEL_A, "", "blank companions digest"),
        (MODEL_A, " ", "blank companions digest"),
    ],
)
def test_both_hashes_are_required(loaded, model_sha256, companions_sha256, reason):
    """Check that a blank hash is refused on store and on search."""
    model, ids = loaded
    with pytest.raises(ValueError, match=reason):
        model.store_embedding(ids["a-1"], model_sha256, companions_sha256, [1.0])
    with pytest.raises(ValueError, match=reason):
        model.search_similar(model_sha256, companions_sha256, [1.0], 10)
    assert model.count_embeddings() == 0


def test_storing_again_replaces_within_a_pair(loaded):
    """Check that an item has one embedding per pair."""
    model, ids = loaded
    store_a(model, ids["a-1"], [1.0, 0.0])
    store_a(model, ids["a-1"], [0.0, 1.0])
    assert model.count_embeddings() == 1
    results = model.search_similar(MODEL_A, COMPANIONS_A, [0.0, 1.0], 10)
    assert [r["source_id"] for r in results] == ["a-1"]
    assert results[0]["similarity"] == pytest.approx(1.0)


def test_two_pairs_coexist_for_one_item(loaded):
    """Check that one item keeps an embedding under each of two pairs."""
    model, ids = loaded
    store_a(model, ids["a-1"], [1.0, 0.0])
    model.store_embedding(ids["a-1"], MODEL_B, COMPANIONS_B, [0.0, 0.0, 1.0])
    assert model.count_embeddings() == 2
    assert similar(model, MODEL_A, COMPANIONS_A, [1.0, 0.0]) == ["a-1"]
    assert similar(model, MODEL_B, COMPANIONS_B, [0.0, 0.0, 1.0]) == ["a-1"]


# Dimensions and unusable vectors


def test_wrong_dimension_on_write_is_the_typed_error(loaded):
    """Check that a write of another length raises the typed error."""
    model, ids = loaded
    store_a(model, ids["a-1"], [1.0, 0.0])
    with pytest.raises(search.VectorDimensionMismatch) as caught:
        store_a(model, ids["b-1"], [1.0, 0.0, 0.0])
    assert (caught.value.expected, caught.value.actual) == (2, 3)
    assert model.count_embeddings() == 1


def test_wrong_dimension_on_query_is_the_typed_error(loaded):
    """Check that a query of another length raises the typed error."""
    model, ids = loaded
    store_a(model, ids["a-1"], [1.0, 0.0])
    with pytest.raises(search.VectorDimensionMismatch) as caught:
        model.search_similar(MODEL_A, COMPANIONS_A, [1.0], 10)
    assert (caught.value.expected, caught.value.actual) == (2, 1)


def test_wrong_size_of_a_stored_blob_is_the_typed_error(loaded):
    """Check that a blob whose size is not dimension x 4 is never skipped."""
    model, ids = loaded
    store_a(model, ids["a-1"], [1.0, 0.0])
    with model.db:
        model.db.execute(
            "INSERT INTO record_embedding (agenda_item_id, model_sha256,"
            " companions_sha256, dimension, vector) VALUES (?, ?, ?, 2, ?)",
            (ids["b-1"], MODEL_A, COMPANIONS_A, search.to_bytes([1.0])),
        )
    with pytest.raises(search.VectorDimensionMismatch) as caught:
        model.search_similar(MODEL_A, COMPANIONS_A, [1.0, 0.0], 10)
    assert (caught.value.expected, caught.value.actual) == (8, 4)


@pytest.mark.parametrize(
    "vector", [[], [0.0, 0.0], [float("nan"), 1.0], [float("inf"), 1.0]]
)
def test_unusable_vector_is_refused(loaded, vector):
    """Check that an empty, zero or non-finite vector is refused."""
    model, ids = loaded
    with pytest.raises(ValueError, match="unusable"):
        store_a(model, ids["a-1"], vector)
    store_a(model, ids["a-1"], [1.0, 0.0])
    with pytest.raises(ValueError, match="unusable"):
        model.search_similar(MODEL_A, COMPANIONS_A, vector, 10)


# Lifetime


def test_vector_goes_with_its_item(loaded):
    """Check that deleting an item deletes its embeddings of every pair."""
    model, ids = loaded
    store_a(model, ids["a-1"], [1.0, 0.0])
    model.store_embedding(ids["a-1"], MODEL_B, COMPANIONS_B, [1.0])
    with model.db:
        model.db.execute("DELETE FROM agenda_item WHERE id = ?", (ids["a-1"],))
    assert model.count_embeddings() == 0
    assert similar(model, MODEL_A, COMPANIONS_A, [1.0, 0.0]) == []
    assert "a-1" not in found(model, "harbor")
    model.check_index()


def test_vector_goes_with_its_artifact(loaded):
    """Check that deleting an artifact cascades to its item and embedding."""
    model, ids = loaded
    store_a(model, ids["a-1"], [1.0, 0.0])
    store_a(model, ids["b-1"], [0.0, 1.0])
    with model.db:
        model.db.execute("DELETE FROM source_artifact WHERE source_id = 'a-1'")
    assert model.count_embeddings() == 1
    assert similar(model, MODEL_A, COMPANIONS_A, [1.0, 0.0]) == ["b-1"]
    assert "a-1" not in found(model, "harbor")
    model.check_index()


def test_delete_all_leaves_vectors_and_index_empty(loaded):
    """Check delete-all, then that a new record is found alone."""
    model, ids = loaded
    store_a(model, ids["a-1"], [1.0, 0.0])
    model.delete_all()
    model.check_index()
    assert model.count_embeddings() == 0
    assert found(model, "harbor") == []
    assert similar(model, MODEL_A, COMPANIONS_A, [1.0, 0.0]) == []
    model.store_record(record("new", title="Harbor again"))
    assert found(model, "harbor") == ["new"]
    model.check_index()


# Ranking


def test_similar_records_are_ranked_with_ties_by_item_id(loaded):
    """Check the order by similarity, with equal scores in item id order."""
    model, ids = loaded
    store_a(model, ids["a-1"], [0.0, 1.0])
    store_a(model, ids["g-1"], [2.0, 0.0])
    store_a(model, ids["b-1"], [1.0, 0.0])
    results = model.search_similar(MODEL_A, COMPANIONS_A, [1.0, 0.0], 10)
    assert [r["source_id"] for r in results] == ["b-1", "g-1", "a-1"]
    assert results[0]["similarity"] == pytest.approx(1.0)
    assert results[1]["similarity"] == pytest.approx(1.0)
    assert results[2]["similarity"] == pytest.approx(0.0)
    assert len(similar(model, MODEL_A, COMPANIONS_A, [1.0, 0.0], 2)) == 2
    assert similar(model, MODEL_A, COMPANIONS_A, [1.0, 0.0], 0) == []


# Word search


def test_word_is_found_among_1000_records(model):
    """Check that one word among 1,000 records gives one record (no timing)."""
    for number in range(1000):
        title = "zebra crossing" if number == 637 else f"item {number}"
        model.store_record(record(f"r{number}", title=title))
    assert found(model, "zebra") == ["r637"]


def test_no_match_is_empty(loaded):
    """Check that a word no record holds gives an empty list."""
    model, _ = loaded
    assert found(model, "nosuchword") == []
    assert found(model, ' "* - ') == []


def test_operators_are_words(model):
    """Check that search operators in the query are treated as words."""
    model.store_record(record("both", title="harbor OR library"))
    model.store_record(record("one", title="harbor"))
    assert found(model, "harbor OR library") == ["both"]
    assert found(model, 'harbor" OR "x') == []
    assert found(model, "harbor -library") == ["both"]


def test_every_word_must_match(loaded):
    """Check that two words narrow the result."""
    model, _ = loaded
    assert found(model, "harbor wall") == ["a-1"]


def test_record_without_title_and_text_is_not_returned(model):
    """Check records with no item, or an item with only an identifier."""
    model.store_record(record("harbor"))
    item = model.store_record(record("other", item_identifier="harbor"))
    assert found(model, "harbor") == []
    with pytest.raises(ValueError, match="no searchable item"):
        store_a(model, item, [1.0, 0.0])


# The full-text table follows every write


def test_insert_is_reflected(loaded):
    """Check that a record stored after the index exists is found."""
    model, _ = loaded
    model.store_record(record("late", title="Footbridge"))
    assert found(model, "footbridge") == ["late"]
    model.check_index()


def test_update_is_reflected(loaded):
    """Check that an update changes what the index finds."""
    model, ids = loaded
    with model.db:
        model.db.execute(
            "UPDATE agenda_item SET title = 'Quay repairs', text = NULL WHERE id = ?",
            (ids["a-1"],),
        )
    assert found(model, "quay") == ["a-1"]
    assert "a-1" not in found(model, "harbor")
    model.check_index()


def test_cascade_from_the_jurisdiction_is_reflected(loaded):
    """Check that deleting a jurisdiction removes its items from the index."""
    model, _ = loaded
    with model.db:
        model.db.execute("DELETE FROM jurisdiction WHERE name = 'Sample Town'")
    assert found(model, "harbor") == ["a-1", "n-1", "u-1"]
    model.check_index()


# Refresh state


def expected_refresh(source_key):
    """Return the refresh state the fixtures give a source."""
    return {"source_key": source_key, **FIXTURES["sources"][source_key]}


def test_each_result_has_its_own_sources_refresh_state(loaded):
    """Check lastSuccessAt, never, suspect and unknown, with no mixing."""
    model, _ = loaded
    by_id = {r["source_id"]: r for r in model.search_text("harbor", 100)}
    assert by_id["a-1"]["refresh"] == expected_refresh("alpha-example")
    assert by_id["b-1"]["refresh"] == expected_refresh("beta-example")
    assert by_id["a-1"]["refresh"] != by_id["b-1"]["refresh"]
    assert by_id["b-1"]["refresh"]["suspect_empty_since"] is not None
    assert by_id["g-1"]["refresh"]["last_success_at"] is None
    assert by_id["n-1"]["refresh"] is None
    assert by_id["u-1"]["refresh"] is None


def test_both_searches_give_the_same_event_id_and_state(loaded):
    """Check the event id through the word and the vector search."""
    model, ids = loaded
    for item in ids.values():
        store_a(model, item, [1.0, 1.0])
    words = {r["source_id"]: r for r in model.search_text("harbor", 100)}
    vectors = {
        r["source_id"]: r
        for r in model.search_similar(MODEL_A, COMPANIONS_A, [1.0, 1.0], 100)
    }
    stored = {r["source_id"]: r["fetch_event_id"] for r in FIXTURES["records"]}
    for source_id, event_id in stored.items():
        assert words[source_id]["fetch_event_id"] == event_id
        assert vectors[source_id]["fetch_event_id"] == event_id
        assert words[source_id]["refresh"] == vectors[source_id]["refresh"]


def test_two_versions_are_both_returned(model):
    """Check that a changed hash gives two results until L338."""
    first = record("v", title="Harbor plan", content_hash="old")
    second = record(
        "v",
        title="Harbor plan",
        content_hash="new",
        retrieved_at="2026-02-02T00:00:00Z",
    )
    model.store_record(first)
    model.store_record(second)
    results = model.search_text("harbor", 10)
    assert [r["content_hash"] for r in results] == ["old", "new"]
    assert results[0]["retrieved_at"] != results[1]["retrieved_at"]
