"""Contract test of the classifier and matcher results (issue #31).

It reads the committed example files and asserts, for each invalid one, the
named reason and the path. Generated cases change one value of a valid file.
"""

import copy
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "schemas" / "ml_result"
EXAMPLES = FOLDER / "examples"
LABELS = frozenset(("topic_a", "topic_b", "topic_c"))

_spec = importlib.util.spec_from_file_location(
    "check_ml_result", FOLDER / "check_ml_result.py"
)
checker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checker)

VALID = (
    "classifier_valid_mixed",
    "classifier_valid_at_threshold",
    "classifier_valid_no_topic",
    "classifier_valid_model_missing",
    "classifier_valid_model_load_failed",
    "classifier_valid_inference_failed",
    "matcher_valid_five_ranked",
    "matcher_valid_with_threshold",
    "matcher_valid_empty",
    "matcher_valid_hash_mismatch",
    "matcher_valid_score_bounds",
    "matcher_valid_index_failed",
)

INVALID = {
    "classifier_invalid_missing_model_sha256": ("missing_required", "#/model/sha256"),
    "classifier_invalid_missing_model_name": ("missing_required", "#/model/name"),
    "classifier_invalid_confidence_above_one": (
        "out_of_range",
        "#/labels/0/confidence",
    ),
    "classifier_invalid_confidence_text": ("wrong_type", "#/labels/0/confidence"),
    "classifier_invalid_confidence_nan": ("not_json", "#"),
    "classifier_invalid_uncertain_wrong": (
        "uncertain_mismatch",
        "#/labels/1/uncertain",
    ),
    "classifier_invalid_at_threshold_uncertain": (
        "uncertain_mismatch",
        "#/labels/0/uncertain",
    ),
    "classifier_invalid_label_with_pipe": ("pattern_mismatch", "#/labels/0/label_id"),
    "classifier_invalid_unknown_field": ("unknown_field", "#/text"),
    "classifier_invalid_labels_on_failure": ("list_on_failure", "#/labels"),
    "classifier_invalid_order": ("order_wrong", "#/labels/1"),
    "classifier_invalid_just_below_threshold": (
        "uncertain_mismatch",
        "#/labels/0/uncertain",
    ),
    "classifier_invalid_blank_model_name": ("pattern_mismatch", "#/model/name"),
    "classifier_invalid_model_name_pattern": ("pattern_mismatch", "#/model/name"),
    "classifier_invalid_duplicate_name": ("duplicate_name", "#"),
    "classifier_invalid_model_on_load_failed": ("model_on_failure", "#/model"),
    "classifier_invalid_index_failed": ("not_in_enum", "#/status"),
    "classifier_invalid_label_repeated": ("label_repeated", "#/labels/1/label_id"),
    "matcher_invalid_missing_score": ("missing_required", "#/matches/0/score"),
    "matcher_invalid_score_out_of_range": ("out_of_range", "#/matches/0/score"),
    "matcher_invalid_rank_from_zero": ("rank_wrong", "#/matches/0/rank"),
    "matcher_invalid_rank_repeated": ("rank_wrong", "#/matches/2/rank"),
    "matcher_invalid_order": ("order_wrong", "#/matches/1"),
    "matcher_invalid_tie_order": ("order_wrong", "#/matches/1"),
    "matcher_invalid_uncertain_without_threshold": ("pair_incomplete", "#/matches/0"),
    "matcher_invalid_uncertain_at_threshold": (
        "uncertain_mismatch",
        "#/matches/0/uncertain",
    ),
    "matcher_invalid_interest_text": ("unknown_field", "#/interest_text"),
    "matcher_invalid_record_missing_id": (
        "missing_required",
        "#/matches/0/record/id",
    ),
    "matcher_invalid_record_extra_field": (
        "unknown_field",
        "#/matches/0/record/municipality",
    ),
    "matcher_invalid_missing_model_sha256": ("missing_required", "#/model/sha256"),
    "matcher_invalid_score_just_above_one": ("out_of_range", "#/matches/0/score"),
    "matcher_invalid_model_on_load_failure": ("model_on_failure", "#/model"),
    "matcher_invalid_missing_companions_sha256": (
        "missing_required",
        "#/model/companions_sha256",
    ),
    "matcher_invalid_score_bool": ("wrong_type", "#/matches/0/score"),
    "matcher_invalid_matches_on_failure": ("list_on_failure", "#/matches"),
    "matcher_invalid_unranked_count_on_failure": (
        "count_on_failure",
        "#/unranked_count",
    ),
}


