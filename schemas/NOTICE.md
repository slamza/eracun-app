# Third-party validation artefacts

The application code is MIT (see the repository `LICENSE`). Files under `schemas/` are **not** covered by that MIT licence. Each set keeps the terms of its publisher. They are unmodified except for `hr-cius/HR-CIUS-EXT-EN16931-UBL.xslt`, which is a mechanical Schematron compilation of the official `.sch` sources (same rules, not a rewrite).

## UBL 2.1 XSD

| | |
|---|---|
| Publisher | OASIS Universal Business Language (UBL) TC |
| Release | UBL 2.1 OASIS Standard, 4 November 2013 |
| What is bundled | `ubl/xsdrt/` — the runtime schemas (`xsdrt`) reachable from `UBL-Invoice-2.1.xsd`. OASIS describes this set as technically non-normative because documentation annotations are stripped; the element model matches the normative `xsd/` schemas and is the set OASIS publishes for implementation. |
| Package | https://docs.oasis-open.org/ubl/os-UBL-2.1/UBL-2.1.html |
| Terms | Copyright © OASIS Open 2013. Each file carries the OASIS notice: the documents may be copied and distributed provided that notice is kept, and the documents themselves may not be modified. `CCTS_CCT_SchemaModule-2.1.xsd` carries the UN/CEFACT notice. `UBL-xmldsig-core-schema-2.1.xsd` carries the W3C notice from the UBL package. |

`ubl/xsdrt/maindoc/UBL-Invoice-2.1.xsd` SHA-256: `3a5aacd823f0e5b8f25ae7b5191c2002d5333ba351d87de9371ed62dca2b2b0c`

## EN 16931 (UBL)

| | |
|---|---|
| Publisher | CEN/TC 434, Connecting Europe Facility |
| Version | validation artefacts **1.3.17** (2026-10-09) |
| Source | https://github.com/ConnectingEurope/eInvoicing-EN16931/releases/tag/validation-1.3.17 |
| Archive | `en16931-ubl-1.3.17.zip` |
| Terms | European Union Public Licence (EUPL) v1.2 — full text in `en16931/LICENSE.txt`. Source Schematron is under `en16931/schematron/`. The app runs the upstream compiled stylesheet `en16931/xslt/EN16931-UBL-validation.xslt`. Example invoices from the ZIP are not included. |

SHA-256:

- `en16931/xslt/EN16931-UBL-validation.xslt` — `fc4e6cfa8596bba0c2abd19038a98960c6ee9fc1f44566787c115efd4f4aca7c`
- `en16931/schematron/EN16931-UBL-validation.sch` — `210bcd857ff342841e341b6e27ab9b0bb806e2a2ae4235451d57bc8ab541f75a`

## HR CIUS / EXT 2025 (Fiskalizacija 2.0)

| | |
|---|---|
| Publisher | Ministarstvo financija — Porezna uprava Republike Hrvatske |
| Package | `HRUBLSchematron_13032026-2.zip` (objava 13. 3. 2026., u primjeni od 15. 3. 2026.) |
| Download | https://porezna.gov.hr/fiskalizacija/api/dokumenti/197 |
| Documentation page | https://porezna.gov.hr/fiskalizacija/bezgotovinski-racuni/bezgotovinski-racuni-novosti/o/validator-eracuna |
| What is bundled | `HR-CIUS-EXT-EN16931-UBL.sch` and `codelist/HR-CIUS-EXT-EN16931-UBL-codes.sch`, unmodified. The usage PDF from the ZIP is not included. |
| Terms | The ZIP has no separate licence file. The Tax Administration publishes the Schematron so implementers can validate eRačun. Redistributors (including the notes recorded by verifaktura and xmlvalid) state that the files may be passed on **if the source is named**. They are redistributed here on that basis, with this notice. They are not MIT. If a later official package adds restrictive terms, remove these files and point `ERACUN_HR_CIUS_XSLT` at a local copy instead. |

SHA-256 of the official sources:

- `hr-cius/HR-CIUS-EXT-EN16931-UBL.sch` — `ec80647ffab65bb7d0c91f96aaa30fd1f9b50d8b59f1bee96d01cfed54d4bcc2`
- `hr-cius/codelist/HR-CIUS-EXT-EN16931-UBL-codes.sch` — `9ea60aedc68eb46be421f277df7462780d16d1528e7f9a9bdd9ef2ac9123a41a`

The stylesheet `hr-cius/HR-CIUS-EXT-EN16931-UBL.xslt` is produced by `python scripts/compile_hr_schematron.py` (ISO Schematron skeleton, `allow-foreign=true`). SHA-256 of the committed compilation: `f63ff72560162b4d2dff957db054ee11e0fd56de46dcdd574b78711616efab6a`.

Rules are applied **after** EN 16931, which is how Porezna uprava specifies their use. The official rules expect `CustomizationID` `urn:cen.eu:en16931:2017#compliant#urn:mfin.gov.hr:cius-2025:1.0#conformant#urn:mfin.gov.hr:ext-2025:1.0`.

### Replacing or updating HR CIUS

1. Download a newer `HRUBLSchematron_*.zip` from the eRačun documentation page.
2. Replace the two `.sch` files, keeping the `codelist/` relative path.
3. Run `python scripts/compile_hr_schematron.py`.
4. Or leave the bundled files and set `ERACUN_HR_CIUS_XSLT` to your own compiled `.xslt`. A missing file is reported as skipped, not as a crash.

## ISO Schematron skeleton

`iso-schematron/` is the XSLT skeleton used only to compile the HR rules (Rick Jelliffe and Academia Sinica Computing Centre, MIT). It is not used when validating an invoice. Upstream: https://github.com/schematron/schematron (`trunk/schematron/code`).
