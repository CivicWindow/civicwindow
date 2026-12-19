"""The sample selection, on synthetic manifests only. No record."""

import csv
import hashlib
import json
import random
import socket
import sys
from collections import Counter

import pytest

from ml.corpus import select_sample as sel

# The hand-computed fixture of test 2: 11 clients, 440 rows, n = 300.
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


# Test 1, equal remainders. Fails on: floating point, or the 10/32 tie by count.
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


# Fails on: a header field missing, or a sha256 that is not the file's.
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


# The tests below cover --exclude-header.

# FIXTURE with one alpha and one lambda row left out: 438 rows, n = 300. The
# remainders are beta 402, each city 396, gamma 390, lambda 168, alpha 72, kappa 30
# and delta 24. They sum to 3066 = 7 * 438, so 7 seats are left over: beta, the
# five city clients and gamma.
EXPECTED_LEFT_OUT = {
    "alpha": 6,
    "beta": 22,
    "city-a": 9,
    "city-b": 9,
    "city-c": 9,
    "city-d": 9,
    "city-e": 9,
    "delta": 2,
    "gamma": 196,
    "kappa": 15,
    "lambda": 14,
}


def untitled_ids():
    """Return one alpha and one lambda id that a run without the option chooses."""
    picked = sel.select_sample(rows(FIXTURE), n=300, seed=115)
    assert (picked[0][0], picked[-1][0]) == ("alpha", "lambda")
    return [picked[0][1], picked[-1][1]]


def write_join_header(path, null_title, missing=()):
    """Write a synthetic join header with the given refused ids."""
    refused = {"missing_in_corpus": list(missing), "null_title": list(null_title)}
    path.write_text(json.dumps({"refused_ids": refused}), encoding="utf-8")


def run_excluding(tmp_path, name, null_title):
    """Run FIXTURE with the option into ``tmp_path / name``; return the folder."""
    manifest = tmp_path / f"{name}_manifest.csv"
    write_manifest(manifest, rows(FIXTURE))
    join_header = tmp_path / f"{name}_join_header.json"
    write_join_header(join_header, null_title)
    out = tmp_path / name
    argv = [*select_argv(manifest, out), "--exclude-header", str(join_header)]
    assert sel.main(argv) == 0
    return out


# Option test 1. Fails on: a listed id chosen, or the quotas taken before the ids
# are left out.
def test_the_listed_ids_are_never_chosen_and_the_quotas_still_sum_to_n(tmp_path):
    """Check the 438-row quotas by hand, and that neither listed id is chosen."""
    untitled = untitled_ids()
    out = run_excluding(tmp_path, "excluded", untitled)
    with open(out / "selection.csv", encoding="utf-8", newline="") as handle:
        picked = list(csv.DictReader(handle))
    assert not {row["id"] for row in picked} & set(untitled)
    assert len({row["id"] for row in picked}) == 300
    assert Counter(row["client"] for row in picked) == Counter(EXPECTED_LEFT_OUT)


# Option test 2. Fails on: any change to selection.csv when the option is absent.
def test_without_the_option_the_selection_is_byte_identical_to_before(tmp_path):
    """Check selection.csv against bytes built here from the rule, not the module."""
    lines = ["client,id\n"]
    for client in sorted(FIXTURE):
        ids = sorted(f"{client}-{number}" for number in range(FIXTURE[client]))
        random.Random(115).shuffle(ids)
        lines.extend(f"{client},{i}\n" for i in sorted(ids[: EXPECTED[client]]))
    out = run(tmp_path, "without", rows(FIXTURE))
    assert (out / "selection.csv").read_bytes() == "".join(lines).encode("utf-8")