def kind_of(name):
    """Return the result kind that an example name starts with."""
    return name.split("_", 1)[0]


def text_of(name):
    """Return the text of one committed example file."""
    return (EXAMPLES / f"{name}.json").read_text(encoding="utf-8")


def load(name):
    """Return one committed example file as a Python object."""
    return json.loads(text_of(name))


def failures(result, kind):
    """Return the checker's failures for a result, against the test label set."""
    return checker.check(result, kind, LABELS)


def test_every_committed_example_is_named_here():
    """Check that the example folder holds exactly the named files."""
    committed = {path.stem for path in EXAMPLES.glob("*.json")}
    assert committed == set(VALID) | set(INVALID)


@pytest.mark.parametrize("name", sorted(set(VALID) | set(INVALID)))
def test_every_example_file_is_ascii(name):
    """Check that each example file holds ASCII bytes only."""
    assert (EXAMPLES / f"{name}.json").read_bytes().isascii()


@pytest.mark.parametrize("name", VALID)
def test_valid_example_passes(name):
    """Check that each valid example has no failure."""
    assert failures(text_of(name), kind_of(name)) == []


@pytest.mark.parametrize("name", sorted(INVALID))
def test_invalid_example_fails_for_its_named_reason(name):
    """Check that each invalid example fails for its one named reason and path."""
    assert failures(text_of(name), kind_of(name)) == [INVALID[name]]


def test_valid_examples_hold_the_values_they_stand_for():
    """Check that the valid examples hold the edge values their names claim."""
    mixed = load("classifier_valid_mixed")
    assert [label["uncertain"] for label in mixed["labels"]] == [False, True]
    at_threshold = load("classifier_valid_at_threshold")["labels"][0]
    assert at_threshold["confidence"] == at_threshold["threshold"]
    assert at_threshold["uncertain"] is False
    assert load("classifier_valid_no_topic")["labels"] == []
    ranked = load("matcher_valid_five_ranked")["matches"]
    assert [match["rank"] for match in ranked] == [1, 2, 3, 4, 5]
    assert ranked[1]["score"] == ranked[2]["score"]
    bounds = load("matcher_valid_score_bounds")["matches"]
    assert [match["score"] for match in bounds] == [1, -1]
    assert load("matcher_valid_index_failed")["status"] == "index_failed"


REQUIRED = {
    "classifier_valid_mixed": (
        ("contract_version",),
        ("status",),
        ("record",),
        ("record", "id"),
        ("model",),
        ("model", "name"),
        ("model", "sha256"),
        ("model", "companions_sha256"),
        ("taxonomy_version",),
        ("labels",),
        ("labels", 0, "label_id"),
        ("labels", 0, "confidence"),
        ("labels", 0, "threshold"),
        ("labels", 0, "uncertain"),
    ),
    "matcher_valid_five_ranked": (
        ("contract_version",),
        ("status",),
        ("interest_id",),
        ("model",),
        ("model", "name"),
        ("model", "sha256"),
        ("model", "companions_sha256"),
        ("matches",),
        ("matches", 0, "record"),
        ("matches", 0, "record", "id"),
        ("matches", 0, "score"),
        ("matches", 0, "rank"),
    ),
}


def changed(name, path, value=None, delete=False):
    """Return a copy of an example with one value set or deleted at a path."""
    result = copy.deepcopy(load(name))
    parent = result
    for step in path[:-1]:
        parent = parent[step]
    if delete:
        del parent[path[-1]]
    else:
        parent[path[-1]] = value
    return result


def pointer(path):
    """Return the JSON path text of a path tuple."""
    return "#/" + "/".join(str(step) for step in path)


@pytest.mark.parametrize(
    ("name", "path"),
    [(name, path) for name, paths in REQUIRED.items() for path in paths],
)
def test_each_required_field_is_required(name, path):
    """Check that deleting a required field fails as missing_required."""
    result = changed(name, path, delete=True)
    assert failures(result, kind_of(name)) == [("missing_required", pointer(path))]


