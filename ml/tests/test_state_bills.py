"""Tests of the state bill reader, on made-up rows only."""

import csv
import hashlib
import io
import json
import re
import zipfile

import pytest

from ml.corpus import build_corpus, state_bills

HEADER = (
    "id",
    "identifier",
    "title",
    "classification",
    "subject",
    "session_identifier",
    "jurisdiction",
    "organization_classification",
)
LINK_HEADER = ("id", "bill_id", "note", "url")
VERSION_HEADER = ("id", "note", "bill_id")
TEXT_HEADER = ("id", "media_type", "url", "version_id")


def bill(number, title="A made-up title", **changes):
    """Return one made-up row with the eight columns."""
    row = {
        "id": f"ocd-bill/made-up-{number}",
        "identifier": f"AB {number}",
        "title": title,
        "classification": "['bill']",
        "subject": "[]",
        "session_identifier": "2023",
        "jurisdiction": "Example State",
        "organization_classification": "lower",
    }
    return {**row, **changes}


def link(number, url):
    """Return one made-up row of the links CSV."""
    return {"id": "x", "bill_id": f"ocd-bill/made-up-{number}", "note": "", "url": url}


def content(*rows, header=HEADER):
    """Return the rows as the bytes of a CSV."""
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, header, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode("utf-8")


def version(name, number):
    """Return one made-up row of the versions CSV."""
    return {"id": name, "note": "Madeupword", "bill_id": f"ocd-bill/made-up-{number}"}


def text(name, url):
    """Return one made-up row of the CSV with the links to a text."""
    return {"id": "x", "media_type": "", "url": url, "version_id": name}


