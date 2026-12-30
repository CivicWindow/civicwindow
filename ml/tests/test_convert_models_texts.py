# Enforcement: pytest runs this file and Ruff checks it, both in the python-checks
# job of CI.
"""Checks of ``conversion/convert_models.py`` that read its source.

They need only the standard library. The script is parsed, not run.
"""

import ast
import io
import re
import tokenize
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "conversion" / "convert_models.py"
# Numbers of records that are not in this repository. G-4 is left out: it is the
# name of the scored run, and test_g4_scoring.py compares its result line.
RECORD_NUMBER = re.compile(
    r"\b(?:T-0\d\d|A-0\d\d|RPT-[A-Z]+-\d+|E-\d{4}"
    r"|(?:AC|SC|R|C|D|F|N)-\d+|G-(?!4\b)\d+)"
)


def texts(source):
    """Yield (line number, text) for each comment and each line of a string."""
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.COMMENT:
            yield token.start[0], token.string
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            for offset, line in enumerate(node.value.splitlines()):
                yield node.lineno + offset, line


def test_no_text_names_a_record() -> None:
    """Fail when a comment or string cites a record that a reader can't open."""
    source = SCRIPT.read_text(encoding="utf-8")
    hits = [
        f"{number}: {text.strip()}"
        for number, text in texts(source)
        if RECORD_NUMBER.search(text)
    ]
    assert not hits, "\n".join(hits)


def test_every_load_call_refuses_remote_code() -> None:
    """Fail when a from_pretrained call leaves trust_remote_code unsaid."""
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "from_pretrained"
    ]
    assert len(calls) == 5, f"{len(calls)} load calls"
    for call in calls:
        said = [
            word.value.value
            for word in call.keywords
            if word.arg == "trust_remote_code" and isinstance(word.value, ast.Constant)
        ]
        assert said == [False], f"line {call.lineno}"


def test_the_first_torch_call_is_settled() -> None:
    """Fail when one of the five ways into torch's math lacks the one-element call."""
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    callers = {
        function.name
        for function in tree.body
        if isinstance(function, ast.FunctionDef)
        for node in ast.walk(function)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "settle_torch_math"
    }
    assert callers == {
        "load_gemma",
        "load_modernbert",
        "preflight",
        "self_checks",
        "smoke_first_call",
    }
