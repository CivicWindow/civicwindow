"""The sample selection of L115b, on synthetic manifests only. No record."""

import csv
import hashlib
import json
import random
import socket
import sys
from collections import Counter

import pytest

from ml.corpus import select_sample as sel

# The hand-computed fixture of L115b test 2: 11 clients, 440 rows, n = 300.
# alpha (10) and beta (32) both have remainder 360 (3000 % 440, 9600 % 440).
# The five city clients (13 each) have remainder 380, delta (3) has 20, and gamma
# (286), kappa (22) and lambda (22) have 0. The remainders sum to 2640 = 6 * 440,
# so 6 seats are left over: the five city clients, then alpha, which comes before
# beta by name.
FIXTURE = {
    "alpha": 10,
    "beta": 32,
    "city-a": 13,
    "city-b": 13,
    "city-c": 13,
    "city-d": 13,
    "city-e": 13,
    "delta": 3,
    "gamma": 286,
    "kappa": 22,
    "lambda": 22,
}
EXPECTED = {
    "alpha": 7,
    "beta": 21,
    "city-a": 9,
    "city-b": 9,
    "city-c": 9,
    "city-d": 9,
    "city-e": 9,
    "delta": 2,
    "gamma": 195,
    "kappa": 15,
    "lambda": 15,
}


def rows(counts, title=False):
    """Return synthetic manifest rows; the ids sort differently as text and number."""
    result = []
    for client, count in counts.items():
        for number in range(count):
            row = {"id": f"{client}-{number}", "client": client}
            if title:
                row["title"] = f"synthetic title {number}"
            result.append(row)
    return result


def write_manifest(path, manifest_rows):
    """Write the rows as a manifest CSV, with whatever columns the rows have."""
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(manifest_rows[0]))
        writer.writeheader()
        writer.writerows(manifest_rows)


def run(tmp_path, name, manifest_rows, seed=115, n=300):
    """Run the command into ``tmp_path / name``; return the output folder."""
    manifest = tmp_path / f"{name}_manifest.csv"
    write_manifest(manifest, manifest_rows)
    out = tmp_path / name
    argv = [
        "select",
        "--manifest", str(manifest),
        "--n", str(n),
        "--seed", str(seed),
        "--out", str(out),
    ]  # fmt: skip
    assert sel.main(argv) == 0
    return out


# Test 1. Fails on: quotas that miss n, or a quota above its client's count.
@pytest.mark.parametrize(
    ("counts", "n"),
    [
        ({"a": 1, "b": 1, "c": 1}, 2),
        ({"a": 5, "b": 7, "c": 11, "d": 13}, 20),
        ({"a": 100, "b": 1, "c": 1}, 3),
        ({"a": 4, "b": 9}, 13),
        ({"a": 4, "b": 9}, 0),
        (FIXTURE, 300),
    ],
)
def test_the_quotas_sum_to_exactly_n(counts, n):
    """Check that the quotas sum to n and none exceeds its client's count."""
    result = sel.quotas(counts, n)
    assert sum(result.values()) == n
    assert all(0 <= result[c] <= counts[c] for c in counts)


# Test 1, equal counts. Fails on: the tie not broken by client name.
def test_an_equal_count_tie_goes_by_client_name():
    """Check that equal counts with one seat left give it to the first name."""
    assert sel.quotas({"c": 10, "a": 10, "b": 10}, 10) == {"a": 4, "b": 3, "c": 3}


# Test 1, R-2. Fails on: floating point, or the 10/32 tie broken by count.
def test_different_counts_with_equal_remainders_tie_by_client_name():
    """Check the 10/32 tie at n=300, total=440 in integers, by client name."""
    assert sum(FIXTURE.values()) == 440
    assert (300 * 10) % 440 == (300 * 32) % 440 == 360
    result = sel.quotas(FIXTURE, 300)
    assert all(type(q) is int for q in result.values())
    assert (result["alpha"], result["beta"]) == (7, 21)
    swapped = dict(FIXTURE, alpha=32, beta=10)
    result = sel.quotas(swapped, 300)
    assert (result["alpha"], result["beta"]) == (22, 6)


