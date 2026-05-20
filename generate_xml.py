#!/usr/bin/env python3
"""Generate HR e-Račun XML (UBL 2.1 / CIUS 2025) from a JSON invoice.

Usage:
    python3 generate_xml.py <input.json> <output.xml>

Or as a module:
    from generate_xml import build_invoice_xml
    xml_str = build_invoice_xml(invoice_dict)

Input schema — see example_input.json.
"""
from __future__ import annotations

import base64
import json
import sys
import uuid
from html import escape
from pathlib import Path

CUSTOMIZATION_ID = (
    "urn:cen.eu:en16931:2017#compliant"
    "#urn:mfin.gov.hr:cius-2025:1.0"
    "#conformant#urn:mfin.gov.hr:ext-2025:1.0"
)


def _e(s) -> str:
    """Escape for XML. Treats None and 'None' as empty string."""
    if s is None:
        return ""
    s = str(s)
    if s == "None":
        return ""
    return escape(s, quote=True)


def _validate(inv: dict) -> list[str]:
    errors: list[str] = []
    for f in ("invoice_id", "issue_date", "delivery_date", "supplier", "customer", "lines", "vat_groups"):
        if f not in inv:
            errors.append(f"missing field: {f}")
    if errors:
        return errors

    cur = inv.get("currency", "EUR")

    sum_lines = round(sum(float(l["line_amount"]) for l in inv["lines"]), 2)
    sum_base = round(sum(float(g["base"]) for g in inv["vat_groups"]), 2)
    sum_vat = round(sum(float(g["vat"]) for g in inv["vat_groups"]), 2)

    if abs(sum_lines - sum_base) > 0.02:
        errors.append(
            f"line totals ({sum_lines:.2f}) do not match VAT base totals ({sum_base:.2f})"
        )

    for g in inv["vat_groups"]:
        base = float(g["base"])
        vat = float(g["vat"])
        pct = float(g["pct"])
        expected = round(base * pct / 100, 2)
        if abs(expected - vat) > 0.05:
            errors.append(
                f"VAT group {pct}%: base {base:.2f} × {pct}% = {expected:.2f}, but got {vat:.2f}"
            )

    return errors


def _party(role: str, p: dict) -> str:
    """Build AccountingSupplierParty or AccountingCustomerParty."""
    contact = ""
    if p.get("email") or p.get("phone"):
        contact = f"""
      <cac:Contact>{f'<cbc:Name>{_e(p.get("contact_name", ""))}</cbc:Name>' if p.get('contact_name') else ''}{f'<cbc:Telephone>{_e(p["phone"])}</cbc:Telephone>' if p.get('phone') else ''}{f'<cbc:ElectronicMail>{_e(p["email"])}</cbc:ElectronicMail>' if p.get('email') else ''}</cac:Contact>"""

    return f"""  <cac:{role}>
    <cac:Party>
      <cbc:EndpointID schemeID="9934">{_e(p['oib'])}</cbc:EndpointID>
      <cac:PartyIdentification>
        <cbc:ID>9934:{_e(p['oib'])}</cbc:ID>
      </cac:PartyIdentification>
      <cac:PartyName>
        <cbc:Name>{_e(p['name'])}</cbc:Name>
      </cac:PartyName>
      <cac:PostalAddress>
        <cbc:StreetName>{_e(p.get('street', ''))}</cbc:StreetName>
        <cbc:CityName>{_e(p.get('city', ''))}</cbc:CityName>
        <cbc:PostalZone>{_e(p.get('zip', ''))}</cbc:PostalZone>
        <cac:AddressLine>
          <cbc:Line>{_e(p.get('street', ''))}, {_e(p.get('zip', ''))} {_e(p.get('city', ''))}</cbc:Line>
        </cac:AddressLine>
        <cac:Country>
          <cbc:IdentificationCode>{_e(p.get('country', 'HR'))}</cbc:IdentificationCode>
        </cac:Country>
      </cac:PostalAddress>
      <cac:PartyTaxScheme>
        <cbc:CompanyID>HR{_e(p['oib'])}</cbc:CompanyID>
        <cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme>
      </cac:PartyTaxScheme>
      <cac:PartyLegalEntity>
        <cbc:RegistrationName>{_e(p['name'])}</cbc:RegistrationName>
        <cbc:CompanyID>{_e(p['oib'])}</cbc:CompanyID>
      </cac:PartyLegalEntity>{contact}
    </cac:Party>
  </cac:{role}>"""