@pytest.mark.parametrize(
    ("path", "value", "reason"),
    [
        (("model", "sha256"), "0" * 63, "pattern_mismatch"),
        (("model", "companions_sha256"), "0" * 63, "pattern_mismatch"),
        (("model", "name"), "a" * 129, "pattern_mismatch"),
        (("model", "name"), "two words", "pattern_mismatch"),
        # G-7: "$" must not match before a final line break.
        (("model", "name"), "model\n", "pattern_mismatch"),
        (("labels", 0, "confidence"), True, "wrong_type"),
        # S-7: the record id has minLength 1.
        (("record", "id"), "", "too_short"),
    ],
)
def test_a_changed_value_fails_for_its_reason(path, value, reason):
    """Check that one changed value fails for its named reason."""
    result = changed("classifier_valid_mixed", path, value)
    assert failures(result, "classifier") == [(reason, pointer(path))]


def test_an_empty_match_record_id_is_too_short():
    """Check that an empty match record id fails as too_short."""
    path = ("matches", 0, "record", "id")
    result = changed("matcher_valid_five_ranked", path, "")
    assert failures(result, "matcher") == [("too_short", pointer(path))]


def test_a_label_outside_the_set_is_named():
    """Check that a label outside the label set fails as label_unknown."""
    result = load("classifier_valid_mixed")
    assert checker.check(result, "classifier", frozenset(("topic_b",))) == [
        ("label_unknown", "#/labels/0/label_id")
    ]


def test_a_record_ranked_twice_is_named():
    """Check that a record ranked twice fails as record_repeated."""
    result = load("matcher_valid_with_threshold")
    result["matches"][1]["record"] = result["matches"][0]["record"]
    assert ("record_repeated", "#/matches/1/record") in failures(result, "matcher")


# G-1: a score equal to its threshold is not uncertain (contract :94).
def test_a_match_at_its_threshold_is_not_uncertain():
    """Check that a score equal to its threshold passes as not uncertain."""
    result = load("matcher_valid_with_threshold")
    result["matches"][0]["score"] = result["matches"][0]["threshold"]
    assert result["matches"][0]["uncertain"] is False
    assert failures(result, "matcher") == []


# G-3: a threshold without uncertain is the other half of pair_incomplete.
def test_a_threshold_without_uncertain_is_incomplete():
    """Check that a threshold without uncertain fails as pair_incomplete."""
    path = ("matches", 0, "uncertain")
    result = changed("matcher_valid_with_threshold", path, delete=True)
    assert failures(result, "matcher") == [("pair_incomplete", "#/matches/0")]


# G-5: no model under the two other load failures.
@pytest.mark.parametrize("status", ("model_missing", "model_incompatible"))
def test_a_model_under_a_load_failure_is_named(status):
    """Check that a model under a load failure fails as model_on_failure."""
    result = load("classifier_valid_model_missing")
    result["status"] = status
    result["model"] = load("classifier_valid_mixed")["model"]
    assert failures(result, "classifier") == [("model_on_failure", "#/model")]


# G-6: each limit is read from the schema, not typed in.
def test_a_list_one_over_its_max_items_is_named():
    """Check that a label list one over the schema's maxItems fails as too_many."""
    schema = checker.load_schema("classifier")
    limit = schema["properties"]["labels"]["maxItems"]
    result = load("classifier_valid_mixed")
    result["labels"] = [copy.deepcopy(result["labels"][0]) for _ in range(limit + 1)]
    assert failures(result, "classifier") == [("too_many", "#/labels")]


def test_a_text_one_over_its_max_length_is_named():
    """Check that a record id one over the schema's maxLength fails as too_long."""
    schema = checker.load_schema("classifier")
    limit = schema["properties"]["record"]["properties"]["id"]["maxLength"]
    path = ("record", "id")
    result = changed("classifier_valid_mixed", path, "r" * (limit + 1))
    assert failures(result, "classifier") == [("too_long", pointer(path))]


@pytest.mark.parametrize("kind", ("classifier", "matcher"))
def test_schema_uses_supported_keywords_only(kind):
    """Check that each schema uses only keywords the checker supports."""
    assert checker.schema_problems(checker.load_schema(kind)) == []


