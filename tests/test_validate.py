"""XSD, EN 16931 and HR CIUS validation. Schemas are local; no network."""
from __future__ import annotations

import copy
import socket

from lxml import etree

from generate_xml import build_invoice_xml
from validate_xml import EN_NAME, HR_NAME, XSD_NAME, validate_invoice_xml

CAC = "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
CBC = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"

PLUGIN_XSLT = """<?xml version="1.0" encoding="UTF-8"?>
<xsl:stylesheet version="2.0"
  xmlns:xsl="http://www.w3.org/1999/XSL/Transform"
  xmlns:svrl="http://purl.oclc.org/dsdl/svrl">
  <xsl:template match="/">
    <svrl:schematron-output>
      <svrl:failed-assert id="PLUGIN-1" flag="fatal">
        <svrl:text>plug-in fired</svrl:text>
      </svrl:failed-assert>
    </svrl:schematron-output>
  </xsl:template>
</xsl:stylesheet>
"""


def _by_name(report, name):
    return next(c for c in report.checks if c.name == name)


def _ids(messages):
    found = set()
    for msg in messages:
        if msg.startswith("[") and "]" in msg:
            found.add(msg[1:msg.index("]")])
    return found


def _with_hr_required_fields(xml: str) -> str:
    """Add the operator contact and a real KPD code the official list accepts."""
    root = etree.fromstring(xml.encode("utf-8"))
    ns = {"cac": CAC, "cbc": CBC}
    supplier = root.find("cac:AccountingSupplierParty", ns)
    contact = etree.Element(f"{{{CAC}}}SellerContact")
    etree.SubElement(contact, f"{{{CBC}}}ID").text = "10203040509"
    etree.SubElement(contact, f"{{{CBC}}}Name").text = "Operater Primjer"
    supplier.find("cac:Party", ns).addnext(contact)
    for item in root.findall(".//cac:Item", ns):
        tax = item.find("cac:ClassifiedTaxCategory", ns)
        classification = etree.Element(f"{{{CAC}}}CommodityClassification")
        code = etree.SubElement(classification, f"{{{CBC}}}ItemClassificationCode")
        code.set("listID", "CG")
        code.text = "62.10.11"
        tax.addprevious(classification)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8").decode("utf-8")


def test_generated_invoice_passes_xsd_and_en16931(invoice_standard):
    report = validate_invoice_xml(build_invoice_xml(invoice_standard))
    xsd = _by_name(report, XSD_NAME)
    en = _by_name(report, EN_NAME)
    hr = _by_name(report, HR_NAME)
    assert xsd.status == "pass"
    assert en.status == "pass"
    assert en.messages == []
    warning_text = " ".join(en.warnings)
    assert "UBL-CR-004" in warning_text
    assert "UBL-CR-005" in warning_text
    assert "UBL-CR-006" in warning_text
    assert hr.status == "fail"
    assert _ids(hr.messages) == {"HR-BR-9", "HR-BR-37", "HR-BR-25"}
    assert report.ok is False


def test_multi_rate_invoice_passes_en16931(invoice_multi):
    report = validate_invoice_xml(build_invoice_xml(invoice_multi))
    assert _by_name(report, XSD_NAME).status == "pass"
    assert _by_name(report, EN_NAME).status == "pass"
    hr = _by_name(report, HR_NAME)
    assert hr.messages.count(next(m for m in hr.messages if "HR-BR-25" in m)) >= 1
    assert sum("HR-BR-25" in m for m in hr.messages) == 3


def test_hr_cius_passes_when_operator_and_kpd_are_present(invoice_standard):
    xml = _with_hr_required_fields(build_invoice_xml(invoice_standard))
    report = validate_invoice_xml(xml)
    assert [c.status for c in report.checks] == ["pass", "pass", "pass"]
    assert report.ok is True
    assert report.to_dict()["ok"] is True


def test_wrong_payable_amount_fails_br_co_16(invoice_standard):
    xml = build_invoice_xml(invoice_standard).replace(
        '<cbc:PayableAmount currencyID="EUR">100.00</cbc:PayableAmount>',
        '<cbc:PayableAmount currencyID="EUR">1.00</cbc:PayableAmount>',
    )
    report = validate_invoice_xml(xml)
    en = _by_name(report, EN_NAME)
    assert _by_name(report, XSD_NAME).status == "pass"
    assert en.status == "fail"
    assert any("BR-CO-16" in m for m in en.messages)


def test_not_well_formed_skips_schematron():
    report = validate_invoice_xml("<Invoice>")
    assert _by_name(report, XSD_NAME).status == "fail"
    assert _by_name(report, EN_NAME).status == "skipped"
    assert _by_name(report, HR_NAME).status == "skipped"


def test_xsd_invalid_skips_schematron(invoice_standard):
    xml = build_invoice_xml(invoice_standard).replace(
        "<cbc:InvoiceTypeCode>380</cbc:InvoiceTypeCode>",
        "<cbc:InvoiceTypeCode><cbc:NotAnElement/></cbc:InvoiceTypeCode>",
    )
    report = validate_invoice_xml(xml)
    assert _by_name(report, XSD_NAME).status == "fail"
    assert _by_name(report, EN_NAME).status == "skipped"
    assert _by_name(report, HR_NAME).status == "skipped"


def test_empty_element_is_reported_by_hr_cius(invoice_copy):
    invoice_copy["supplier"]["street"] = ""
    report = validate_invoice_xml(build_invoice_xml(invoice_copy))
    hr = _by_name(report, HR_NAME)
    assert "HR-BR-33" in _ids(hr.messages)


def test_hr_xslt_can_be_replaced(monkeypatch, tmp_path, invoice_standard):
    xslt = tmp_path / "custom.xslt"
    xslt.write_text(PLUGIN_XSLT, encoding="utf-8")
    monkeypatch.setenv("ERACUN_HR_CIUS_XSLT", str(xslt))
    report = validate_invoice_xml(build_invoice_xml(invoice_standard))
    hr = _by_name(report, HR_NAME)
    assert hr.status == "fail"
    assert any("plug-in fired" in m for m in hr.messages)
    assert _by_name(report, EN_NAME).status == "pass"


def test_missing_hr_override_is_skipped(monkeypatch, tmp_path, invoice_standard):
    monkeypatch.setenv("ERACUN_HR_CIUS_XSLT", str(tmp_path / "missing.xslt"))
    report = validate_invoice_xml(build_invoice_xml(invoice_standard))
    hr = _by_name(report, HR_NAME)
    assert hr.status == "skipped"
    assert hr.messages


def test_validation_does_not_open_a_network_connection(monkeypatch, invoice_standard):
    def blocked(*_args, **_kwargs):
        raise AssertionError("validation tried to use the network")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    report = validate_invoice_xml(build_invoice_xml(copy.deepcopy(invoice_standard)))
    assert _by_name(report, XSD_NAME).status == "pass"
    assert _by_name(report, EN_NAME).status == "pass"