def _line(idx: int, line: dict, currency: str) -> str:
    vat_pct = float(line["vat_pct"])
    cat_id = "Z" if vat_pct == 0 else "S"
    return f"""  <cac:InvoiceLine>
    <cbc:ID>{idx}</cbc:ID>
    <cbc:InvoicedQuantity unitCode="{_e(line.get('unit', 'H87'))}">{float(line['qty']):.3f}</cbc:InvoicedQuantity>
    <cbc:LineExtensionAmount currencyID="{currency}">{float(line['line_amount']):.2f}</cbc:LineExtensionAmount>
    <cac:Item>
      <cbc:Name>{_e(line['name'])}</cbc:Name>
      <cac:ClassifiedTaxCategory>
        <cbc:ID>{cat_id}</cbc:ID>
        <cbc:Name>HR:PDV{int(vat_pct)}</cbc:Name>
        <cbc:Percent>{vat_pct:.2f}</cbc:Percent>
        <cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme>
      </cac:ClassifiedTaxCategory>
    </cac:Item>
    <cac:Price>
      <cbc:PriceAmount currencyID="{currency}">{float(line['unit_price']):.4f}</cbc:PriceAmount>
      <cbc:BaseQuantity unitCode="{_e(line.get('unit', 'H87'))}">1</cbc:BaseQuantity>
    </cac:Price>
  </cac:InvoiceLine>"""


def _tax_subtotal(g: dict, currency: str) -> str:
    pct = float(g["pct"])
    cat_id = "Z" if pct == 0 else "S"
    return f"""    <cac:TaxSubtotal>
      <cbc:TaxableAmount currencyID="{currency}">{float(g['base']):.2f}</cbc:TaxableAmount>
      <cbc:TaxAmount currencyID="{currency}">{float(g['vat']):.2f}</cbc:TaxAmount>
      <cac:TaxCategory>
        <cbc:ID>{cat_id}</cbc:ID>
        <cbc:Name>HR:PDV{int(pct)}</cbc:Name>
        <cbc:Percent>{pct:.2f}</cbc:Percent>
        <cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme>
      </cac:TaxCategory>
    </cac:TaxSubtotal>"""


