"""Validate a UBL invoice against the UBL 2.1 XSD, EN 16931 and HR CIUS.

Schematron warnings (flag ``warning``, mostly ``UBL-CR-*``) are reported and
do not fail the check. Fatal rules do. Artefacts and licences: schemas/NOTICE.md.

``ERACUN_HR_CIUS_XSLT`` may point at a replacement compiled HR CIUS stylesheet.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree

SCHEMAS = Path(__file__).resolve().parent / "schemas"
UBL_XSD = SCHEMAS / "ubl" / "xsdrt" / "maindoc" / "UBL-Invoice-2.1.xsd"
EN_XSLT = SCHEMAS / "en16931" / "xslt" / "EN16931-UBL-validation.xslt"
HR_XSLT = SCHEMAS / "hr-cius" / "HR-CIUS-EXT-EN16931-UBL.xslt"

XSD_NAME = "UBL 2.1 XSD"
EN_NAME = "EN 16931"
HR_NAME = "HR CIUS"

_WARNING_FLAGS = {"warning", "info"}
_MAX_MESSAGES = 30

_schema: etree.XMLSchema | None = None
_proc = None
_saxon_unavailable = False
_stylesheets: dict[str, object] = {}


@dataclass
class Check:
    name: str
    status: str  # pass | fail | skipped
    messages: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class ValidationReport:
    checks: list[Check]

    @property
    def ok(self) -> bool:
        """True when every check that ran passed. Skipped checks are not failures."""
        return all(c.status != "fail" for c in self.checks)

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "checks": [
                {
                    "name": c.name,
                    "status": c.status,
                    "messages": list(c.messages),
                    "warnings": list(c.warnings),
                }
                for c in self.checks
            ],
        }


def _cap(items: list[str]) -> list[str]:
    if len(items) <= _MAX_MESSAGES:
        return items
    extra = len(items) - _MAX_MESSAGES
    return items[:_MAX_MESSAGES] + [f"… i još {extra} poruka"]


def _ubl_schema() -> etree.XMLSchema:
    global _schema
    if _schema is None:
        parser = etree.XMLParser(no_network=True)
        _schema = etree.XMLSchema(etree.parse(str(UBL_XSD), parser))
    return _schema


def _processor():
    """Saxon processor, or None when saxonche is not installed."""
    global _proc, _saxon_unavailable
    if _saxon_unavailable:
        return None
    if _proc is None:
        try:
            from saxonche import PySaxonProcessor
        except ImportError:
            _saxon_unavailable = True
            return None
        _proc = PySaxonProcessor(license=False)
    return _proc


def _stylesheet(path: Path):
    key = str(path.resolve())
    exe = _stylesheets.get(key)
    if exe is not None:
        return exe
    proc = _processor()
    if proc is None:
        return None
    xslt_proc = proc.new_xslt30_processor()
    exe = xslt_proc.compile_stylesheet(stylesheet_file=str(path))
    if exe is None:
        detail = getattr(xslt_proc, "error_message", None) or "nepoznata greška"
        raise RuntimeError(f"XSLT {path.name}: {detail}")
    _stylesheets[key] = exe
    return exe


def _svrl_findings(svrl_xml: str) -> tuple[list[str], list[str]]:
    root = etree.fromstring(svrl_xml.encode("utf-8"))
    errors: list[str] = []
    warnings: list[str] = []
    for el in root.xpath("//*[local-name()='failed-assert']"):
        text = re.sub(r"\s+", " ", "".join(el.itertext())).strip()
        rule_id = el.get("id") or ""
        if rule_id and rule_id not in text:
            text = f"[{rule_id}] {text}".strip()
        flag = (el.get("flag") or "error").lower()
        if flag in _WARNING_FLAGS:
            warnings.append(text)
        else:
            errors.append(text)
    return _cap(errors), _cap(warnings)


def _xsd_check(doc: etree._Element) -> Check:
    if not UBL_XSD.is_file():
        return Check(XSD_NAME, "skipped", [f"Nema sheme {UBL_XSD.name}."])
    schema = _ubl_schema()
    if schema.validate(doc):
        return Check(XSD_NAME, "pass")
    messages = [str(entry).strip() for entry in schema.error_log]
    return Check(XSD_NAME, "fail", _cap(messages) or ["XSD validacija nije prošla."])


def _schematron_check(name: str, path: Path | None, xml: str, missing: str) -> Check:
    if path is None or not path.is_file():
        return Check(name, "skipped", [missing])
    if _processor() is None:
        return Check(name, "skipped", ["saxonche nije instaliran — Schematron je preskočen."])
    try:
        exe = _stylesheet(path)
        proc = _processor()
        node = proc.parse_xml(xml_text=xml)
        if node is None:
            detail = getattr(proc, "error_message", None) or "XML nije učitan"
            return Check(name, "fail", [str(detail)])
        svrl = exe.transform_to_string(xdm_node=node)
        if not svrl:
            return Check(name, "fail", ["Schematron nije vratio izvještaj."])
        errors, warnings = _svrl_findings(svrl)
    except Exception as exc:
        return Check(name, "fail", [f"Schematron se nije mogao izvršiti: {exc}"])
    status = "fail" if errors else "pass"
    return Check(name, status, errors, warnings)


def _hr_xslt_path() -> Path | None:
    override = os.environ.get("ERACUN_HR_CIUS_XSLT", "").strip()
    if override:
        return Path(override)
    if HR_XSLT.is_file():
        return HR_XSLT
    return None


def validate_invoice_xml(xml: str) -> ValidationReport:
    """Run XSD, then EN 16931, then HR CIUS. Schematron runs only after a valid XSD."""
    try:
        doc = etree.fromstring(xml.encode("utf-8"))
    except etree.XMLSyntaxError as exc:
        return ValidationReport([
            Check(XSD_NAME, "fail", [f"XML nije ispravan: {exc}"]),
            Check(EN_NAME, "skipped", ["Preskočeno jer XML nije ispravan."]),
            Check(HR_NAME, "skipped", ["Preskočeno jer XML nije ispravan."]),
        ])

    xsd = _xsd_check(doc)
    if xsd.status == "fail":
        return ValidationReport([
            xsd,
            Check(EN_NAME, "skipped", ["Preskočeno jer dokument ne prolazi XSD."]),
            Check(HR_NAME, "skipped", ["Preskočeno jer dokument ne prolazi XSD."]),
        ])

    hr_path = _hr_xslt_path()
    hr_missing = (
        "HR CIUS XSLT nije pronađen. Postavi ERACUN_HR_CIUS_XSLT ili vidi schemas/NOTICE.md."
        if hr_path is None or not hr_path.is_file()
        else ""
    )
    return ValidationReport([
        xsd,
        _schematron_check(EN_NAME, EN_XSLT, xml, f"Nema datoteke {EN_XSLT.name}."),
        _schematron_check(HR_NAME, hr_path, xml, hr_missing),
    ])
