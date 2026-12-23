"""Tests of the top list and the near list, on made-up records only."""

import json

import pytest

from ml.corpus import source_link
from ml.evaluation.relevance import interests, near_list, rank, top_list

NAMES = [name for name, _ in interests.as_pairs()]


def record(client, number, title):
    """Return one made-up corpus record."""
    return {
        "client": client,
        "id": f"{client}-{number}",
        "title": title,
        "MatterId": number,
        "MatterGuid": f"00000000-0000-0000-0000-{number:012d}",
        "MatterName": title,
    }


def write_corpus(path, *records):
    """Write the records as a corpus file and return its path as text."""
    path.write_text("".join(json.dumps(row) + "\n" for row in records), "utf-8")
    return str(path)


def read_lines(path):
    """Return the objects of a JSON-lines file."""
    return [json.loads(line) for line in path.read_text("utf-8").splitlines()]


def embed(text):
    """Return a vector that points away from the interests for the word 'far'."""
    return [0.0, 1.0] if "far" in text.split() else [1.0, 0.0]


def words(text):
    """Count the words of a text, and one token for the prompt."""
    return len(text.split()) + 1


@pytest.fixture
def model(monkeypatch):
    """Put a stand-in for the model; return the list of the texts it embedded."""
    embedded = []

    def stand_in(seed):
        def keep(text):
            embedded.append(text)
            return embed(text)

        return keep, {"sha256": "f" * 64}, (words, 1, 40)

    monkeypatch.setattr(rank, "load_baseline", stand_in)
    return embedded


# Fails on: the worst record first, or an order of equal scores left to chance.
def test_the_best_records_come_first_and_equal_ones_by_id():
    """Check the order and the cut for every interest."""
    titles = {"b-1": "near by", "a-1": "far away", "a-2": "near by"}
    rows = top_list.rank_records(titles, embed, keep=2)
    expected = [(name, i) for name in NAMES for i in ("a-2", "b-1")]
    assert [(row["interest_id"], row["source_id"]) for row in rows] == expected


# Fails on: a title in the list or on the screen, or a record without a title embedded.
def test_write_lists_ids_only(tmp_path, model, capsys):
    """Check the file, the printed counts, and that no title is shown."""
    corpus = write_corpus(
        tmp_path / "corpus.jsonl",
        record("seattle", 1, "Madeupword plan"),
        record("seattle", 2, None),
    )
    out = tmp_path / "top.jsonl"
    argv = ["write", "--corpus", corpus, "--seed", "1", "--out", str(out)]
    assert top_list.main(argv) == 0
    rows = read_lines(out)
    assert rows == [{"interest_id": n, "source_id": "seattle-1"} for n in NAMES]
    printed = capsys.readouterr().out
    assert "records without a title: 1" in printed
    assert "Madeupword" not in printed + out.read_text("utf-8")


# Fails on: a title over the limit embedded, cut or shown.
def test_write_stops_at_a_long_title(tmp_path, model, capsys):
    """Check that nothing is embedded or written."""
    title = "madeupword " * 40 + "end"
    corpus = write_corpus(tmp_path / "corpus.jsonl", record("seattle", 1, title))
    out = tmp_path / "top.jsonl"
    argv = ["write", "--corpus", corpus, "--seed", "1", "--out", str(out)]
    assert top_list.main(argv) == 1
    assert model == []
    assert not out.exists()
    message = capsys.readouterr().err
    assert "longer than 40 tokens" in message
    assert "madeupword" not in message


# Fails on: a check that needs a corpus or does not print the limit.
def test_check_prints_the_limit(model, capsys):
    """Check the first step of the run order."""
    assert top_list.main(["check", "--seed", "1"]) == 0
    printed = capsys.readouterr().out
    assert "max_tokens: 40" in printed
    assert "OK: a vector of 2 numbers" in printed


# Fails on: an interest left out, a wrong year, or a government that is misspelled.
def test_the_tables_of_the_rule_cover_the_interests():
    """Check HOME and YEARS against the interests and the known governments."""
    assert list(near_list.HOME) == NAMES
    assert set(near_list.HOME.values()) <= set(source_link.KNOWN_CLIENTS)
    timed = [row for row in interests.INTERESTS if "time" in row["names"]]
    assert list(near_list.YEARS) == [row["interest_id"] for row in timed]
    assert all(near_list.YEARS[row["interest_id"]] in row["text"] for row in timed)


def near(corpus, name, seed=1):
    """Return the ids that the rule finds for one interest."""
    interest = next(i for i in interests.INTERESTS if i["interest_id"] == name)
    titles = {row["id"]: row["title"] for row in corpus}
    clients = {row["id"]: row["client"] for row in corpus}
    rules = near_list.weak_labels.load_rules(near_list.weak_labels.DEFAULT_RULES)
    topics = {
        row["id"]: near_list.weak_labels.label_record(row, rules)["labels"]
        for row in corpus
    }
    return near_list.near_records(titles, clients, topics, interest, seed)


# Fails on: a record of the interest's own place, or of another topic, in the list.
def test_another_place_with_the_same_topic_is_near():
    """Check the rule on place, for the interest in housing in Austin."""
    corpus = [
        record("austintexas", 1, "Affordable housing plan"),
        record("seattle", 2, "Affordable housing plan"),
        record("seattle", 3, "Library hours"),
    ]
    assert near(corpus, "i01") == ["seattle-2"]


# Fails on: a title without a year, or with the right one, taken as another time.
def test_another_year_in_the_title_is_near():
    """Check the rule on time, for transit in Seattle in 2026."""
    corpus = [
        record("seattle", 1, "Transit plan 2024"),
        record("seattle", 2, "Transit plan 2026"),
        record("seattle", 3, "Transit plan 2024 to 2026"),
        record("seattle", 4, "Transit plan"),
        record("madison", 5, "Transit plan"),
    ]
    assert near(corpus, "i06") == ["seattle-1", "madison-5"]


# Fails on: an order that follows the corpus or changes from run to run.
def test_the_seed_sets_the_order():
    """Check that the seed alone decides the order."""
    corpus = [record("seattle", n, "Affordable housing plan") for n in range(1, 21)]
    first = near(corpus, "i01")
    assert first == near(corpus[::-1], "i01")
    assert first != near(corpus, "i01", seed=2)
    assert len(first) == 20


# Fails on: a title in the list or on the screen.
def test_the_near_list_holds_ids_only(tmp_path, capsys):
    """Check the command on one record."""
    corpus = write_corpus(
        tmp_path / "corpus.jsonl", record("madison", 1, "Madeupword housing plan")
    )
    out = tmp_path / "near.jsonl"
    argv = ["--corpus", corpus, "--seed", "41", "--out", str(out)]
    assert near_list.main(argv) == 0
    expected = [{"interest_id": n, "source_id": "madison-1"} for n in ("i01", "i02")]
    assert read_lines(out) == expected
    printed = capsys.readouterr().out
    assert "i01: 1 records" in printed
    assert "Madeupword" not in printed + out.read_text("utf-8")