# Test 2. Fails on: any quota off the hand-computed table.
def test_each_client_share_follows_the_rule():
    """Check the 11-client, 440-row fixture against the hand-computed quotas."""
    assert sel.quotas(FIXTURE, 300) == EXPECTED
    picked = sel.select_sample(rows(FIXTURE), n=300, seed=115)
    assert Counter(client for client, _ in picked) == Counter(EXPECTED)
    assert picked == sorted(picked)
    assert len(set(picked)) == 300


# Rules (a) and (c). Fails on: a numeric sort, or one generator shared by clients.
def test_each_client_is_shuffled_from_its_text_sorted_ids_by_its_own_generator():
    """Check each client's pick against a fresh Random(seed) on its sorted ids."""
    counts = {"x": 12, "y": 12}
    picked = sel.select_sample(rows(counts), n=12, seed=115)
    for client in counts:
        ids = sorted(f"{client}-{number}" for number in range(12))
        random.Random(115).shuffle(ids)
        expected = sorted(ids[:6])
        assert [i for c, i in picked if c == client] == expected


# Test 3. Fails on: anything in the selection that is not fixed by the seed.
def test_the_same_seed_gives_a_byte_identical_selection(tmp_path):
    """Check that two runs with seed 115 write byte-identical selection.csv."""
    first = run(tmp_path, "first", rows(FIXTURE))
    second = run(tmp_path, "second", rows(FIXTURE))
    one = (first / "selection.csv").read_bytes()
    assert one == (second / "selection.csv").read_bytes()
    assert one.startswith(b"client,id\n")
    assert one.count(b"\n") == 301


# N-2. Fails on: a header field missing, or a sha256 that is not the file's.
def test_the_header_records_the_rule_the_python_version_and_both_hashes(tmp_path):
    """Check selection_header.json: n, seed, rule, sys.version and both sha256s."""
    out = run(tmp_path, "header", rows(FIXTURE))
    header = json.loads((out / "selection_header.json").read_text(encoding="utf-8"))
    manifest = (tmp_path / "header_manifest.csv").read_bytes()
    selection = (out / "selection.csv").read_bytes()
    assert header == {
        "n": 300,
        "seed": 115,
        "rule": (
            "ids sorted ascending per client; integer largest remainder "
            "(quota=(n*c)//total, rem=(n*c)%total), ties by client name; "
            "random.Random(seed) per client"
        ),
        "python_version": sys.version,
        "manifest_sha256": hashlib.sha256(manifest).hexdigest(),
        "selection_sha256": hashlib.sha256(selection).hexdigest(),
    }


# Test 4. Fails on: the seed ignored.
def test_a_different_seed_gives_a_different_selection():
    """Check that seed 116 gives a different selection from seed 115."""
    first = sel.select_sample(rows(FIXTURE), n=300, seed=115)
    other = sel.select_sample(rows(FIXTURE), n=300, seed=116)
    assert first != other


# Test 5, rule (a). Fails on: the output depending on the manifest's row order.
def test_the_input_order_does_not_matter():
    """Check that shuffled manifest rows give the same selection."""
    ordered = rows(FIXTURE)
    shuffled = list(ordered)
    random.Random(7).shuffle(shuffled)
    assert shuffled != ordered
    first = sel.select_sample(ordered, n=300, seed=115)
    assert sel.select_sample(shuffled, n=300, seed=115) == first
    assert sel.select_sample(list(reversed(ordered)), n=300, seed=115) == first


class Watched(dict):
    """A manifest row that records every key read from it."""

    def __init__(self, row, seen):
        """Keep the row and the shared set of keys read."""
        super().__init__(row)
        self.seen = seen

    def __getitem__(self, key):
        """Record the key, then return its value."""
        self.seen.add(key)
        return super().__getitem__(key)


# Test 6. Fails on: a title read, or the output changed by a title column.
def test_no_title_is_read(tmp_path):
    """Check that only id and client are read, and a title column changes nothing."""
    plain = rows(FIXTURE)
    assert "title" not in plain[0]
    seen = set()
    titled = [Watched(row, seen) for row in rows(FIXTURE, title=True)]
    first = sel.select_sample(plain, n=300, seed=115)
    assert sel.select_sample(titled, n=300, seed=115) == first
    assert seen == {"id", "client"}
    without = run(tmp_path, "plain", plain) / "selection.csv"
    with_title = run(tmp_path, "titled", rows(FIXTURE, title=True)) / "selection.csv"
    assert without.read_bytes() == with_title.read_bytes()


