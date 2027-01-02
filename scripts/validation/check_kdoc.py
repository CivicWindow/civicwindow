# Enforcement: pytest runs the tests of this script and Ruff checks it, both in the
# Python job of CI, where the script also checks the covered Kotlin folders.
"""Find public Kotlin classes and functions without a KDoc comment.

ADR-0006 asks for a KDoc comment on every public Kotlin class and function. The
script reads every ``.kt`` and ``.kts`` file under each folder it is given and
prints ``path:line: name`` for each that has none, with the line of its ``class``,
``interface``, ``object`` or ``fun``.

A KDoc comment is a ``/** ... */`` block right before the declaration, with nothing
but space, annotations and modifiers between. ``//`` and ``/* */`` are not one.

Counted:

- a class, interface or object of every kind: data, sealed, enum, value,
  annotation, ``fun interface`` and companion object;
- a function at the top of a file or in a named class, interface or object,
  extension, ``suspend``, ``@Composable`` and ``override`` functions included.

Not counted:

- what is ``private``, ``internal`` or ``protected``, and all that is inside it;
- a constructor, property, enum entry or type alias;
- what is declared in a function body, a lambda, an anonymous object or the body
  of an enum entry.

Words and braces in comments and strings, and ``Foo::class``, are not declarations.
The script reads one file at a time, so an ``override`` with no visibility word is
taken as public, whatever the member it overrides. Test sources have no rule of
their own: the script reads what it is given.

CI gives it ``build-logic``, ``contracts`` and the ``src/main`` folder of
``app`` and of the Android modules ``discovery``, ``evidence``,
``evidence-export``, ``interests``, ``jurisdictions`` and ``notifications``. A
new folder is checked only once the CI step names it. Not covered yet:

- ``app/src/test`` and ``app/src/androidTest``: #100
- ``src/test`` and ``src/androidTest`` of the Android modules: #100
- ``modules/android/onboarding``: no Kotlin code yet, #100
- ``modules/ai``: #51
- ``modules/data`` and ``connectors``: #140

The exit code is 0 when nothing is found, 1 when something is, and 2 when a folder
is missing or holds no Kotlin file, or a file cannot be read.
"""

import argparse
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

SUFFIXES = (".kt", ".kts")
KEYWORDS = ("class", "fun", "interface", "object")
COMMENTS = ("comment", "kdoc")
HIDDEN = frozenset({"internal", "private", "protected"})
BRACKETS = {"(": ")", "[": "]", "<": ">"}

# The words that may stand between a KDoc comment and the keyword of a declaration.
MODIFIER_WORDS = """
abstract actual annotation companion const data enum expect external final fun infix
inline inner internal lateinit open operator override private protected public
sealed suspend tailrec value
"""
MODIFIERS = frozenset(MODIFIER_WORDS.split())

# After one of these, a modifier word is a name in an expression.
EXPRESSION = (".", "::", "=")
# An "@" after one of these is a label, not an annotation.
LABELLED = "break continue return super this".split()
# What ends the header of a class that has no body, also on the same line.
AFTER_HEADER = "; = } fun init typealias val var".split()
# On a new line, a header goes on only after one of these ...
OPEN_END = "& ( , . : < -> by where".split()
# ... or with one of these ...
CONTINUES = "( ) , . : < > ? { by where".split()
# ... or, while it can still take a constructor, with what may begin one.
CONSTRUCTOR_START = MODIFIERS | {"@", "constructor"}

# A name, also one in backticks.
WORD = re.compile(r"`[^`\n]*`|\w+")
# The two operators that hold ">" or ":", or any other single character.
MARK = re.compile(r"->|::|\S")
CHARACTER = re.compile(r"'(?:\\u[0-9a-fA-F]{4}|\\.|[^'\\\n])'")
COMMENT_EDGE = re.compile(r"/\*|\*/")


@dataclass(frozen=True)
class Token:
    """One piece of Kotlin source: its kind, its text and its first line."""

    kind: str
    text: str
    line: int


@dataclass
class Scope:
    """What is known inside one pair of braces, or outside all of them."""

    public: bool
    # How many round and square brackets are open.
    depth: int = 0
    # Set while a class header is read: whether the body it opens is public.
    body: bool | None = None
    # Where the keyword of that header stands, among the tokens without comments.
    keyword: int = 0


def _end_of_block_comment(source: str, start: int) -> int:
    """Return where the block comment at ``start`` ends; such comments nest."""
    depth = 0
    for edge in COMMENT_EDGE.finditer(source, start):
        depth += 1 if edge.group() == "/*" else -1
        if depth == 0:
            return edge.end()
    raise ValueError("a block comment is not closed")


def _end_of_template(source: str, start: int) -> int:
    """Return where the braces of a string template, opening at ``start``, end."""
    depth = 0
    position = start
    while position < len(source):
        kind, end = _read(source, position)
        if kind == "mark":
            depth += {"{": 1, "}": -1}.get(source[position], 0)
            if depth == 0:
                return end
        position = end
    raise ValueError("a string template is not closed")


