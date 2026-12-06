#!/usr/bin/env python3
"""Compile schemas/hr-cius/*.sch into the XSLT the app runs.

Uses the ISO Schematron skeleton in schemas/iso-schematron (MIT) and Saxon
(saxonche). Re-run this after replacing the official .sch files. The compiled
stylesheet is what validate_invoice_xml executes; do not edit it by hand.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from saxonche import PySaxonProcessor

ROOT = Path(__file__).resolve().parents[1]
SKEL = ROOT / "schemas" / "iso-schematron"
SRC = ROOT / "schemas" / "hr-cius" / "HR-CIUS-EXT-EN16931-UBL.sch"
OUT = ROOT / "schemas" / "hr-cius" / "HR-CIUS-EXT-EN16931-UBL.xslt"


def _step(stylesheet: Path, source: Path, output: Path, params: dict[str, str] | None = None) -> None:
    with PySaxonProcessor(license=False) as proc:
        xslt_proc = proc.new_xslt30_processor()
        exe = xslt_proc.compile_stylesheet(stylesheet_file=str(stylesheet))
        if exe is None:
            raise RuntimeError(xslt_proc.error_message or f"compile failed: {stylesheet.name}")
        for key, value in (params or {}).items():
            exe.set_parameter(key, proc.make_string_value(value))
        exe.transform_to_file(source_file=str(source), output_file=str(output))
    if not output.is_file() or output.stat().st_size == 0:
        raise RuntimeError(f"empty output: {output}")


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        included = work / "included.sch"
        expanded = work / "expanded.sch"
        _step(SKEL / "iso_dsdl_include.xsl", SRC, included)
        _step(SKEL / "iso_abstract_expand.xsl", included, expanded)
        _step(
            SKEL / "iso_svrl_for_xslt2.xsl",
            expanded,
            OUT,
            {"allow-foreign": "true", "generate-fired-rule": "false"},
        )
    print(f"OK  {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
