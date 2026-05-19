"""PDF invoice extraction using Gemini 2.5 Flash (free tier).

Single function: extract_invoice_data(pdf_bytes, api_key) -> dict
matching the schema expected by generate_xml.build_invoice_xml.
"""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
import time
from pathlib import Path

from google import genai
from google.genai import types


class ExtractionError(Exception):
    """Raised when Gemini cannot return valid structured data."""


PROMPT = """Ti si specijalist za hrvatske račune. Iz priloženog PDF-a izvuci podatke u JSON formatu.
Slijedi OVAJ EGZAKTAN REDOSLIJED KORAKA prije nego vratiš JSON.

═══════════════════════════════════════════════════════════════
KORAK 1 — UKUPNI IZNOS (sa PDV-om)
═══════════════════════════════════════════════════════════════
Pronađi iznos "ZA PLATITI" ili "UKUPNO EUR" — to je TOTAL_BRUTO (s PDV-om).
Zapamti ovu brojku. Ona je krajnji cross-check.

═══════════════════════════════════════════════════════════════
KORAK 2 — PDV TABLICA na dnu računa (IZVOR ISTINE za stope)
═══════════════════════════════════════════════════════════════
Ovo je MALA TABLICA, obično pri dnu, s kolonama tipa:
   Stopa%   Osnovica   Iznos poreza   [Bruto]
   05.00%   26.40      01.32         [27.72]
   25.00%   06.76      01.69         [08.45]

Za SVAKI red tablice:
   a) Pažljivo pročitaj `osnovica` i `iznos poreza`. PAZI NA PRVU ZNAMENKU
      (česta greška: 6 vs 8, 0 vs 6, 6 vs 26, 0 vs 0,76).
   b) Verificiraj: osnovica × stopa/100 = iznos poreza (do ±0.02 €).
      Primjer: 06.76 × 25/100 = 1.69 ✓
      Ako ne valja — vrati se i pažljivije pročitaj brojku.

Sumiraj: SUM_OSNOVICA + SUM_POREZA mora biti = TOTAL_BRUTO iz Koraka 1.
Ako se ne slaže — VRATI SE I POPRAVI PDV TABLICU. Ne nastavljaj dok ne štima.

→ Tako popunjavaš `vat_groups`: jedna stavka po stopi {base, vat, pct}.

═══════════════════════════════════════════════════════════════
KORAK 3 — STAVKE računa (lines)
═══════════════════════════════════════════════════════════════
Za SVAKU stavku iznad PDV tablice:
   a) Naziv, količina (qty), jedinica (H87/LTR/KGM).
   b) BRUTO IZNOS — onako kako piše na računu (uključuje PDV).
   c) VAT STOPU za tu stavku:
      - Tražiš oznaku slova UZ IZNOS stavke: a/A=25%, b/B=13%, c/C=25%, E/e=5%.
      - Ili po kontekstu: mlijeko/kruh/hrana = 5% ili 13%, kemijski/papirnati/piće = 25%.
      - Ako nisi siguran — pogledaj koju stopu PDV tablica iz Koraka 2 ima.
   d) Konvertiraj: line_amount = BRUTO / (1 + stopa/100).
      Primjer: stavka 5.58 € označena `c` (25%) → 5.58 / 1.25 = 4.464.
   e) unit_price = line_amount / qty (zaokruži na 4 decimale).

═══════════════════════════════════════════════════════════════
KORAK 4 — VERIFIKACIJA (OBAVEZNO prije vraćanja!)
═══════════════════════════════════════════════════════════════
Za SVAKU stopu PDV-a:
   sum(line_amount od stavki te stope) MORA biti = osnovica iz PDV tablice (do ±0.05 €).
Ako neka stopa ne štima:
   → Neka stavka ima krivo dodijeljenu stopu. Premjesti je.
   → Ili si krivo podijelio bruto. Provjeri formulu (BRUTO / (1 + pct/100)).

Cijela suma:
   sum(line_amount) + sum(vat) = TOTAL_BRUTO (Korak 1).
Ako ne — počni ispočetka i pažljivije pročitaj.

═══════════════════════════════════════════════════════════════
DODATNA PRAVILA
═══════════════════════════════════════════════════════════════
• DATUMI (YYYY-MM-DD):
  - issue_date = PRIMARNI datum računa (najistaknutiji, na vrhu, DD.MM.YYYY format).
  - IGNORIRAJ datume s POS/kartičnog terminala (DD/MM/YY format, npr. "26/04/10" je 10.4.2026 ne 2010!).

• KUPAC (customer):
  - Pretraži CIJELI PDF za DRUGI OIB (osim onoga dobavljača s vrha).
  - Drugi OIB + naziv tvrtke (d.o.o./j.d.o.o./k.d./obrt) → to je kupac.
  - Tek ako stvarno NEMA drugog OIB-a → izostavi `customer` ili stavi `null`.
  - NEMOJ izmišljati. NEMOJ stavljati adresu kao naziv.

• JIR i ZKI iz fiskalnog računa → polje `note`.
• OIB: točno 11 znamenki, bez prefiksa.
• Unit codes: H87=komad, LTR=litra, KGM=kg, HUR=sat, MTR=metar.
• payment_means_code: 48=kartica, 42=transakcijski, 10=gotovina, 30=kreditni transfer.

═══════════════════════════════════════════════════════════════
JSON FORMAT (vrati TOČNO ovo, bez markdown wrappera, bez komentara)
═══════════════════════════════════════════════════════════════
{
  "invoice_id": "string",
  "issue_date": "YYYY-MM-DD",
  "issue_time": "HH:MM:SS",
  "delivery_date": "YYYY-MM-DD",
  "due_date": "YYYY-MM-DD",
  "currency": "EUR",
  "note": "JIR/ZKI ili napomene",
  "payment_means_code": "48",
  "payment_id": "string",
  "supplier": {"oib": "...", "name": "...", "street": "...", "city": "...", "zip": "...", "country": "HR"},
  "customer": {"oib": "...", "name": "...", "street": "...", "city": "...", "zip": "...", "country": "HR"},
  "lines": [{"name": "...", "qty": 1.0, "unit": "H87", "unit_price": 0.0, "line_amount": 0.0, "vat_pct": 25.0}],
  "vat_groups": [{"base": 0.00, "vat": 0.00, "pct": 25.0}]
}"""


