"""Check ml/manifests/model_manifest.json against the L120 format (T-023, v0.1).

The format is exec_3's L120 draft, adopted by T-023 section 2: strict JSON, every
field required, no unknown field, no null, no repeated name, no NaN or Infinity.
Standard library only.

check() returns a list of Problem(where, reason). An empty list means it passes.

The runtime placeholder "TBS" is refused unless the caller sets the keyword-only
option allow_tbs_runtime. Only the tests set it, and only for fixtures that hold
the placeholder (T-023 AC-10 to AC-10b). The command-line entry has no flag for
it, so a check from the command line or in CI always refuses the placeholder.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, NamedTuple

TBS_RUNTIME = "TBS"
MANIFEST_VERSION = "v0.1"

ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
FILE_NAME_RE = ID_RE
COMPANION_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
SIZE_MAX = 2147483647
TASKS = ("classification", "matching")
ELEMENT_TYPES = ("int32", "int64", "float32")

TOP_FIELDS = ("manifest_version", "models")
MODEL_FIELDS = (
    "id",
    "task",
    "version",
    "runtime",
    "file_name",
    "size_bytes",
    "sha256",
    "companions",
    "record",
)
COMPANION_FIELDS = ("name", "file_name", "size_bytes", "sha256")
RECORD_FIELDS = ("source", "inputs", "outputs", "evaluation", "rollback")
SOURCE_FIELDS = (
    "base_model",
    "base_sha256",
    "license",
    "parent_sha256",
    "dataset_manifest_sha256",
    "code_commit",
    "lock_sha256",
)
TENSOR_FIELDS = ("name", "element_type", "shape")
EVALUATION_FIELDS = ("report", "report_sha256")
ROLLBACK_FIELDS = ("previous_version", "previous_sha256")


class Problem(NamedTuple):
    """One failed rule: where it failed in the manifest, and the reason code."""

    where: str
    reason: str


class _ParseRefusalError(Exception):
    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(detail)
        self.reason = reason
        self.detail = detail


def _no_repeated_names(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise _ParseRefusalError("duplicate_name", key)
        out[key] = value
    return out


def _no_constants(name: str) -> Any:
    # json.loads calls this for NaN, Infinity and -Infinity; it accepts them otherwise.
    raise _ParseRefusalError("non_finite_number", name)


def _parse(text: str) -> Any:
    return json.loads(
        text,
        object_pairs_hook=_no_repeated_names,
        parse_constant=_no_constants,
    )


def _join(where: str, key: str) -> str:
    return f"{where}.{key}" if where else key


class _Checker:
    def __init__(self, allow_tbs_runtime: bool) -> None:
        self.allow_tbs_runtime = allow_tbs_runtime
        self.problems: list[Problem] = []

    def add(self, where: str, reason: str) -> None:
        self.problems.append(Problem(where, reason))

    def obj(self, value: Any, where: str, fields: tuple[str, ...]) -> bool:
        """Check value is an object with exactly these fields; True if all present."""
        if not isinstance(value, dict):
            self.add(where, "wrong_type")
            return False
        for key in value:
            if key not in fields:
                self.add(_join(where, key), "unknown_field")
        complete = True
        for key in fields:
            if key not in value:
                self.add(_join(where, key), "missing_required")
                complete = False
        return complete

    def text(
        self,
        value: Any,
        where: str,
        pattern: re.Pattern[str] | None = None,
    ) -> bool:
        if not isinstance(value, str):
            self.add(where, "wrong_type")
            return False
        if not value or (pattern is not None and not pattern.fullmatch(value)):
            self.add(where, "bad_value")
            return False
        return True

    def size(self, value: Any, where: str) -> None:
        if isinstance(value, bool) or not isinstance(value, int):
            self.add(where, "wrong_type")
        elif not 1 <= value <= SIZE_MAX:
            self.add(where, "bad_value")

    def array(self, value: Any, where: str, *, may_be_empty: bool) -> bool:
        if not isinstance(value, list):
            self.add(where, "wrong_type")
            return False
        if not value and not may_be_empty:
            self.add(where, "bad_value")
            return False
        return True

    def file_name(self, value: Any, where: str, seen: dict[str, str]) -> None:
        if not self.text(value, where, FILE_NAME_RE):
            return
        if value in (".", ".."):
            self.add(where, "bad_value")
        elif value in seen:
            self.add(where, "duplicate_file_name")
        else:
            seen[value] = where

    def manifest(self, data: Any) -> None:
        if not isinstance(data, dict):
            self.add("$", "wrong_type")
            return
        self.obj(data, "", TOP_FIELDS)
        if "manifest_version" in data:
            version = data["manifest_version"]
            if self.text(version, "manifest_version") and version != MANIFEST_VERSION:
                self.add("manifest_version", "bad_value")
        if "models" not in data:
            return
        models = data["models"]
        if not self.array(models, "models", may_be_empty=False):
            return
        ids: set[str] = set()
        file_names: dict[str, str] = {}
        for i, model in enumerate(models):
            self.model(model, f"models[{i}]", ids, file_names)

    def model(
        self,
        model: Any,
        where: str,
        ids: set[str],
        file_names: dict[str, str],
    ) -> None:
        if not isinstance(model, dict):
            self.add(where, "wrong_type")
            return
        self.obj(model, where, MODEL_FIELDS)
        if "id" in model and self.text(model["id"], f"{where}.id", ID_RE):
            if model["id"] in ids:
                self.add(f"{where}.id", "duplicate_id")
            ids.add(model["id"])
        if "task" in model and self.text(model["task"], f"{where}.task"):
            if model["task"] not in TASKS:
                self.add(f"{where}.task", "bad_value")
        if "version" in model:
            self.text(model["version"], f"{where}.version")
        if "runtime" in model and self.text(model["runtime"], f"{where}.runtime"):
            if model["runtime"] == TBS_RUNTIME and not self.allow_tbs_runtime:
                self.add(f"{where}.runtime", "tbs_runtime")
        if "file_name" in model:
            self.file_name(model["file_name"], f"{where}.file_name", file_names)
        if "size_bytes" in model:
            self.size(model["size_bytes"], f"{where}.size_bytes")
        if "sha256" in model:
            self.text(model["sha256"], f"{where}.sha256", SHA256_RE)
        if "companions" in model:
            cw = f"{where}.companions"
            if self.array(model["companions"], cw, may_be_empty=True):
                names: set[str] = set()
                for j, companion in enumerate(model["companions"]):
                    self.companion(companion, f"{cw}[{j}]", names, file_names)
        if "record" in model:
            self.record(model["record"], f"{where}.record")

    def companion(
        self,
        companion: Any,
        where: str,
        names: set[str],
        file_names: dict[str, str],
    ) -> None:
        if not isinstance(companion, dict):
            self.add(where, "wrong_type")
            return
        self.obj(companion, where, COMPANION_FIELDS)
        if "name" in companion:
            name = companion["name"]
            if self.text(name, f"{where}.name", COMPANION_NAME_RE):
                if name in names:
                    self.add(f"{where}.name", "duplicate_companion")
                names.add(name)
        if "file_name" in companion:
            self.file_name(companion["file_name"], f"{where}.file_name", file_names)
        if "size_bytes" in companion:
            self.size(companion["size_bytes"], f"{where}.size_bytes")
        if "sha256" in companion:
            self.text(companion["sha256"], f"{where}.sha256", SHA256_RE)

    def record(self, record: Any, where: str) -> None:
        if not isinstance(record, dict):
            self.add(where, "wrong_type")
            return
        self.obj(record, where, RECORD_FIELDS)
        if "source" in record:
            self.source(record["source"], f"{where}.source")
        for key in ("inputs", "outputs"):
            if key not in record:
                continue
            kw = f"{where}.{key}"
            if self.array(record[key], kw, may_be_empty=False):
                for k, tensor in enumerate(record[key]):
                    self.tensor(tensor, f"{kw}[{k}]")
        if "evaluation" in record:
            self.evaluation(record["evaluation"], f"{where}.evaluation")
        if "rollback" in record:
            self.rollback(record["rollback"], f"{where}.rollback")

    def evaluation(self, evaluation: Any, where: str) -> None:
        if not isinstance(evaluation, dict):
            self.add(where, "wrong_type")
            return
        self.obj(evaluation, where, EVALUATION_FIELDS)
        if "report" in evaluation:
            self.text(evaluation["report"], f"{where}.report")
        if "report_sha256" in evaluation:
            sha = evaluation["report_sha256"]
            self.text(sha, f"{where}.report_sha256", SHA256_RE)

    def rollback(self, rollback: Any, where: str) -> None:
        # Empty ({}) for the first release; otherwise both fields.
        if not isinstance(rollback, dict):
            self.add(where, "wrong_type")
            return
        if not rollback:
            return
        self.obj(rollback, where, ROLLBACK_FIELDS)
        if "previous_version" in rollback:
            self.text(rollback["previous_version"], f"{where}.previous_version")
        if "previous_sha256" in rollback:
            sha = rollback["previous_sha256"]
            self.text(sha, f"{where}.previous_sha256", SHA256_RE)

    def source(self, source: Any, where: str) -> None:
        if not isinstance(source, dict):
            self.add(where, "wrong_type")
            return
        self.obj(source, where, SOURCE_FIELDS)
        for key in ("base_model", "license"):
            if key in source:
                self.text(source[key], f"{where}.{key}")
        for key in ("base_sha256", "parent_sha256", "dataset_manifest_sha256"):
            if key in source:
                self.text(source[key], f"{where}.{key}", SHA256_RE)
        if "code_commit" in source:
            self.text(source["code_commit"], f"{where}.code_commit", COMMIT_RE)
        if "lock_sha256" in source:
            lw = f"{where}.lock_sha256"
            if self.array(source["lock_sha256"], lw, may_be_empty=False):
                for k, value in enumerate(source["lock_sha256"]):
                    self.text(value, f"{lw}[{k}]", SHA256_RE)

    def tensor(self, tensor: Any, where: str) -> None:
        if not isinstance(tensor, dict):
            self.add(where, "wrong_type")
            return
        self.obj(tensor, where, TENSOR_FIELDS)
        if "name" in tensor:
            self.text(tensor["name"], f"{where}.name")
        if "element_type" in tensor:
            ew = f"{where}.element_type"
            if self.text(tensor["element_type"], ew):
                if tensor["element_type"] not in ELEMENT_TYPES:
                    self.add(ew, "bad_value")
        if "shape" in tensor:
            sw = f"{where}.shape"
            if self.array(tensor["shape"], sw, may_be_empty=False):
                for k, dim in enumerate(tensor["shape"]):
                    if isinstance(dim, bool) or not isinstance(dim, int):
                        self.add(f"{sw}[{k}]", "wrong_type")
                    elif dim < 1:
                        self.add(f"{sw}[{k}]", "bad_value")


def _find_nulls(value: Any, where: str, out: list[Problem]) -> None:
    if value is None:
        out.append(Problem(where or "$", "null_value"))
    elif isinstance(value, dict):
        for key, item in value.items():
            _find_nulls(item, _join(where, key), out)
    elif isinstance(value, list):
        for k, item in enumerate(value):
            _find_nulls(item, f"{where}[{k}]", out)


def check_data(data: Any, *, allow_tbs_runtime: bool = False) -> list[Problem]:
    """Check a parsed manifest. A null is reported once, as null_value only."""
    nulls: list[Problem] = []
    _find_nulls(data, "", nulls)
    if nulls:
        return nulls
    checker = _Checker(allow_tbs_runtime)
    checker.manifest(data)
    return checker.problems


def check(path: str | Path, *, allow_tbs_runtime: bool = False) -> list[Problem]:
    """Check the manifest file at path. An empty list means it passes."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [Problem("$", f"unreadable:{type(exc).__name__}")]
    try:
        data = _parse(text)
    except _ParseRefusalError as exc:
        return [Problem("$", exc.reason)]
    except json.JSONDecodeError:
        return [Problem("$", "bad_json")]
    return check_data(data, allow_tbs_runtime=allow_tbs_runtime)


def main(argv: list[str] | None = None) -> int:
    """Check each named manifest, print its problems and return the exit code.

    Return 2 when no file is named, 1 when any file has a problem, else 0. No
    option here can allow the TBS placeholder.
    """
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print(
            "usage: check_model_manifest.py MANIFEST.json [MANIFEST.json ...]",
            file=sys.stderr,
        )
        return 2
    failed = False
    for name in args:
        problems = check(name)
        for problem in problems:
            print(f"{name}: {problem.where}: {problem.reason}")
        failed = failed or bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