def _end_of_string(source: str, start: int) -> int:
    """Return where the string literal at ``start`` ends, raw strings too."""
    raw = source.startswith('"""', start)
    quote = '"""' if raw else '"'
    position = start + len(quote)
    while position < len(source):
        if source.startswith("${", position):
            position = _end_of_template(source, position + 1)
        elif source.startswith(quote, position):
            position += len(quote)
            # A raw string may end in quotes of its own.
            while raw and source.startswith('"', position):
                position += 1
            return position
        elif not raw and source[position] == "\\":
            position += 2
        else:
            position += 1
    raise ValueError("a string is not closed")


def _read(source: str, start: int) -> tuple[str, int]:
    """Return the kind of what begins at ``start`` and the index where it ends."""
    if source.startswith("//", start):
        newline = source.find("\n", start)
        return "comment", len(source) if newline < 0 else newline
    if source.startswith("/*", start):
        end = _end_of_block_comment(source, start)
        kdoc = source.startswith("/**", start) and end - start > 4
        return "kdoc" if kdoc else "comment", end
    if source[start] == '"':
        return "literal", _end_of_string(source, start)
    if source[start] == "'":
        character = CHARACTER.match(source, start)
        if character is None:
            raise ValueError("a character literal is not closed")
        return "literal", character.end()
    if source[start].isspace():
        return "space", start + 1
    word = WORD.match(source, start)
    if word is not None:
        return "word", word.end()
    return "mark", MARK.match(source, start).end()


def tokenize(source: str) -> list[Token]:
    """Split Kotlin source into tokens; raise ValueError when one does not end."""
    tokens = []
    position = 0
    line = 1
    while position < len(source):
        kind, end = _read(source, position)
        if kind != "space":
            tokens.append(Token(kind, source[position:end], line))
        line += source.count("\n", position, end)
        position = end
    return tokens


def _text(tokens: list[Token], index: int) -> str:
    """Return the text of the token at ``index``, or nothing outside the list."""
    return tokens[index].text if 0 <= index < len(tokens) else ""


def _after_group(tokens: list[Token], opening: int) -> int:
    """Return the index after the bracket that closes the one at ``opening``."""
    first = tokens[opening].text
    depth = 0
    for index in range(opening, len(tokens)):
        if tokens[index].text == first:
            depth += 1
        elif tokens[index].text == BRACKETS[first]:
            depth -= 1
            if depth == 0:
                return index + 1
    raise ValueError(f"line {tokens[opening].line}: '{first}' is not closed")


def _end_of_annotation(tokens: list[Token], at: int) -> int:
    """Return the index after the annotation that the ``@`` at ``at`` begins."""
    index = at + 1
    # A use-site target, as in "@file:Suppress".
    if _text(tokens, index + 1) == ":":
        index += 2
    if _text(tokens, index) == "[":
        return _after_group(tokens, index)
    if index >= len(tokens) or tokens[index].kind != "word":
        return at + 1
    index += 1
    while _text(tokens, index) == "." and index + 1 < len(tokens):
        index += 2
    if _text(tokens, index) == "<":
        index = _after_group(tokens, index)
    # Arguments start on the line of the name.
    if _text(tokens, index) == "(" and tokens[index].line == tokens[index - 1].line:
        index = _after_group(tokens, index)
    return index


def _annotations(tokens: list[Token]) -> dict[int, int]:
    """Map the index of the last token of each annotation to that of its ``@``."""
    starts = {}
    for index, token in enumerate(tokens):
        if token.text == "@" and _text(tokens, index - 1) not in LABELLED:
            starts[_end_of_annotation(tokens, index) - 1] = index
    return starts


def _prefix(
    tokens: list[Token], keyword: int, annotations: dict[int, int]
) -> tuple[bool, set[str]]:
    """Say whether KDoc stands before the keyword, and return its modifiers."""
    documented = False
    commented = False
    modifiers = set()
    index = keyword - 1
    while index >= 0:
        token = tokens[index]
        if token.kind == "kdoc":
            documented = documented or not commented
        elif token.kind == "comment":
            commented = True
        elif index in annotations:
            index = annotations[index]
        elif token.text in MODIFIERS and _text(tokens, index - 1) not in EXPRESSION:
            modifiers.add(token.text)
        else:
            break
        index -= 1
    return documented, modifiers


def _function_name(code: list[Token], keyword: int) -> str | None:
    """Return the name after the ``fun`` at ``keyword``, or None if it has none."""
    index = keyword + 1
    if _text(code, index) == "<":
        index = _after_group(code, index)
    if _text(code, index) == "(":
        # A receiver in brackets has a dot after it; an anonymous function has not.
        index = _after_group(code, index)
        if _text(code, index) not in (".", "?"):
            return None
    while index < len(code):
        text = code[index].text
        if text == "<":
            index = _after_group(code, index)
        elif text == "(":
            before = code[index - 1]
            return before.text if before.kind == "word" else None
        elif text in ("{", "}", "="):
            return None
        else:
            index += 1
    return None