# Option test 3. Fails on: anything in the selection not fixed by the inputs.
def test_two_runs_with_the_option_give_the_same_selection(tmp_path):
    """Check that the order of the listed ids and a second run change nothing."""
    untitled = untitled_ids()
    first = run_excluding(tmp_path, "first", untitled)
    second = run_excluding(tmp_path, "second", untitled)
    turned = run_excluding(tmp_path, "turned", untitled[::-1])
    one = (first / "selection.csv").read_bytes()
    assert one == (second / "selection.csv").read_bytes()
    assert one == (turned / "selection.csv").read_bytes()


# Option test 4. Fails on: a bad join header accepted, an id in the message, or a
# file written.
@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            '{"refused_ids": {"missing_in_corpus": [], "null_title": ["a-0", "z-9"]}}',
            "1 null_title ids are not in the manifest",
        ),
        (
            '{"refused_ids": {"missing_in_corpus": ["z-9"], "null_title": ["a-0"]}}',
            "the join header lists 1 missing_in_corpus ids",
        ),
        (
            '{"refused_ids": {"missing_in_corpus": [], "null_title": ["a-0", "a-0"]}}',
            "the join header lists a null_title id twice",
        ),
        (
            '{"refused_ids": {"null_title": ["a-0"]}}',
            "the join header has no list of missing_in_corpus ids",
        ),
        (
            '{"refused_ids": {"missing_in_corpus": [], "null_title": "a-0"}}',
            "the join header has no list of null_title ids",
        ),
        ('{"counts": {}}', "the join header has no refused_ids"),
        ("[]", "the join header has no refused_ids"),
        ("not json", "the join header is not valid JSON"),
        (None, "cannot read the join header (FileNotFoundError)"),
    ],
)
def test_a_bad_join_header_is_refused_with_nothing_written(
    tmp_path, capsys, text, message
):
    """Check that the command exits 1 with one line, no id and no output."""
    manifest = tmp_path / "manifest.csv"
    write_manifest(manifest, rows({"a": 3, "b": 3}))
    join_header = tmp_path / "join_header.json"
    if text is not None:
        join_header.write_text(text, encoding="utf-8")
    out = tmp_path / "out"
    argv = [*select_argv(manifest, out, n=2), "--exclude-header", str(join_header)]
    assert sel.main(argv) == 1
    assert not out.exists()
    assert capsys.readouterr().err == f"select_sample: {message}\n"


# Option test 4, repeats. Fails on: a repeated manifest id hidden by leaving it out.
def test_a_listed_id_that_is_twice_in_the_manifest_is_refused(tmp_path, capsys):
    """Check that leaving an id out does not hide that the manifest repeats it."""
    manifest = tmp_path / "manifest.csv"
    write_manifest(manifest, [*rows({"a": 3}), {"id": "a-0", "client": "b"}])
    join_header = tmp_path / "join_header.json"
    write_join_header(join_header, ["a-0"])
    out = tmp_path / "out"
    argv = [*select_argv(manifest, out, n=1), "--exclude-header", str(join_header)]
    assert sel.main(argv) == 2
    assert not out.exists()
    assert capsys.readouterr().err == "select_sample: duplicate id a-0\n"


# Option test 5. Fails on: a wrong hash or count, an id in the header, or another
# field changed.
def test_the_header_records_the_join_header_and_the_number_left_out(tmp_path):
    """Check the two added fields, and that the other fields are as without them."""
    untitled = untitled_ids()
    out = run_excluding(tmp_path, "noted", untitled)
    text = (out / "selection_header.json").read_text(encoding="utf-8")
    header = json.loads(text)
    join_header = (tmp_path / "noted_join_header.json").read_bytes()
    assert header.pop("join_header_sha256") == hashlib.sha256(join_header).hexdigest()
    assert header.pop("left_out") == 2
    assert not any(record_id in text for record_id in untitled)
    plain = run(tmp_path, "plain", rows(FIXTURE)) / "selection_header.json"
    before = json.loads(plain.read_text(encoding="utf-8"))
    selection = (out / "selection.csv").read_bytes()
    before["selection_sha256"] = hashlib.sha256(selection).hexdigest()
    assert header == before
