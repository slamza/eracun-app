"""App helpers: ZIP intake and validation shown next to a converted invoice."""
from __future__ import annotations

import io
import zipfile

import app
from tests.conftest import load_fixture


class _Upload(io.BytesIO):
    def __init__(self, name: str, data: bytes):
        super().__init__(data)
        self.name = name


class _Progress:
    def progress(self, *_args, **_kwargs):
        return None


def test_collect_pdfs_from_zip_skips_junk():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("racuni/a.PDF", b"%PDF-a")
        archive.writestr("__MACOSX/a.pdf", b"junk")
        archive.writestr("biljeska.txt", b"nije pdf")
    upload = _Upload("paket.ZIP", buf.getvalue())
    pdfs = app._collect_pdfs([upload, _Upload("jedan.pdf", b"%PDF-b"), _Upload("slika.png", b"nope")])
    assert pdfs == [("a.PDF", b"%PDF-a"), ("jedan.pdf", b"%PDF-b")]


def test_process_attaches_validation_and_summary(monkeypatch):
    monkeypatch.setattr(app.st, "progress", lambda *_a, **_k: _Progress())
    monkeypatch.setattr(app, "extract_invoice_data", lambda *_a, **_k: load_fixture("invoice_standard.json"))
    results = app._process([("racun.pdf", b"%PDF")], "test-key", embed_pdf=False)
    assert results[0]["error"] is None
    assert results[0]["xml"].startswith("<?xml")
    names = [c["name"] for c in results[0]["validation"]["checks"]]
    assert names == ["UBL 2.1 XSD", "EN 16931", "HR CIUS"]
    label = app._validation_label(results[0]["validation"])
    assert "UBL 2.1 XSD OK" in label
    assert "EN 16931 OK" in label
    assert "HR CIUS" in label and "greške" in label

    frame = app._summary_df(results)
    assert list(frame["Validacija"]) == [label]
    assert frame.loc[0, "Status"] == "OK"
    assert frame.loc[0, "Broj računa"] == "2026-1"

    archive = zipfile.ZipFile(io.BytesIO(app._build_zip(results, frame)))
    assert "racun.xml" in archive.namelist()
    summary = archive.read("sazetak.csv").decode("utf-8-sig")
    assert "Validacija" in summary.splitlines()[0]


def test_summary_error_row_has_no_validation_label():
    frame = app._summary_df([
        {"name": "lose.pdf", "xml": None, "data": None, "error": "matematika ne štima"},
    ])
    assert frame.loc[0, "Status"] == "GREŠKA"
    assert frame.loc[0, "Validacija"] == ""
    assert "matematika" in frame.loc[0, "Napomena"]