def build_invoice_xml(inv: dict) -> str:
    """Build a UBL 2.1 / HR CIUS 2025 Invoice XML from a dict.

    Raises ValueError if validation fails.
    """
    errs = _validate(inv)
    if errs:
        raise ValueError("Invoice validation failed:\n  - " + "\n  - ".join(errs))

    currency = inv.get("currency") or "EUR"
    type_code = inv.get("invoice_type_code") or "380"
    issue_time = inv.get("issue_time") or "00:00:00"
    # Use `or` (not `.get(default)`) so null/empty values also fall back.
    issue_date = inv["issue_date"]
    due_date = inv.get("due_date") or issue_date
    inv["delivery_date"] = inv.get("delivery_date") or issue_date

    total_base = round(sum(float(g["base"]) for g in inv["vat_groups"]), 2)
    total_vat = round(sum(float(g["vat"]) for g in inv["vat_groups"]), 2)
    total_incl = round(total_base + total_vat, 2)

    subtotals = "\n".join(_tax_subtotal(g, currency) for g in inv["vat_groups"])
    lines = "\n".join(_line(i + 1, ln, currency) for i, ln in enumerate(inv["lines"]))

    note_xml = f"<cbc:Note>{_e(inv['note'])}</cbc:Note>" if inv.get("note") else ""

    delivery_xml = (
        f"""  <cac:Delivery>
    <cbc:ActualDeliveryDate>{inv['delivery_date']}</cbc:ActualDeliveryDate>
  </cac:Delivery>"""
    )

    payment_means_xml = ""
    if inv.get("payment_means_code"):
        pm = inv["payment_means_code"]
        pid = inv.get("payment_id", inv["invoice_id"])
        iban_xml = ""
        if inv.get("iban"):
            iban_xml = f"""
    <cac:PayeeFinancialAccount>
      <cbc:ID>{_e(inv['iban'])}</cbc:ID>
    </cac:PayeeFinancialAccount>"""
        payment_means_xml = f"""  <cac:PaymentMeans>
    <cbc:PaymentMeansCode>{_e(pm)}</cbc:PaymentMeansCode>
    <cbc:PaymentID>{_e(pid)}</cbc:PaymentID>{iban_xml}
  </cac:PaymentMeans>"""

    payment_terms_xml = ""
    if inv.get("payment_terms"):
        payment_terms_xml = f"""  <cac:PaymentTerms>
    <cbc:Note>{_e(inv['payment_terms'])}</cbc:Note>
  </cac:PaymentTerms>"""

    period_xml = ""
    if inv.get("period_start") and inv.get("period_end"):
        period_xml = f"""  <cac:InvoicePeriod>
    <cbc:StartDate>{inv['period_start']}</cbc:StartDate>
    <cbc:EndDate>{inv['period_end']}</cbc:EndDate>
  </cac:InvoicePeriod>"""

    # Optional PDF attachment (base64 inside AdditionalDocumentReference).
    # Pass via inv["pdf_attachment"] = {"filename": "x.pdf", "bytes": b"..."}.
    attachment_xml = ""
    pdf_att = inv.get("pdf_attachment")
    if pdf_att and pdf_att.get("bytes"):
        b64 = base64.b64encode(pdf_att["bytes"]).decode("ascii")
        filename = _e(pdf_att.get("filename") or f"{inv['invoice_id']}.pdf")
        attachment_xml = f"""  <cac:AdditionalDocumentReference>
    <cbc:ID>{_e(inv['invoice_id'])}</cbc:ID>
    <cbc:DocumentDescription>Račun u PDF formatu</cbc:DocumentDescription>
    <cac:Attachment>
      <cbc:EmbeddedDocumentBinaryObject mimeCode="application/pdf" filename="{filename}">{b64}</cbc:EmbeddedDocumentBinaryObject>
    </cac:Attachment>
  </cac:AdditionalDocumentReference>"""

    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
         xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
         xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:CustomizationID>{CUSTOMIZATION_ID}</cbc:CustomizationID>
  <cbc:ProfileID>P2</cbc:ProfileID>
  <cbc:ID>{_e(inv['invoice_id'])}</cbc:ID>
  <cbc:CopyIndicator>false</cbc:CopyIndicator>
  <cbc:UUID>{uuid.uuid4()}</cbc:UUID>
  <cbc:IssueDate>{inv['issue_date']}</cbc:IssueDate>
  <cbc:IssueTime>{issue_time}</cbc:IssueTime>
  <cbc:DueDate>{due_date}</cbc:DueDate>
  <cbc:InvoiceTypeCode>{type_code}</cbc:InvoiceTypeCode>
  {note_xml}
  <cbc:TaxPointDate>{inv['delivery_date']}</cbc:TaxPointDate>
  <cbc:DocumentCurrencyCode>{currency}</cbc:DocumentCurrencyCode>
{period_xml}
{attachment_xml}
{_party('AccountingSupplierParty', inv['supplier'])}
{_party('AccountingCustomerParty', inv['customer'])}
{delivery_xml}
{payment_means_xml}
{payment_terms_xml}
  <cac:TaxTotal>
    <cbc:TaxAmount currencyID="{currency}">{total_vat:.2f}</cbc:TaxAmount>
{subtotals}
  </cac:TaxTotal>
  <cac:LegalMonetaryTotal>
    <cbc:LineExtensionAmount currencyID="{currency}">{total_base:.2f}</cbc:LineExtensionAmount>
    <cbc:TaxExclusiveAmount currencyID="{currency}">{total_base:.2f}</cbc:TaxExclusiveAmount>
    <cbc:TaxInclusiveAmount currencyID="{currency}">{total_incl:.2f}</cbc:TaxInclusiveAmount>
    <cbc:AllowanceTotalAmount currencyID="{currency}">0.00</cbc:AllowanceTotalAmount>
    <cbc:ChargeTotalAmount currencyID="{currency}">0.00</cbc:ChargeTotalAmount>
    <cbc:PrepaidAmount currencyID="{currency}">0.00</cbc:PrepaidAmount>
    <cbc:PayableAmount currencyID="{currency}">{total_incl:.2f}</cbc:PayableAmount>
  </cac:LegalMonetaryTotal>
{lines}
</Invoice>
"""
    return xml


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2

    src = Path(sys.argv[1])
    dst = Path(sys.argv[2])

    invoice = json.loads(src.read_text(encoding="utf-8"))
    xml = build_invoice_xml(invoice)
    dst.write_text(xml, encoding="utf-8")

    import xml.etree.ElementTree as ET
    ET.fromstring(xml)

    print(f"OK  {dst} ({len(xml)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
