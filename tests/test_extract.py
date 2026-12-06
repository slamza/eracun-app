"""extract_invoice_data with Gemini mocked. No network and no API key."""
from __future__ import annotations

import json

import pytest

import extract
from extract import ExtractionError
from tests.conftest import FIXTURES, load_fixture


class _Resp:
    def __init__(self, text: str):
        self.text = text


@pytest.fixture(autouse=True)
def _no_network_and_no_sleep(monkeypatch):
    monkeypatch.setattr(extract.time, "sleep", lambda *_a, **_k: None)
    monkeypatch.setattr(extract.genai, "Client", lambda api_key: object())


def _install(monkeypatch, handler):
    monkeypatch.setattr(extract, "_call_gemini", handler)


def test_missing_api_key():
    with pytest.raises(ExtractionError, match="API ključ"):
        extract.extract_invoice_data(b"%PDF", "")


def test_parses_fenced_fixture(monkeypatch):
    text = (FIXTURES / "gemini_fenced.txt").read_text(encoding="utf-8")
    calls = []

    def handler(client, model, pdf_bytes, prompt=extract.PROMPT):
        calls.append(model)
        return _Resp(text)

    _install(monkeypatch, handler)
    data = extract.extract_invoice_data(b"%PDF-1.4", "test-key")
    assert calls == ["gemini-2.5-flash"]
    assert data["invoice_id"] == "2026-1"
    assert data["supplier"]["oib"] == "12345678903"
    assert data["lines"][0]["line_amount"] == 80.0


def test_fills_missing_dates_and_replaces_invalid_customer(monkeypatch):
    payload = load_fixture("gemini_missing_dates.json")

    def handler(client, model, pdf_bytes, prompt=extract.PROMPT):
        return _Resp(json.dumps(payload))

    _install(monkeypatch, handler)
    default = {
        "oib": "10987654326",
        "name": "Uzorak Kupac d.o.o.",
        "street": "Primjer trg 2",
        "city": "Zagreb",
        "zip": "10000",
        "country": "HR",
    }
    data = extract.extract_invoice_data(b"%PDF", "test-key", default_customer=default)
    assert data["delivery_date"] == "2026-03-15"
    assert data["due_date"] == "2026-03-15"
    assert data["currency"] == "EUR"
    assert data["customer"] == default


def test_missing_customer_without_default_raises(monkeypatch):
    payload = load_fixture("gemini_missing_dates.json")

    def handler(client, model, pdf_bytes, prompt=extract.PROMPT):
        return _Resp(json.dumps(payload))

    _install(monkeypatch, handler)
    with pytest.raises(ExtractionError, match="Kupac nije pronađen"):
        extract.extract_invoice_data(b"%PDF", "test-key")


def test_invalid_json_raises(monkeypatch):
    def handler(client, model, pdf_bytes, prompt=extract.PROMPT):
        return _Resp("nije json")

    _install(monkeypatch, handler)
    with pytest.raises(ExtractionError, match="valjan JSON"):
        extract.extract_invoice_data(b"%PDF", "test-key")


def test_bruto_lines_are_reconciled_without_a_second_call(monkeypatch):
    payload = load_fixture("gemini_bruto.json")
    calls = []

    def handler(client, model, pdf_bytes, prompt=extract.PROMPT):
        calls.append(prompt)
        return _Resp(json.dumps(payload))

    _install(monkeypatch, handler)
    data = extract.extract_invoice_data(b"%PDF", "test-key")
    assert len(calls) == 1
    assert data["lines"][0]["line_amount"] == 80.0
    assert data["lines"][0]["unit_price"] == 40.0
    assert extract._check_invoice_math(data) == []


def test_correction_prompt_when_reconcile_cannot_fix(monkeypatch):
    bad = load_fixture("invoice_standard.json")
    bad["vat_groups"][0]["vat"] = 99
    good = load_fixture("invoice_standard.json")
    seen = []

    def handler(client, model, pdf_bytes, prompt=extract.PROMPT):
        seen.append(prompt)
        return _Resp(json.dumps(bad if len(seen) == 1 else good))

    _install(monkeypatch, handler)
    data = extract.extract_invoice_data(b"%PDF", "test-key")
    assert len(seen) == 2
    assert "MATEMATIČKE GREŠKE" in seen[1]
    assert data["vat_groups"][0]["vat"] == 20.0


def test_keeps_original_when_correction_is_not_json(monkeypatch):
    bad = load_fixture("invoice_standard.json")
    bad["vat_groups"][0]["vat"] = 99
    texts = iter([json.dumps(bad), "još uvijek nije json"])

    def handler(client, model, pdf_bytes, prompt=extract.PROMPT):
        return _Resp(next(texts))

    _install(monkeypatch, handler)
    data = extract.extract_invoice_data(b"%PDF", "test-key")
    assert data["vat_groups"][0]["vat"] == 99


def test_falls_back_to_next_model(monkeypatch):
    good = json.dumps(load_fixture("invoice_standard.json"))

    def handler(client, model, pdf_bytes, prompt=extract.PROMPT):
        if model == "gemini-2.5-flash":
            raise RuntimeError("model gone")
        return _Resp(good)

    _install(monkeypatch, handler)
    data = extract.extract_invoice_data(b"%PDF", "test-key")
    assert data["invoice_id"] == "2026-1"


def test_retries_transient_error_then_succeeds(monkeypatch):
    good = json.dumps(load_fixture("invoice_standard.json"))
    state = {"n": 0}

    def handler(client, model, pdf_bytes, prompt=extract.PROMPT):
        state["n"] += 1
        if state["n"] == 1:
            raise RuntimeError("503 unavailable")
        return _Resp(good)

    _install(monkeypatch, handler)
    data = extract.extract_invoice_data(b"%PDF", "test-key", model="gemini-2.5-flash")
    assert state["n"] == 2
    assert data["invoice_id"] == "2026-1"


def test_all_models_fail(monkeypatch):
    def handler(client, model, pdf_bytes, prompt=extract.PROMPT):
        raise RuntimeError("offline")

    _install(monkeypatch, handler)
    with pytest.raises(ExtractionError, match="nedostupni"):
        extract.extract_invoice_data(b"%PDF", "test-key")


def test_has_text_layer(monkeypatch, tmp_path):
    def run(cmd, **kwargs):
        return type("R", (), {"stdout": "x" * 60})()

    monkeypatch.setattr(extract.subprocess, "run", run)
    assert extract.has_text_layer(b"%PDF") is True

    def short(cmd, **kwargs):
        return type("R", (), {"stdout": "hi"})()

    monkeypatch.setattr(extract.subprocess, "run", short)
    assert extract.has_text_layer(b"%PDF") is False

    def missing(cmd, **kwargs):
        raise FileNotFoundError(cmd[0])

    monkeypatch.setattr(extract.subprocess, "run", missing)
    assert extract.has_text_layer(b"%PDF") is False

    def timed_out(cmd, **kwargs):
        raise extract.subprocess.TimeoutExpired(cmd, 10)

    monkeypatch.setattr(extract.subprocess, "run", timed_out)
    assert extract.has_text_layer(b"%PDF") is False