def test_an_unsupported_keyword_is_a_named_failure():
    """Check that an unsupported schema keyword is a named schema problem."""
    assert checker.schema_problems({"type": "string", "format": "uri"}) == [
        ("schema_keyword_not_supported", "#/format")
    ]


# G-8: a type given as a list is a named problem, not a TypeError.
def test_a_type_list_is_a_named_schema_problem():
    """Check that a schema type given as a list fails as schema_not_valid."""
    assert checker.schema_problems({"type": ["string", "null"]}) == [
        ("schema_not_valid", "#/type")
    ]


# The id cases (T-020 R4-4, R4-5 and r4 R5-1 to R5-4). Each JSON text below is a
# string of ASCII with the backslash built by chr(92), so the source holds no
# backslash-u (T-020 D-6). The escape stays text until json.loads reads it, so no
# editor or copy can store a lone surrogate or a non-ASCII character.
BS = chr(92)
S6_HALFWIDTH = '{"id": "' + BS + 'uFF61"}'
S6_EMOJI = '{"id": "' + BS + "uD83D" + BS + 'uDE00"}'
S8_LONE = '{"id": "' + BS + 'uD800"}'
S9_LONE = '"' + BS + 'uD800"'
S9B_PAIR = '"' + BS + "uD83D" + BS + 'uDE00"'
S9C_LONE = '"' + BS + 'uDC00"'


def from_text(case_text):
    """Return the JSON value of an ASCII case text, asserting it is ASCII."""
    assert case_text.isascii()
    return json.loads(case_text)


def tied_matches(first, second):
    """Return a matcher result with two records tied at one score."""
    result = load("matcher_valid_five_ranked")
    result["matches"] = [
        {"record": first, "score": 0.5, "rank": 1},
        {"record": second, "score": 0.5, "rank": 2},
    ]
    return result


def test_s5_a_tie_is_not_case_folded():
    """Check that tied record ids are compared without case folding."""
    result = tied_matches({"id": "B"}, {"id": "a"})
    assert failures(result, "matcher") == []


def test_s6_a_tie_is_in_utf16_code_unit_order():
    """Check that tied record ids are in UTF-16 code-unit order, both ways."""
    result = tied_matches(from_text(S6_HALFWIDTH), from_text(S6_EMOJI))
    assert failures(result, "matcher") == [("order_wrong", "#/matches/1")]
    result = tied_matches(from_text(S6_EMOJI), from_text(S6_HALFWIDTH))
    assert failures(result, "matcher") == []


def test_s8_a_lone_surrogate_record_id_is_not_scalar():
    """Check that a match record id with a lone surrogate fails as id_not_scalar."""
    result = tied_matches(from_text(S8_LONE), {"id": "record-2001"})
    assert failures(result, "matcher") == [("id_not_scalar", "#/matches/0/record/id")]


def test_s8_a_lone_surrogate_classifier_record_id_is_not_scalar():
    """Check that a classifier record id with a lone surrogate is not scalar."""
    result = load("classifier_valid_mixed")
    result["record"] = from_text(S8_LONE)
    assert failures(result, "classifier") == [("id_not_scalar", "#/record/id")]


def test_s8b_an_escaped_pair_is_one_scalar_value():
    """Check that an escaped surrogate pair in a record id passes."""
    result = tied_matches({"id": "record-2001"}, from_text(S6_EMOJI))
    assert failures(result, "matcher") == []


def test_s9_a_lone_surrogate_label_id_is_not_scalar_and_not_unknown():
    """Check that a lone-surrogate label id fails as id_not_scalar alone."""
    result = load("classifier_valid_mixed")
    result["labels"][0]["label_id"] = from_text(S9_LONE)
    assert failures(result, "classifier") == [("id_not_scalar", "#/labels/0/label_id")]


def test_s9b_an_escaped_pair_label_id_is_unknown_not_unscalar():
    """Check that an escaped-pair label id fails as label_unknown only."""
    result = load("classifier_valid_mixed")
    result["labels"][0]["label_id"] = from_text(S9B_PAIR)
    assert failures(result, "classifier") == [("label_unknown", "#/labels/0/label_id")]