def zipped(members):
    """Return the bytes of a zip with these members."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return out.getvalue()


# Fails on: another title rule than the corpus has, or a column kept that isn't used.
def test_a_bill_has_the_five_fields_and_the_corpus_title_rule():
    """Check one row with whitespace that has to be cleaned."""
    row = bill(1, "  A\u00a0 made-up\n title ")
    bills, counts, others = state_bills.read_bills(content(row))
    assert bills == {
        "ocd-bill/made-up-1": {
            "id": "ocd-bill/made-up-1",
            "identifier": "AB 1",
            "title": "A made-up title",
            "session_identifier": "2023",
            "jurisdiction": "Example State",
        }
    }
    assert counts["titles_changed"] == 1
    assert others == ["classification", "subject", "organization_classification"]
    assert state_bills.build_corpus.clean_title is build_corpus.clean_title


# Fails on: a blank title kept as text, or not counted.
def test_a_missing_title_is_counted():
    """Check an empty title and one of whitespace only."""
    data = content(bill(1, ""), bill(2, " \u00a0 "), bill(3))
    bills, counts, _ = state_bills.read_bills(data)
    assert [row["title"] for row in bills.values()] == [None, None, "A made-up title"]
    assert counts["missing_title"] == 2
    assert counts["titles_changed"] == 0


# Fails on: a repeated bill that is not counted, or that replaces the first one.
def test_repeated_bills_are_counted():
    """Check one id given twice, and one bill number under two ids."""
    data = content(bill(1, "First"), bill(1, "Second"), bill(2, identifier="AB 1"))
    bills, counts, _ = state_bills.read_bills(data)
    assert (counts["rows"], counts["bills"]) == (3, 2)
    assert (counts["repeated_id"], counts["repeated_identifier"]) == (1, 1)
    assert bills["ocd-bill/made-up-1"]["title"] == "First"


# Fails on: two bills without a number counted as one number under two ids.
def test_blank_bill_numbers_are_not_repeats():
    """Check two empty bill numbers and two of whitespace only."""
    blanks = ["", "", " ", " "]
    data = content(*(bill(n, identifier=blank) for n, blank in enumerate(blanks)))
    counts = state_bills.read_bills(data)[1]
    assert (counts["bills"], counts["repeated_identifier"]) == (4, 0)


# Fails on: a listed sign of a wrong encoding that is missed, or a correct accent
# counted.
@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("made \ufffd up", 1),
        ("caf\u00c3\u00a9", 1),
        ("it\u00e2\u20ac\u2122s", 1),
        ("it\u0092s", 1),
        ("\u00c2\u00a7 5", 1),
        ("\u00c3\u2030cole", 1),
        ("caf\u00e9 \u2013 it\u2019s \u00c3", 0),
    ],
)
def test_signs_of_a_wrong_encoding_are_counted(title, expected):
    """Check six damaged titles and a correct one."""
    counts = state_bills.read_bills(content(bill(1, title)))[1]
    assert counts["suspect_text"] == expected


# Fails on: a link for the wrong bill, or a bill without a link that is not counted.
def test_links_join_their_bills():
    """Check one bill with two links, one with none, and two rows that do not fit."""
    bills = state_bills.read_bills(content(bill(1), bill(2), bill(3)))[0]
    rows = [
        link(1, "https://example.org/b"),
        link(1, "https://example.org/a"),
        link(2, "http://example.org/c"),
        link(3, "not an address"),
        link(4, "https://example.org/d"),
    ]
    data = content(*rows, header=LINK_HEADER)
    links, counts, others = state_bills.read_links(data, bills)
    assert links == {
        "ocd-bill/made-up-1": "https://example.org/a",
        "ocd-bill/made-up-2": "http://example.org/c",
    }
    assert counts == {
        "rows": 5,
        "unknown_bill": 1,
        "no_web_address": 1,
        "bills_without_link": 1,
        "bills_with_several_links": 1,
    }
    assert others == ["id", "note"]


# Fails on: a service address taken although the bill has a page.
def test_a_service_address_is_the_last_choice():
    """Check a bill with two services and a page, and one with the services only."""
    bills = state_bills.read_bills(content(bill(1), bill(2)))[0]
    first, second = "http://example.org/A.svc?wsdl", "http://example.org/M.svc?wsdl"
    page = "https://example.org/bill/1"
    rows = [link(1, url) for url in (second, page, first)]
    rows += [link(2, url) for url in (second, first)]
    links = state_bills.read_links(content(*rows, header=LINK_HEADER), bills)[0]
    assert links == {"ocd-bill/made-up-1": page, "ocd-bill/made-up-2": first}


# Fails on: a number or a value of a query that stays in the form.
@pytest.mark.parametrize(
    ("url", "form"),
    [
        ("https://example.org/2023/bill/sb12", "https://example.org/N/bill/sbN"),
        ("http://example.org/b?Sess=8R&Bill=HB1", "http://example.org/b?Sess=&Bill="),
        ("http://example.org/Service.svc?wsdl", "http://example.org/Service.svc?wsdl"),
        ("https://example.org/#/bill/12", "https://example.org/#/bill/N"),
    ],
)
def test_an_address_form_has_no_number(url, form):
    """Check a path, a query with values, one without, and a fragment."""
    assert state_bills.address_form(url) == form


# Fails on: a wrong count of a form, or an address of one bill that is named.
def test_the_address_forms_are_counted():
    """Check a shared address, a page for each bill, and rows that do not count."""
    bills = state_bills.read_bills(content(bill(1), bill(2), bill(3)))[0]
    service = "http://example.org/Service.svc?wsdl"
    rows = [link(number, service) for number in (1, 2, 3)]
    rows += [
        link(1, "https://example.org/bill/11"),
        link(2, "https://example.org/bill/12"),
        link(3, "https://example.org/madeupword"),
        link(3, "not an address"),
        link(4, "https://example.org/bill/14"),
    ]
    found = state_bills.address_forms(content(*rows, header=LINK_HEADER), bills)
    assert found == {
        "named": [
            {"form": service, "bills": 3, "addresses": 1},
            {"form": "https://example.org/bill/N", "bills": 2, "addresses": 2},
        ],
        "not_named": 1,
    }


# Fails on: an eleventh form that is named, or one that is lost.
def test_ten_address_forms_are_named():
    """Check twelve forms that two bills have."""
    bills = state_bills.read_bills(content(bill(1), bill(2)))[0]
    rows = [
        link(number, f"https://example.org/{letter}/{number}")
        for letter in "abcdefghijkl"
        for number in (1, 2)
    ]
    found = state_bills.address_forms(content(*rows, header=LINK_HEADER), bills)
    assert (len(found["named"]), found["not_named"]) == (10, 2)


# Fails on: a form named that fewer than one in a hundred of the session's bills have.
def test_a_form_of_few_bills_is_not_named():
    """Check two bills in 201, and in 200, that share an address with a made-up word."""
    bills = state_bills.read_bills(content(*(bill(n) for n in range(201))))[0]
    rows = [link(number, "https://example.org/madeupword") for number in (1, 2)]
    data = content(*rows, header=LINK_HEADER)
    found = state_bills.address_forms(data, bills)
    assert found == {"named": [], "not_named": 1}
    assert "madeupword" not in json.dumps(found)
    del bills["ocd-bill/made-up-0"]
    assert len(state_bills.address_forms(data, bills)["named"]) == 1


# Fails on: a bill counted for each version, without a link, or from another file.
def test_bills_with_a_text_link_are_counted():
    """Check a bill with two versions, one with no web address, and unknown ids."""
    bills = state_bills.read_bills(content(bill(1), bill(2), bill(3)))[0]
    versions = [version("v1", 1), version("v2", 1), version("v3", 2), version("v4", 4)]
    texts = [
        text("v1", "https://example.org/1"),
        text("v2", "https://example.org/2"),
        text("v3", "not an address"),
        text("v4", "https://example.org/4"),
        text("v5", "https://example.org/5"),
    ]
    data = zipped(
        {
            "a_bill_versions.csv": content(*versions, header=VERSION_HEADER),
            "a_bill_version_links.csv": content(*texts, header=TEXT_HEADER),
        }
    )
    assert state_bills.count_texts(data, bills) == {
        "bills_with_text_link": 1,
        "other_columns": {
            "_bill_versions.csv": ["note"],
            "_bill_version_links.csv": ["id", "media_type"],
        },
    }


# Fails on: a missing member or column that stops the other counts, or a value named.
@pytest.mark.parametrize(
    ("members", "message"),
    [
        ({"a_bills.csv": b""}, "0 members end in _bill_versions.csv"),
        (
            {"a_bill_versions.csv": content(header=("id", "bill", "Madeupword"))},
            "lacks ['bill_id'] or names a column twice; it has ['id', 'bill']",
        ),
    ],
    ids=["member", "column"],
)
def test_text_links_that_cannot_be_counted_say_why(members, message):
    """Check that the reason takes the place of the count."""
    found = state_bills.count_texts(zipped(members), {})
    assert list(found) == ["not_counted"]
    assert message in found["not_counted"]


# Fails on: a damaged or mixed file read as if it were whole, or a title in the message.
@pytest.mark.parametrize(
    ("data", "message"),
    [
        (content(), "0 values of jurisdiction"),
        (content(bill(1), bill(2, jurisdiction="Other")), "2 values of jurisdiction"),
        (
            content(bill(1), bill(2, session_identifier="2021")),
            "2 values of session_identifier",
        ),
        (content(bill(1, jurisdiction=" ")), "a blank jurisdiction"),
        (content(bill(1), bill(2, "Madeupword", id=" ")), "line 3: no id"),
        (content(bill(1), header=HEADER[1:]), "lacks ['id']"),
        (content(bill(1)) + b"Madeupword,two\r\n", "line 3: a ragged row"),
        (content(bill(1)) + b'"Madeupword', "not valid CSV"),
        (content(bill(1)) + b"\xe9", "not UTF-8"),
    ],
)
def test_a_damaged_csv_is_refused(data, message):
    """Check damaged files."""
    with pytest.raises(state_bills.BillsError, match=re.escape(message)) as refused:
        state_bills.read_bills(data)
    assert "Madeupword" not in str(refused.value)


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """Write one made-up zip and make it the only source; return a writer for it."""

    def write(*names, **fields):
        links = content(link(1, "https://example.org/a"), header=LINK_HEADER)
        path = tmp_path / "state.zip"
        with zipfile.ZipFile(path, "w") as archive:
            for name in names:
                if name.endswith("_bill_sources.csv"):
                    data = links
                elif name.endswith("_related_bills.csv"):
                    # No bills table: a command that reads it as one stops.
                    data = content(header=("id", "bill_id", "relation_type"))
                elif name.endswith("_bill_versions.csv"):
                    data = content(version("v1", 1), header=VERSION_HEADER)
                elif name.endswith("_bill_version_links.csv"):
                    row = text("v1", "https://example.org/text")
                    data = content(row, header=TEXT_HEADER)
                else:
                    data = content(bill(1, "Madeupword road"))
                archive.writestr(name, data)
            # Bytes that are no text: a command that reads this member as a table stops.
            archive.writestr("a_vote_people.csv", b"\xff\xfe\xff")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        source = state_bills.Source(
            "state.zip", digest, "Example State", "2023", **fields
        )
        monkeypatch.setattr(state_bills, "SOURCES", (source,))
        return str(tmp_path)

    return write


# Fails on: a title, an id or a link on the screen, or a member with names opened.
def test_the_command_prints_counts_only(folder, capsys):
    """Check the printed JSON."""
    path = folder(
        "a_bills.csv",
        "a_bill_sources.csv",
        "a_bill_versions.csv",
        "a_bill_version_links.csv",
    )
    assert state_bills.main(["check", "--folder", path]) == 0
    printed = capsys.readouterr().out
    (found,) = json.loads(printed)
    assert found["bills"]["bills"] == 1
    assert found["links"]["bills_without_link"] == 0
    assert found["source_addresses"] == {"named": [], "not_named": 1}
    assert found["text_links"]["bills_with_text_link"] == 1
    for word in ("Madeupword", "ocd-bill", "example.org"):
        assert word not in printed


# Fails on: a version member opened for the manifest, or a fifth member for the check.
def test_only_the_check_opens_the_versions(folder, monkeypatch):
    """Record the endings of the members that are read."""
    read, opened = state_bills.read_member, []

    def recorded(data, suffix):
        opened.append(suffix)
        return read(data, suffix)

    path = folder(
        "a_bills.csv",
        "a_bill_sources.csv",
        "a_bill_versions.csv",
        "a_bill_version_links.csv",
    )
    monkeypatch.setattr(state_bills, "read_member", recorded)
    state_bills.load(path, state_bills.SOURCES[0])
    assert opened == ["_bills.csv", "_bill_sources.csv"]
    assert state_bills.main(["check", "--folder", path]) == 0
    assert set(opened[2:]) == {
        "_bills.csv",
        "_bill_sources.csv",
        "_bill_versions.csv",
        "_bill_version_links.csv",
    }


# Fails on: a zip without one of the two members, or with two of a kind.
@pytest.mark.parametrize(
    ("names", "message"),
    [
        (["a_bill_sources.csv"], "0 members end in _bills.csv"),
        (["a_bills.csv"], "0 members end in _bill_sources.csv"),
        (["a_bills.csv", "b_bills.csv"], "2 members end in _bills.csv"),
    ],
)
def test_the_zip_needs_both_members_once(folder, capsys, names, message):
    """Check the exit code and the message, which names the zip."""
    assert state_bills.main(["check", "--folder", folder(*names)]) == 2
    assert f"state.zip: {message}" in capsys.readouterr().err


# Fails on: a stop on the two members that end in _bills.csv, or the related one read
# as the bills.
def test_a_source_can_name_the_ending_of_its_bills_member(folder, capsys):
    """Check a zip laid out as the Texas one is, with a related-bills member."""
    path = folder(
        "a_88_bills.csv",
        "a_88_bill_related_bills.csv",
        "a_88_bill_sources.csv",
        bills="_88_bills.csv",
    )
    assert state_bills.main(["check", "--folder", path]) == 0
    (found,) = json.loads(capsys.readouterr().out)
    assert found["bills"]["bills"] == 1
    assert found["links"]["bills_without_link"] == 0


# Fails on: Texas read by the ending that two of its members have, or another state
# by a narrower one.
def test_only_texas_names_another_ending():
    """Check the ending of the bills member in each source."""
    endings = {source.state: source.bills for source in state_bills.SOURCES}
    assert endings.pop("Texas") == "_88_bills.csv"
    assert list(endings.values()) == ["_bills.csv"] * 5


# Fails on: another file read under the right name, or one that isn't there or no zip.
def test_a_wrong_file_is_refused(folder, tmp_path, monkeypatch, capsys):
    """Check a changed zip, bytes that are no zip, and a missing file."""
    argv = ["check", "--folder", folder("a_bills.csv", "a_bill_sources.csv")]
    path = tmp_path / "state.zip"
    path.write_bytes(b"made up")
    assert state_bills.main(argv) == 3
    assert "sha256" in capsys.readouterr().err
    digest = hashlib.sha256(b"made up").hexdigest()
    source = state_bills.Source("state.zip", digest, "Example State", "2023")
    monkeypatch.setattr(state_bills, "SOURCES", (source,))
    assert state_bills.main(argv) == 2
    assert "BadZipFile" in capsys.readouterr().err
    path.unlink()
    assert state_bills.main(argv) == 2
    assert "FileNotFoundError" in capsys.readouterr().err


# Fails on: a file named twice, or a hash that was not copied whole.
def test_the_table_names_six_files():
    """Check the names, the states and the form of the hashes."""
    sources = state_bills.SOURCES
    assert len({source.name for source in sources}) == 6
    assert len({source.sha256 for source in sources}) == 6
    assert len({source.state for source in sources}) == 6
    assert all(re.fullmatch("[0-9a-f]{64}", source.sha256) for source in sources)
