"""Offline tests for text extraction in the agenda source script (ticket L324, A2).

These tests import or call pypdf, which L141 (#164) puts in the ``connectors``
extra at version 7.2.0 (PM_RULINGS_AI_T-014_pypdf_r2.md). Each one is skipped
when pypdf is not installed: it runs when pypdf is on dev and input 43 is
installed. Every PDF is made up in this file, so a pass shows the behavior over
tiny synthetic PDFs only. Any real network connection fails the test.
"""

import importlib.util
import socket
import sys
from pathlib import Path

import pytest

CONNECTORS = Path(__file__).resolve().parent.parent
SCRIPT = CONNECTORS / "validate_agenda_source.py"
SKIP_REASON = "runs when pypdf is on dev and input 43 is installed"


def load_script():
    """Import the script from its file."""
    spec = importlib.util.spec_from_file_location("validate_agenda_source", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


script = load_script()


def refuse_network(*args, **kwargs):
    """Fail any attempt to reach the network."""
    raise AssertionError("a test tried to use the network")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Block real connections and name lookups in every test."""
    monkeypatch.setattr(socket.socket, "connect", refuse_network)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse_network)
    monkeypatch.setattr(socket, "create_connection", refuse_network)
    monkeypatch.setattr(socket, "getaddrinfo", refuse_network)


def make_pdf(text):
    """Build a one-page PDF. With text, a content stream shows it.

    The text must be plain ASCII with no parenthesis or backslash.
    """
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET" if text else ""
    page = (
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>"
    )
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        page,
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = "%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n"
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
    out += f"startxref\n{xref}\n%%EOF\n"
    return out.encode("latin-1")


def test_a_synthetic_text_pdf_is_extracted():
    """A PDF with text gives that text and the class 'text'."""
    pytest.importorskip("pypdf", reason=SKIP_REASON)
    data = make_pdf("SYNTHETIC agenda words")
    assert "SYNTHETIC agenda words" in script.extract_text(data)
    kind, text = script.classify_document(data, script.extract_text)
    assert kind == "text"
    assert "SYNTHETIC" in text


def test_a_synthetic_scanned_pdf_is_listed_as_needing_ocr():
    """A PDF with no text at all is 'needs_ocr' and has no text."""
    pytest.importorskip("pypdf", reason=SKIP_REASON)
    data = make_pdf("")
    kind, text = script.classify_document(data, script.extract_text)
    assert (kind, text) == ("needs_ocr", "")


def test_a_corrupt_pdf_is_counted_as_extraction_failed():
    """Bytes that start like a PDF but cannot be read are 'extraction_failed'."""
    pytest.importorskip("pypdf", reason=SKIP_REASON)
    data = b"%PDF-1.4 SYNTHETIC corrupt bytes with no objects"
    kind, text = script.classify_document(data, script.extract_text)
    assert (kind, text) == ("extraction_failed", "")


def test_a_file_that_is_not_a_pdf_is_extraction_failed():
    """A body that does not start with the PDF marker is refused as unreadable."""
    pytest.importorskip("pypdf", reason=SKIP_REASON)
    data = b"<html>SYNTHETIC page</html>"
    assert script.classify_document(data, script.extract_text) == (
        "extraction_failed",
        "",
    )


def test_a_pdf_with_too_many_pages_is_extraction_failed(monkeypatch):
    """A PDF over the page limit is refused, not read."""
    pytest.importorskip("pypdf", reason=SKIP_REASON)
    monkeypatch.setattr(script, "MAX_PAGES", 0)
    data = make_pdf("SYNTHETIC agenda words")
    assert script.classify_document(data, script.extract_text) == (
        "extraction_failed",
        "",
    )


def test_a_pdf_that_takes_too_long_is_extraction_failed(monkeypatch):
    """A PDF whose reading passes the time limit is refused."""
    pytest.importorskip("pypdf", reason=SKIP_REASON)
    monkeypatch.setattr(script, "MAX_EXTRACT_SECONDS", -1.0)
    data = make_pdf("SYNTHETIC agenda words")
    assert script.classify_document(data, script.extract_text) == (
        "extraction_failed",
        "",
    )
