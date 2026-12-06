"""UBL generation from structured invoice dicts."""
from __future__ import annotations

import base64
import copy
import json
import sys
import xml.etree.ElementTree as ET

import pytest

import generate_xml
from generate_xml import build_invoice_xml

INV = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
CBC = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
CAC = "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"


def _text(root, path: str) -> str:
    node = root.find(path)
    assert node is not None, path
    return node.text or ""


def test_builds_amounts_parties_and_customization(invoice_standard):
    xml = build_invoice_xml(invoice_standard)
    root = ET.fromstring(xml)
    assert root.tag == f"{{{INV}}}Invoice"
    assert _text(root, f"{{{CBC}}}ID") == "2026-1"
    assert _text(root, f"{{{CBC}}}CustomizationID") == generate_xml.CUSTOMIZATION_ID
    assert _text(root, f"{{{CBC}}}ProfileID") == "P2"
    assert _text(root, f"{{{CBC}}}DocumentCurrencyCode") == "EUR"
    assert _text(root, f"{{{CBC}}}IssueTime") == "09:30:00"
    totals = root.find(f"{{{CAC}}}LegalMonetaryTotal")
    assert _text(totals, f"{{{CBC}}}LineExtensionAmount") == "80.00"
    assert _text(totals, f"{{{CBC}}}TaxExclusiveAmount") == "80.00"
    assert _text(totals, f"{{{CBC}}}TaxInclusiveAmount") == "100.00"
    assert _text(totals, f"{{{CBC}}}PayableAmount") == "100.00"
    tax = root.find(f"{{{CAC}}}TaxTotal")
    assert _text(tax, f"{{{CBC}}}TaxAmount") == "20.00"
    cat = tax.find(f"{{{CAC}}}TaxSubtotal/{{{CAC}}}TaxCategory")
    assert _text(cat, f"{{{CBC}}}ID") == "S"
    assert _text(cat, f"{{{CBC}}}Name") == "HR:PDV25"
    supplier = root.find(f"{{{CAC}}}AccountingSupplierParty")
    endpoint = supplier.find(f".//{{{CBC}}}EndpointID")
    assert endpoint.text == "12345678903"
    assert endpoint.get("schemeID") == "9934"
    assert "Izmišljena Tvrtka d.o.o." in xml
    assert "HR0610000000000000001" in xml
    assert "Primjer, nije stvarni račun" in xml


def test_multi_rate_categories(invoice_multi):
    root = ET.fromstring(build_invoice_xml(invoice_multi))
    percents = [
        el.text
        for el in root.findall(f".//{{{CAC}}}TaxSubtotal/{{{CAC}}}TaxCategory/{{{CBC}}}Percent")
    ]
    assert percents == ["25.00", "13.00", "5.00"]
    names = [
        el.text
        for el in root.findall(f".//{{{CAC}}}TaxSubtotal/{{{CAC}}}TaxCategory/{{{CBC}}}Name")
    ]
    assert names == ["HR:PDV25", "HR:PDV13", "HR:PDV5"]
    payable = root.find(f"{{{CAC}}}LegalMonetaryTotal/{{{CBC}}}PayableAmount")
    assert payable.text == "158.10"


def test_zero_vat_uses_category_z(invoice_copy):
    invoice_copy["lines"] = [
        {"name": "Oslobođeno", "qty": 1, "unit": "KGM", "unit_price": 10, "line_amount": 10, "vat_pct": 0}
    ]
    invoice_copy["vat_groups"] = [{"base": 10, "vat": 0, "pct": 0}]
    root = ET.fromstring(build_invoice_xml(invoice_copy))
    cat = root.find(f"{{{CAC}}}TaxTotal/{{{CAC}}}TaxSubtotal/{{{CAC}}}TaxCategory/{{{CBC}}}ID")
    assert cat.text == "Z"


def test_escapes_text_and_treats_none_string_as_empty(invoice_copy):
    invoice_copy["supplier"]["name"] = 'A & B <C> "D"'
    invoice_copy["supplier"]["street"] = "None"
    xml = build_invoice_xml(invoice_copy)
    assert "A &amp; B &lt;C&gt; &quot;D&quot;" in xml
    assert "<cbc:StreetName></cbc:StreetName>" in xml


def test_optional_blocks_and_fallbacks(invoice_copy):
    invoice_copy["due_date"] = None
    invoice_copy["delivery_date"] = ""
    invoice_copy.pop("currency")
    invoice_copy["period_start"] = "2026-03-01"
    invoice_copy["period_end"] = "2026-03-31"
    invoice_copy["payment_terms"] = "8 dana"
    invoice_copy["pdf_attachment"] = {"filename": "racun.pdf", "bytes": b"%PDF-1.4 demo"}
    xml = build_invoice_xml(invoice_copy)
    root = ET.fromstring(xml)
    assert _text(root, f"{{{CBC}}}DueDate") == "2026-03-15"
    assert _text(root, f"{{{CBC}}}DocumentCurrencyCode") == "EUR"
    assert "2026-03-01" in xml and "2026-03-31" in xml
    assert "8 dana" in xml
    encoded = base64.b64encode(b"%PDF-1.4 demo").decode("ascii")
    assert encoded in xml
    assert 'mimeCode="application/pdf"' in xml


def test_rejects_missing_field_and_bad_vat(invoice_copy):
    missing = copy.deepcopy(invoice_copy)
    del missing["lines"]
    with pytest.raises(ValueError, match="missing field: lines"):
        build_invoice_xml(missing)

    bad_vat = copy.deepcopy(invoice_copy)
    bad_vat["vat_groups"][0]["vat"] = 1
    with pytest.raises(ValueError, match="VAT group 25"):
        build_invoice_xml(bad_vat)

    bad_sum = copy.deepcopy(invoice_copy)
    bad_sum["lines"][0]["line_amount"] = 1
    with pytest.raises(ValueError, match="line totals"):
        build_invoice_xml(bad_sum)


def test_cli_roundtrip(invoice_standard, tmp_path, monkeypatch, capsys):
    src = tmp_path / "in.json"
    dst = tmp_path / "out.xml"
    src.write_text(json.dumps(invoice_standard), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["generate_xml.py", str(src), str(dst)])
    assert generate_xml.main() == 0
    assert dst.read_text(encoding="utf-8").startswith("<?xml")
    assert "OK" in capsys.readouterr().out

    monkeypatch.setattr(sys, "argv", ["generate_xml.py"])
    assert generate_xml.main() == 2
