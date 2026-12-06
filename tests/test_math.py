"""Amount and VAT checks, plus the bruto-to-neto reconciliation."""
from __future__ import annotations

import copy

import extract


def _group(base, vat, pct):
    return {"base": base, "vat": vat, "pct": pct}


def _line(amount, pct):
    return {"line_amount": amount, "vat_pct": pct}


def test_math_accepts_matching_invoice(invoice_standard):
    assert extract._check_invoice_math(invoice_standard) == []


def test_math_empty_lines_or_groups_are_skipped():
    assert extract._check_invoice_math({"lines": [], "vat_groups": [_group(1, 0.25, 25)]}) == []
    assert extract._check_invoice_math({"lines": [_line(1, 25)], "vat_groups": []}) == []


def test_math_line_total_tolerance():
    data = {
        "lines": [_line(10.02, 25)],
        "vat_groups": [_group(10.00, 2.50, 25)],
    }
    assert extract._check_invoice_math(data) == []
    data["lines"][0]["line_amount"] = 10.03
    errors = extract._check_invoice_math(data)
    assert any("Suma line_amount" in e and "10.03" in e for e in errors)
    assert any("Stopa 25.0%" in e for e in errors)


def test_math_vat_amount_tolerance():
    ok = {"lines": [_line(10, 25)], "vat_groups": [_group(10, 2.55, 25)]}
    assert extract._check_invoice_math(ok) == []
    bad = {"lines": [_line(10, 25)], "vat_groups": [_group(10, 2.56, 25)]}
    errors = extract._check_invoice_math(bad)
    assert any("2.56" in e for e in errors)


def test_math_per_rate_mismatch_even_when_totals_match():
    data = {
        "lines": [_line(50, 25), _line(50, 5)],
        "vat_groups": [_group(80, 20, 25), _group(20, 1, 5)],
    }
    errors = extract._check_invoice_math(data)
    assert any("Stopa 25.0%" in e for e in errors)
    assert not any("Suma line_amount" in e for e in errors)


def test_reconcile_converts_gross_lines_and_fixes_last_line_rounding():
    data = {
        "lines": [
            {"line_amount": 6.20, "qty": 1, "vat_pct": 25, "unit_price": 6.20},
            {"line_amount": 6.30, "qty": 1, "vat_pct": 25, "unit_price": 6.30},
        ],
        "vat_groups": [_group(10.00, 2.50, 25)],
    }
    assert extract._check_invoice_math(data)
    assert extract._try_reconcile_bruto_to_neto(data) is True
    assert data["lines"][0]["line_amount"] == 4.96
    assert data["lines"][1]["line_amount"] == 5.04
    assert data["lines"][0]["unit_price"] == 4.96
    assert extract._check_invoice_math(data) == []


def test_reconcile_refuses_inconsistent_vat_group():
    data = {
        "lines": [_line(12.50, 25)],
        "vat_groups": [_group(10, 9.99, 25)],
    }
    snapshot = copy.deepcopy(data)
    assert extract._try_reconcile_bruto_to_neto(data) is False
    assert data == snapshot


def test_reconcile_leaves_net_lines_alone(invoice_standard):
    before = copy.deepcopy(invoice_standard["lines"])
    assert extract._try_reconcile_bruto_to_neto(invoice_standard) is False
    assert invoice_standard["lines"] == before


def test_customer_oib_rules():
    assert extract._is_valid_customer({"oib": "12345678903"})
    assert extract._is_valid_customer({"oib": "123 456 789 03"})
    assert extract._is_valid_customer({"oib": "HR12345678903"})
    assert not extract._is_valid_customer({"oib": "123"})
    assert not extract._is_valid_customer({"oib": 12345678903})
    assert not extract._is_valid_customer(None)
    assert not extract._is_valid_customer("12345678903")


def test_strip_json_markdown():
    assert extract._strip_json_markdown('  {"a": 1}  ') == '{"a": 1}'
    fenced = '```json\n{"a": 1}\n```'
    assert extract._strip_json_markdown(fenced) == '{"a": 1}'
    assert extract._strip_json_markdown("```\n{\"a\": 1}\n```") == '{"a": 1}'
    broken = "```json\n{}"
    assert extract._strip_json_markdown(broken) == broken