def _name(code: list[Token], keyword: int) -> str | None:
    """Return the name of the declaration at ``keyword``, or None if it is none."""
    word = code[keyword].text
    if word == "fun":
        # "fun interface" is read at its "interface".
        if _text(code, keyword + 1) == "interface":
            return None
        return _function_name(code, keyword)
    following = code[keyword + 1] if keyword + 1 < len(code) else None
    named = following is not None and following.kind == "word"
    if word != "object":
        return following.text if named else None
    if named and following.line == code[keyword].line:
        return following.text
    # An object without a name is anonymous, unless it is a companion object.
    return "Companion" if _text(code, keyword - 1) == "companion" else None


def _takes_constructor(code: list[Token], keyword: int, end: int) -> bool:
    """Say whether a header, read up to ``end``, can still take a constructor."""
    # An object and a companion object take none.
    if code[keyword].text == "object":
        return False
    # Past the name. Parameters, a supertype or "where" rule a constructor out; what
    # stands in an annotation or in angle brackets is none of them.
    index = keyword + 2
    while index < end:
        text = code[index].text
        if text == "@":
            index = _end_of_annotation(code, index)
        elif text == "<":
            index = _after_group(code, index)
        elif text in ("(", ":", "where"):
            return False
        else:
            index += 1
    return True


def _ends_header(code: list[Token], keyword: int, position: int) -> bool:
    """Say whether a class header without a body has ended before ``position``."""
    before, token = code[position - 1], code[position]
    if token.text in AFTER_HEADER:
        return True
    if token.line == before.line or before.text in OPEN_END:
        return False
    if token.text in CONSTRUCTOR_START:
        return not _takes_constructor(code, keyword, position)
    return token.text not in CONTINUES


def find_undocumented(source: str) -> list[tuple[int, str]]:
    """Return (line, name) of each public class or function without KDoc."""
    tokens = tokenize(source)
    annotations = _annotations(tokens)
    places = [i for i, token in enumerate(tokens) if token.kind not in COMMENTS]
    code = [tokens[i] for i in places]
    scopes = [Scope(public=True)]
    findings = []
    for position, token in enumerate(code):
        scope = scopes[-1]
        if scope.body is not None and scope.depth == 0 and position > 0:
            if _ends_header(code, scope.keyword, position):
                scope.body = None
        if token.text == "{":
            # Only the body of a class, interface or object can hold public names.
            opens_body = scope.depth == 0 and scope.body is not None
            scopes.append(Scope(public=opens_body and scope.body))
            if opens_body:
                scope.body = None
        elif token.text == "}":
            if len(scopes) == 1:
                raise ValueError(f"line {token.line}: a brace closes nothing")
            scopes.pop()
        elif token.text in ("(", "["):
            scope.depth += 1
        elif token.text in (")", "]"):
            scope.depth -= 1
        elif token.text in KEYWORDS and scope.depth == 0:
            if _text(code, position - 1) == "::":
                continue
            name = _name(code, position)
            if name is None:
                continue
            documented, modifiers = _prefix(tokens, places[position], annotations)
            public = scope.public and not modifiers & HIDDEN
            if public and not documented:
                findings.append((token.line, name))
            if token.text != "fun":
                scope.body = public
                scope.keyword = position
    if len(scopes) != 1:
        raise ValueError("a brace is not closed")
    return findings


def check_folder(folder: Path) -> tuple[list[str], list[str]]:
    """Return the findings and the errors of one folder."""
    if not folder.is_dir():
        return [], [f"{folder.as_posix()}: no such folder"]
    files = sorted(path for path in folder.rglob("*") if path.suffix in SUFFIXES)
    if not files:
        return [], [f"{folder.as_posix()}: no Kotlin file"]
    findings = []
    errors = []
    for path in files:
        try:
            found = find_undocumented(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as error:
            errors.append(f"{path.as_posix()}: cannot read: {error}")
            continue
        findings += [f"{path.as_posix()}:{line}: {name}" for line, name in found]
    return findings, errors


def main(argv: Sequence[str] | None = None) -> int:
    """Check the folders, print what is found and return the exit code."""
    parser = argparse.ArgumentParser(description="Check for KDoc comments.")
    parser.add_argument("folders", nargs="+", type=Path, metavar="folder")
    args = parser.parse_args(argv)
    findings = []
    errors = []
    for folder in args.folders:
        found, failed = check_folder(folder)
        findings += found
        errors += failed
    for finding in findings:
        print(finding)
    for error in errors:
        print(f"error: {error}", file=sys.stderr)
    if errors:
        return 2
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
