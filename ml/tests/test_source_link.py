"""Tests for ml/corpus/source_link.py: synthetic ids, no network."""

from __future__ import annotations

import pytest

from ml.corpus import source_link

TEST_PATTERN = "https://example.invalid/{client}/{matter_id}/{matter_guid}"
GUID = "0123abcd-4567-89ef-0123-456789abcdef"
SPEC_CLIENTS = [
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
]


def build(client="madison", matter_id=1001, matter_guid=GUID, pattern=TEST_PATTERN):
    """Return a link built with the synthetic test pattern."""
    return source_link.source_link(client, matter_id, matter_guid, pattern=pattern)


def test_the_known_clients_are_the_eleven_of_the_copy():
    """Check that no client is dropped or added without this list changing."""
    assert source_link.KNOWN_CLIENTS == frozenset(SPEC_CLIENTS)


@pytest.mark.parametrize("client", SPEC_CLIENTS)
def test_each_client_gets_its_own_link(client):
    """Check the happy path for every client: each field lands in its place."""
    assert build(client) == f"https://example.invalid/{client}/1001/{GUID}"


@pytest.mark.parametrize(
    "matter_id, message",
    [
        (None, "MatterId is missing"),
        ("", "MatterId is missing"),
        ("1001", "MatterId is not a positive integer"),
        (True, "MatterId is not a positive integer"),
        (0, "MatterId is not a positive integer"),
        (-5, "MatterId is not a positive integer"),
        (1.5, "MatterId is not a positive integer"),
    ],
)
def test_a_missing_or_bad_matter_id_is_refused(matter_id, message):
    """Check that a MatterId that is absent or not a positive int is refused."""
    with pytest.raises(source_link.SourceLinkError) as caught:
        build(matter_id=matter_id)
    assert str(caught.value) == message


@pytest.mark.parametrize(
    "matter_guid, message",
    [
        (None, "MatterGuid is missing"),
        ("", "MatterGuid is missing"),
        ("not-a-guid", "MatterGuid is not a 36-character GUID"),
        (GUID[:-1], "MatterGuid is not a 36-character GUID"),
    ],
)
def test_a_missing_or_bad_matter_guid_is_refused(matter_guid, message):
    """Check that a MatterGuid that is absent or not a GUID is refused."""
    with pytest.raises(source_link.SourceLinkError) as caught:
        build(matter_guid=matter_guid)
    assert str(caught.value) == message


@pytest.mark.parametrize("client", [None, "", "springfield", "Madison", " madison"])
def test_an_unknown_client_is_refused(client):
    """Check that only an exact known client name is accepted."""
    with pytest.raises(source_link.SourceLinkError) as caught:
        build(client=client)
    assert str(caught.value) == "unknown client"


@pytest.mark.parametrize(
    "field, value",
    [
        ("matter_guid", GUID[:-1] + "/"),
        ("matter_guid", GUID[:-1] + "?"),
        ("matter_guid", GUID[:-1] + "&"),
        ("matter_guid", GUID[:-1] + "#"),
        ("matter_guid", GUID[:-1] + "%"),
        ("matter_guid", GUID[:-1] + " "),
        ("matter_guid", "{client}"),
        ("client", "madison/seattle"),
        ("client", "madison?x=1"),
    ],
)
def test_a_value_that_needs_escaping_is_refused_not_escaped(field, value):
    """Check that a URL-special value is refused and kept out of the error."""
    with pytest.raises(source_link.SourceLinkError) as caught:
        build(**{field: value})
    assert value not in str(caught.value)


def test_accepted_values_pass_through_unchanged():
    """Check that quote leaves an accepted value as it is, upper-case hex included."""
    upper = GUID.upper()
    assert build("seattle", 7, upper) == f"https://example.invalid/seattle/7/{upper}"


def test_the_pattern_gives_the_records_api_address():
    """Check the constant builds the address that the connector requests."""
    link = source_link.source_link("madison", 1001, GUID)
    assert link == "https://webapi.legistar.com/v1/madison/matters/1001"


def test_no_link_is_built_without_a_pattern(monkeypatch):
    """Check a constant of None is refused, and not replaced by a guess."""
    monkeypatch.setattr(source_link, "SOURCE_LINK_PATTERN", None)
    with pytest.raises(source_link.PatternPendingError):
        source_link.source_link("madison", 1001, GUID)


@pytest.mark.parametrize(
    "pattern",
    [
        "https://example.invalid/{title}",
        "https://example.invalid/{}",
        "https://example.invalid/{client!r}/{matter_id}",
        "ftp://example.invalid/{matter_id}",
        "https://example.invalid/{client",
        "https://example.invalid/{client}",
    ],
)
def test_a_bad_pattern_is_refused(pattern):
    """Check that a pattern with another field, no id, or no http(s) is refused."""
    with pytest.raises(source_link.SourceLinkError) as caught:
        build(pattern=pattern)
    assert not isinstance(caught.value, source_link.PatternPendingError)