# Test 7. Fails on: n above the total accepted, or padded.
def test_n_greater_than_the_total_raises():
    """Check that n greater than the number of rows raises ValueError."""
    with pytest.raises(ValueError, match="greater than the total"):
        sel.select_sample(rows({"a": 2, "b": 3}), n=6, seed=115)


# Test 7, command. Fails on: a partial output left when n is above the total.
def test_the_command_refuses_n_above_the_total_and_writes_nothing(tmp_path, capsys):
    """Check that the command exits 1, names the cause and writes no file."""
    manifest = tmp_path / "small.csv"
    write_manifest(manifest, rows({"a": 2}))
    out = tmp_path / "out"
    argv = ["select", "--manifest", str(manifest), "--n", "3", "--out", str(out)]
    assert sel.main(argv) == 1
    assert not out.exists()
    assert "greater than the total" in capsys.readouterr().err


# Test 8. Fails on: any network connection during a run.
def test_no_network(tmp_path, monkeypatch):
    """Check that a full run makes no network connection."""

    def refuse(*args, **kwargs):
        """Fail the test on any connection."""
        raise AssertionError("network connection attempted")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    out = run(tmp_path, "offline", rows(FIXTURE))
    assert (out / "selection.csv").exists()


# The tests above are unchanged.


def select_argv(manifest, out, n=300):
    """Return the command line for one run."""
    return ["select", "--manifest", str(manifest), "--n", str(n), "--out", str(out)]


# Fails on: a manifest with a UTF-8 BOM refused as "no column id".
def test_a_manifest_with_a_utf8_bom_is_accepted(tmp_path):
    """Check that a BOM manifest gives the same selection as one without."""
    plain = run(tmp_path, "plain", rows(FIXTURE)) / "selection.csv"
    manifest = tmp_path / "bom_manifest.csv"
    with open(manifest, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["id", "client"])
        writer.writeheader()
        writer.writerows(rows(FIXTURE))
    assert manifest.read_bytes().startswith(b"\xef\xbb\xbfid,client")
    out = tmp_path / "bom"
    assert sel.main(select_argv(manifest, out)) == 0
    assert (out / "selection.csv").read_bytes() == plain.read_bytes()


# Fails on: a repeated id picked twice, or a title in the message.
def test_a_duplicate_id_exits_2_naming_the_id_only(tmp_path, capsys):
    """Check that a repeated id exits 2, names only the id and writes nothing."""
    manifest_rows = rows({"a": 3, "b": 3}, title=True)
    manifest_rows.append(dict(manifest_rows[1], title="synthetic repeated title"))
    manifest = tmp_path / "dup.csv"
    write_manifest(manifest, manifest_rows)
    out = tmp_path / "out"
    assert sel.main(select_argv(manifest, out, n=2)) == 2
    assert not out.exists()
    err = capsys.readouterr().err
    assert err == "select_sample: duplicate id a-1\n"
    with pytest.raises(sel.DuplicateIdError, match="a-1"):
        sel.select_sample(manifest_rows, n=2, seed=115)


# Fails on: a repeated id across clients let through.
def test_the_same_id_under_two_clients_is_refused():
    """Check that an id repeated under another client is refused as well."""
    manifest_rows = [*rows({"a": 2}), {"id": "a-0", "client": "b"}]
    with pytest.raises(sel.DuplicateIdError, match="a-0"):
        sel.select_sample(manifest_rows, n=1, seed=115)


# Fails on: a traceback, or more than one line, for a missing manifest.
def test_a_missing_manifest_exits_1_with_one_line(tmp_path, capsys):
    """Check that a missing manifest exits 1 with a one-line message."""
    out = tmp_path / "out"
    assert sel.main(select_argv(tmp_path / "absent.csv", out)) == 1
    assert not out.exists()
    err = capsys.readouterr().err
    assert err == "select_sample: cannot read the manifest (FileNotFoundError)\n"
