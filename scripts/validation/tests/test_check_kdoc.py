# Enforcement: pytest runs this file and Ruff checks it, both in the Python job of CI;
# review is the check until the first run.
"""Tests for the KDoc check in ``scripts/validation``.

Each test fails under the defect it names: a public class or function without KDoc
that gets through, or something else that gets named. The script is loaded by its
path, so the tests do not depend on how pytest sets up imports.
"""

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "check_kdoc.py"
spec = importlib.util.spec_from_file_location("check_kdoc", SCRIPT)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


def names(source: str) -> list[str]:
    """Return the names the check finds in the source."""
    return [name for _, name in checker.find_undocumented(source)]


def run(folder: Path, source: str, file_name: str = "Sample.kt") -> int:
    """Write one Kotlin file into the folder and return the check's exit code."""
    (folder / file_name).write_text(source, encoding="utf-8")
    return checker.main([str(folder)])


def test_function_without_kdoc_is_named_with_file_and_line(tmp_path, capsys) -> None:
    """Fail when a public function without KDoc passes or is not located."""
    assert run(tmp_path, "package sample\n\nfun hello() {}\n") == 1
    path = (tmp_path / "Sample.kt").as_posix()
    assert capsys.readouterr().out == f"{path}:3: hello\n"


def test_function_with_kdoc_passes(tmp_path, capsys) -> None:
    """Fail when a documented public function is named."""
    assert run(tmp_path, "package sample\n\n/** Says hello. */\nfun hello() {}\n") == 0
    assert capsys.readouterr().out == ""


def test_hidden_declarations_are_not_named() -> None:
    """Fail when what is not public is named, or hides what follows it."""
    source = """
private fun a() {}

internal class B

protected fun c() {}

private class D {
    fun e() {}

    class F
}

fun g() {}
"""
    assert names(source) == ["g"]


def test_every_kind_of_class_and_function_is_named() -> None:
    """Fail when a kind of class or function gets through without KDoc."""
    source = """
class Plain
interface Port
object Single
enum class Color { RED, GREEN }
data class Point(val x: Int)
sealed interface Shape
data object Empty
annotation class Marked

@JvmInline
value class Id(val raw: String)

fun interface Call {
    fun run()
}

/** Holds the rest. */
class Holder {
    companion object

    override fun toString(): String = "holder"
}

@Composable
fun Screen() {}

fun <T : Any> List<T>.second(): T = this[1]

suspend fun load() {}
"""
    assert names(source) == [
        "Plain",
        "Port",
        "Single",
        "Color",
        "Point",
        "Shape",
        "Empty",
        "Marked",
        "Id",
        "Call",
        "run",
        "Companion",
        "toString",
        "Screen",
        "second",
        "load",
    ]


def test_kdoc_before_annotations_counts() -> None:
    """Fail when annotations between KDoc and its function hide the KDoc."""
    source = """
/** Shows the screen. */
@Composable
@Suppress(
    "LongMethod",
    "MagicNumber",
)
fun Screen() {}
"""
    assert names(source) == []


def test_other_comments_are_not_kdoc() -> None:
    """Fail when a line or block comment is taken for KDoc."""
    assert names("// A line comment.\nfun a() {}\n") == ["a"]
    assert names("/* A block comment. */\nfun b() {}\n") == ["b"]
    assert names("/**/\nfun c() {}\n") == ["c"]
    assert names("/** Doc. */\n// Between the two.\nfun d() {}\n") == ["d"]


def test_what_is_no_public_declaration_is_not_named() -> None:
    """Fail when a word or brace that declares nothing public is taken to do so."""
    source = '''
/** Holds a name. */
class Holder(val name: String) {
    constructor() : this("none")

    /** Reads it. */
    fun read(): String {
        fun local() = name
        class Inside
        return local()
    }
}

typealias Name = String

// fun inComment() {}
/* class InComment { /* nested */ } */
val text = "fun inString() { class X"
val raw = """
fun inRawString() {
"""
val open = '{'
val template = "${listOf("}").size} fun x() {"
val kind = Holder::class
val add = fun(a: Int, b: Int) = a + b
val job = object : Runnable {
    override fun run() {}
}
val step = { fun inLambda() {} }

/** Kinds. */
enum class Kind {
    ONE {
        override fun label() = "one"
    },
    ;

    /** Names the kind. */
    abstract fun label(): String
}

fun after() {}
'''
    assert names(source) == ["after"]


def test_class_without_a_body_does_not_take_the_next_braces() -> None:
    """Fail when a function body after a bodiless class is read as its body."""
    source = """
/** Marks. */
class Marker

/** Builds. */
private fun build() {
    fun local() {}
}
"""
    assert names(source) == []


def test_kts_file_names_its_function_and_not_one_in_a_lambda(tmp_path, capsys) -> None:
    """Fail when a ``.kts`` file is skipped or a function in a lambda is named."""
    source = "plugins {\n    fun inner() = 1\n}\n\nfun outer() = 2\n"
    assert run(tmp_path, source, "build.gradle.kts") == 1
    path = (tmp_path / "build.gradle.kts").as_posix()
    assert capsys.readouterr().out == f"{path}:5: outer\n"


def test_missing_folder_and_folder_without_kotlin_fail(tmp_path) -> None:
    """Fail when a run that checked nothing passes."""
    assert checker.main([str(tmp_path / "absent")]) == 2
    (tmp_path / "notes.txt").write_text("no Kotlin", encoding="utf-8")
    assert checker.main([str(tmp_path)]) == 2


def test_file_that_cannot_be_read_fails(tmp_path) -> None:
    """Fail when a file that the check cannot read to its end passes."""
    assert run(tmp_path, "/* never closed\nfun a() {}\n") == 2


def test_constructor_after_parameters_or_a_supertype_is_the_outer_one() -> None:
    """Fail when a nested header that has one of them takes the next constructor."""
    parameters = """
/** Outer. */
class Outer() {
    /** Nested. */
    class Nested(val a: Int)

    constructor(x: Int) : this() {
        fun local() = x
    }
}
"""
    supertype = """
/** Base. */
open class Base

/** Outer. */
class Outer() {
    /** Nested. */
    class Nested : Base()

    private constructor(x: Int) : this() {
        fun local() = x
    }
}
"""
    assert names(parameters) == []
    assert names(supertype) == []


def test_constructor_after_an_object_is_the_outer_one() -> None:
    """Fail when an object or companion object takes the next constructor."""
    named = """
/** Outer. */
class Outer() {
    /** Tag. */
    object Tag

    constructor(x: Int) : this() {
        fun local() = x
    }
}
"""
    companion = """
/** Outer. */
class Outer() {
    /** Shared. */
    companion object

    constructor(x: Int) : this() {
        fun local() = x
    }
}
"""
    assert names(named) == []
    assert names(companion) == []


def test_bare_class_keeps_the_constructor_on_the_next_line() -> None:
    """Fail when a bare class, generic or not, loses its own constructor."""
    plain = """
/** Outer. */
class Outer {
    /** Nested. */
    class Nested
    constructor(val x: Int) {
        fun inner() = x
    }
}
"""
    generic = """
/** Outer. */
class Outer {
    /** Nested. */
    class Nested<T : Any>
    constructor(val x: T) {
        fun inner() = x
    }
}
"""
    assert names(plain) == ["inner"]
    assert names(generic) == ["inner"]