def test_s9c_the_order_rule_does_not_run_after_a_failed_label_id():
    """Check that the order rule does not run after a label id fails layer 1."""
    result = load("classifier_valid_mixed")
    second = result["labels"][1]
    second["label_id"] = from_text(S9C_LONE)
    # Equal confidence: the order rule would have to compare the two ids.
    second["confidence"] = result["labels"][0]["confidence"]
    second["uncertain"] = False
    assert failures(result, "classifier") == [("id_not_scalar", "#/labels/1/label_id")]


def tied_labels(first, second):
    """Return a classifier result with two labels tied at one confidence."""
    result = load("classifier_valid_mixed")
    result["labels"] = [
        {"label_id": label_id, "confidence": 0.5, "threshold": 0.5, "uncertain": False}
        for label_id in (first, second)
    ]
    return result


def test_s10_equal_confidence_labels_are_in_label_id_order():
    """Check that labels of equal confidence are in label_id order."""
    assert failures(tied_labels("topic_a", "topic_b"), "classifier") == []
    assert failures(tied_labels("topic_b", "topic_a"), "classifier") == [
        ("order_wrong", "#/labels/1")
    ]


# R5-2: the drift test keeps SCALAR_ID_PATHS equal to the ids the schemas hold.
def schema_id_paths(schema, where="#"):
    """Return the generic paths of every record id and label id in a schema."""
    found = set()
    for name, sub_schema in schema.get("properties", {}).items():
        path = f"{where}/{name}"
        if name == "label_id" or (name == "id" and where.endswith("/record")):
            found.add(path)
        found |= schema_id_paths(sub_schema, path)
    if "items" in schema:
        found |= schema_id_paths(schema["items"], f"{where}/*")
    return found


def all_id_paths(schemas):
    """Return the id paths of all the given schemas together."""
    return set().union(*(schema_id_paths(schema) for schema in schemas))


def test_the_scalar_id_list_equals_the_schemas():
    """Check that SCALAR_ID_PATHS equals the id paths the schemas hold."""
    schemas = [checker.load_schema(kind) for kind in checker.KINDS]
    assert all_id_paths(schemas) == set(checker.SCALAR_ID_PATHS)


def test_the_drift_test_fails_on_a_new_label_id():
    """Check that the drift test notices a label_id added to a schema."""
    matcher = copy.deepcopy(checker.load_schema("matcher"))
    matcher["properties"]["extra"] = {
        "type": "object",
        "properties": {"label_id": {"type": "string"}},
    }
    schemas = [checker.load_schema("classifier"), matcher]
    assert all_id_paths(schemas) != set(checker.SCALAR_ID_PATHS)


# T-020r5 C-1 to C-5: the version gate (contract :10). Each case changes only
# contract_version, in memory, on one VALID example of each kind.
COMPAT = ("classifier_valid_mixed", "matcher_valid_five_ranked")
VERSION = ("contract_version",)


@pytest.mark.parametrize("name", COMPAT)
def test_c1_a_newer_minor_is_read(name):
    """Check that a v0.1 reader accepts a v0.2 payload (C-1)."""
    result = changed(name, VERSION, "v0.2")
    assert failures(result, kind_of(name)) == []


@pytest.mark.parametrize("name", COMPAT)
def test_c2_a_two_digit_minor_is_read(name):
    """Check that a v0.1 reader accepts a v0.10 payload (C-2)."""
    result = changed(name, VERSION, "v0.10")
    assert failures(result, kind_of(name)) == []


@pytest.mark.parametrize("name", COMPAT)
def test_c3_another_major_is_refused(name):
    """Check that a v1.0 payload fails at contract_version (C-3)."""
    result = changed(name, VERSION, "v1.0")
    assert failures(result, kind_of(name)) == [
        ("pattern_mismatch", "#/contract_version")
    ]


@pytest.mark.parametrize("version", ("v0.01", "0.1", "v0."))
@pytest.mark.parametrize("name", COMPAT)
def test_c4_a_malformed_version_is_refused(name, version):
    """Check that a malformed version fails at contract_version (C-4)."""
    result = changed(name, VERSION, version)
    assert failures(result, kind_of(name)) == [
        ("pattern_mismatch", "#/contract_version")
    ]


@pytest.mark.parametrize("name", COMPAT)
def test_c5_the_current_minor_is_read(name):
    """Check that a v0.1 payload still passes, as the control (C-5)."""
    result = changed(name, VERSION, "v0.1")
    assert failures(result, kind_of(name)) == []