def has_text_layer(pdf_bytes: bytes) -> bool:
    """Quick check if PDF has an embedded text layer."""
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(pdf_bytes)
        path = f.name
    try:
        result = subprocess.run(
            ["pdftotext", path, "-"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return len(result.stdout.strip()) > 50
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False
    finally:
        Path(path).unlink(missing_ok=True)


def _strip_json_markdown(s: str) -> str:
    s = s.strip()
    m = re.match(r"^```(?:json)?\s*\n(.*)\n```\s*$", s, re.DOTALL)
    return m.group(1) if m else s


def _is_valid_customer(c) -> bool:
    """Customer is valid only if it has a non-empty 11-digit OIB."""
    if not isinstance(c, dict):
        return False
    oib = c.get("oib")
    if not isinstance(oib, str):
        return False
    digits = "".join(ch for ch in oib if ch.isdigit())
    return len(digits) == 11


MODEL_FALLBACKS = [
    "gemini-2.5-flash",       # primary — best quality
    "gemini-2.0-flash",       # fallback 1 — usually less loaded
    "gemini-2.5-flash-lite",  # fallback 2 — fastest, smaller
]


def _call_gemini(client, model: str, pdf_bytes: bytes, prompt: str = PROMPT) -> object:
    """Single attempt at one model with the given prompt. Raises on any error."""
    return client.models.generate_content(
        model=model,
        contents=[
            types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf"),
            prompt,
        ],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.0,
        ),
    )


def _check_invoice_math(data: dict) -> list[str]:
    """Cheap consistency check: line totals match VAT groups; base*pct = vat."""
    errors: list[str] = []
    lines = data.get("lines") or []
    groups = data.get("vat_groups") or []
    if not lines or not groups:
        return errors

    sum_lines = round(sum(float(l.get("line_amount", 0) or 0) for l in lines), 2)
    sum_base = round(sum(float(g.get("base", 0) or 0) for g in groups), 2)
    if abs(sum_lines - sum_base) > 0.02:
        errors.append(
            f"Suma line_amount po stavkama ({sum_lines:.2f}) ≠ suma vat_groups[].base ({sum_base:.2f})"
        )

    for g in groups:
        pct = float(g.get("pct", 0) or 0)
        base = float(g.get("base", 0) or 0)
        vat = float(g.get("vat", 0) or 0)
        expected = round(base * pct / 100, 2)
        if abs(expected - vat) > 0.05:
            errors.append(
                f"Stopa {pct}%: osnovica {base:.2f} × {pct}% = {expected:.2f}, ali si vratio vat={vat:.2f}"
            )

    # Per-rate cross-check: sum of lines at that rate = base for that rate
    base_by_pct: dict[float, float] = {}
    for g in groups:
        base_by_pct[round(float(g.get("pct", 0) or 0), 2)] = float(g.get("base", 0) or 0)
    sum_lines_by_pct: dict[float, float] = {}
    for ln in lines:
        pct = round(float(ln.get("vat_pct", 0) or 0), 2)
        sum_lines_by_pct[pct] = sum_lines_by_pct.get(pct, 0) + float(ln.get("line_amount", 0) or 0)
    for pct, expected_base in base_by_pct.items():
        actual = round(sum_lines_by_pct.get(pct, 0), 2)
        if abs(actual - expected_base) > 0.02:
            errors.append(
                f"Stopa {pct}%: zbroj line_amount stavki te stope = {actual:.2f}, "
                f"ali vat_groups osnovica te stope = {expected_base:.2f}"
            )

    return errors


def _try_reconcile_bruto_to_neto(data: dict) -> bool:
    """If Gemini returned line_amount as bruto (with VAT), convert in place.

    Detected by: per VAT group, sum(lines.line_amount) is closer to base+vat
    than to base. Requires vat_groups to be internally consistent.

    Returns True if any conversion was applied.
    """
    lines = data.get("lines") or []
    groups = data.get("vat_groups") or []
    if not lines or not groups:
        return False

    # Reject if vat_groups themselves don't satisfy base × pct = vat
    for g in groups:
        base = float(g.get("base", 0) or 0)
        vat = float(g.get("vat", 0) or 0)
        pct = float(g.get("pct", 0) or 0)
        if abs(base * pct / 100 - vat) > 0.05:
            return False

    lines_by_pct: dict[float, list[dict]] = {}
    for ln in lines:
        pct = round(float(ln.get("vat_pct", 0) or 0), 2)
        lines_by_pct.setdefault(pct, []).append(ln)

    converted = False
    for g in groups:
        pct = round(float(g.get("pct", 0) or 0), 2)
        target_base = float(g.get("base", 0) or 0)
        target_bruto = target_base + float(g.get("vat", 0) or 0)
        group_lines = lines_by_pct.get(pct, [])
        if not group_lines:
            continue

        sum_lines = round(sum(float(l.get("line_amount", 0) or 0) for l in group_lines), 2)
        diff_to_base = abs(sum_lines - target_base)
        diff_to_bruto = abs(sum_lines - target_bruto)

        if diff_to_bruto < diff_to_base and diff_to_bruto < 0.50:
            divisor = 1 + pct / 100
            running_total = 0.0
            for idx, ln in enumerate(group_lines):
                bruto = float(ln.get("line_amount", 0) or 0)
                if idx == len(group_lines) - 1:
                    # Last line absorbs rounding diff to match target base exactly
                    neto = round(target_base - running_total, 2)
                else:
                    neto = round(bruto / divisor, 2)
                running_total += neto
                ln["line_amount"] = neto
                qty = float(ln.get("qty", 1) or 1) or 1
                ln["unit_price"] = round(neto / qty, 4)
            converted = True

    return converted


def _build_correction_prompt(prev_json: str, errors: list[str]) -> str:
    bullets = "\n".join(f"- {e}" for e in errors)
    return (
        PROMPT
        + "\n\n--- VAŽNO: TVOJ PRIJAŠNJI ODGOVOR IMA MATEMATIČKE GREŠKE ---\n\n"
        + f"Greške:\n{bullets}\n\n"
        + f"Prijašnji JSON koji si vratio:\n```json\n{prev_json}\n```\n\n"
        + "ISPRAVI i vrati novi JSON. Posebno pripazi:\n"
        "1. PDV tablica na dnu računa je IZVOR ISTINE — preuzmi `base` i `vat` točno iz nje.\n"
        "2. Za svaku stavku: vat_pct mora odgovarati slovu/oznaci uz iznos stavke (a/A=25%, b/B=13%, c/C=25%, E/e=5%).\n"
        "3. Sve line_amount moraju biti BEZ PDV-a. Ako stavka ima cijenu s PDV-om, podijeli s (1 + pct/100).\n"
        "4. Zbroj line_amount stavki po stopi MORA biti = base te stope iz PDV tablice.\n"
        "5. Provjeri sve još jednom prije vraćanja JSON-a."
    )


def extract_invoice_data(
    pdf_bytes: bytes,
    api_key: str,
    default_customer: dict | None = None,
    model: str | None = None,
) -> dict:
    """Send PDF to Gemini, return parsed JSON matching generator schema.

    Tries multiple models in fallback order. If `model` is given, only that
    one is used. Otherwise: gemini-2.5-flash → 2.0-flash → 2.5-flash-lite.

    If the receipt has no buyer (typical POS / personal-expense receipt), the
    `default_customer` is used. Pass None to require customer on the PDF.

    Raises ExtractionError on any failure (network, parsing, missing fields).
    """
    if not api_key:
        raise ExtractionError("Gemini API ključ nije postavljen.")

    client = genai.Client(api_key=api_key)
    models = [model] if model else MODEL_FALLBACKS

    def _do_call(model_name: str, prompt: str):
        """Call one model with retries on transient errors. Returns response or None."""
        nonlocal last_error
        for attempt in range(3):
            try:
                return _call_gemini(client, model_name, pdf_bytes, prompt)
            except Exception as e:
                last_error = e
                msg = str(e).lower()
                retriable = any(
                    s in msg
                    for s in ("429", "rate", "quota", "500", "503", "unavailable", "deadline", "timeout")
                )
                if attempt < 2 and retriable:
                    time.sleep(2 ** attempt * 3)
                    continue
                return None
        return None

    last_error: Exception | None = None
    response = None
    chosen_model = None
    for model_name in models:
        response = _do_call(model_name, PROMPT)
        if response is not None:
            chosen_model = model_name
            break

    if response is None:
        raise ExtractionError(
            f"Svi Gemini modeli su nedostupni ({', '.join(models)}). Zadnja greška: {last_error}"
        )

    def _parse_response(resp) -> dict:
        raw_text = resp.text or ""
        return json.loads(_strip_json_markdown(raw_text))

    try:
        data = _parse_response(response)
    except json.JSONDecodeError as e:
        raise ExtractionError(
            f"Gemini nije vratio valjan JSON: {e}\nOdgovor: {(response.text or '')[:500]}"
        ) from e

    # Self-healing step 1: deterministic reconciliation (no API call).
    # Common Gemini error: line_amount returned as bruto. Convert if detected.
    math_errors = _check_invoice_math(data)
    if math_errors:
        if _try_reconcile_bruto_to_neto(data):
            math_errors = _check_invoice_math(data)

    # Self-healing step 2: if still wrong, retry with explicit correction prompt.
    if math_errors:
        prev_json = json.dumps(data, ensure_ascii=False, indent=2)
        correction_prompt = _build_correction_prompt(prev_json, math_errors)
        retry_response = _do_call(chosen_model or models[0], correction_prompt)
        if retry_response is not None:
            try:
                retry_data = _parse_response(retry_response)
                # Try reconciliation on retry response too
                _try_reconcile_bruto_to_neto(retry_data)
                if not _check_invoice_math(retry_data):
                    data = retry_data
                else:
                    # Retry didn't fully fix; pick whichever is closer
                    retry_errs = _check_invoice_math(retry_data)
                    if len(retry_errs) < len(math_errors):
                        data = retry_data
            except json.JSONDecodeError:
                pass

    if not _is_valid_customer(data.get("customer")):
        if default_customer and _is_valid_customer(default_customer):
            data["customer"] = default_customer
        else:
            data.pop("customer", None)

    required = ("invoice_id", "issue_date", "supplier", "customer", "lines", "vat_groups")
    missing = [f for f in required if f not in data]
    if missing:
        hint = ""
        if "customer" in missing:
            hint = (
                "\nKupac nije pronađen na PDF-u — popuni 'Default kupac' u sidebaru "
                "i pokreni ponovo."
            )
        raise ExtractionError(
            f"Nedostaju obavezna polja: {', '.join(missing)}.{hint}"
        )

    # Normalize date fields — Gemini may return null/empty for POS receipts
    # that don't have a delivery or due date. Fall back to issue_date.
    issue = data.get("issue_date") or ""
    if not data.get("delivery_date"):
        data["delivery_date"] = issue
    if not data.get("due_date"):
        data["due_date"] = issue
    if not data.get("currency"):
        data["currency"] = "EUR"

    return data
