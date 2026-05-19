"""Quick comparison: send Eurospin PDF to Qwen 2.5-VL via OpenRouter.

Usage:
    OPENROUTER_API_KEY=sk-or-v1-... .venv/bin/python test_qwen.py
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

PDF_PATH = "/Users/sasalamza/Downloads/RN 12795-310045-4 Eurospin.pdf"

PROMPT = """Iz priloženog hrvatskog POS računa izvuci podatke u JSON formatu.

KRITIČNE INSTRUKCIJE:
1. Sve cijene u `lines` moraju biti BEZ PDV-a. Receipti pokazuju cijene S PDV-om — podijeli s (1 + vat_pct/100).
2. `vat_groups` grupira po stopi. PDV TABLICA na dnu računa je IZVOR ISTINE — preuzmi `base` i `vat` točno iz nje.
3. ZBROJ line_amount po stopi MORA biti = `base` te stope iz PDV tablice.
4. Multi-VAT recipti imaju različite stope per artikl (slovo/oznaka uz iznos). Eurospin: mlijeko 5%, drugo 25%.

SCHEMA:
{
  "invoice_id": "string",
  "issue_date": "YYYY-MM-DD",
  "supplier": {"oib": "11 znamenki", "name": "...", "street": "...", "city": "...", "zip": "..."},
  "customer": {"oib": "...", "name": "...", "street": "...", "city": "...", "zip": "..."},
  "lines": [{"name": "...", "qty": 1.0, "unit": "H87", "unit_price": 0.0, "line_amount": 0.0, "vat_pct": 25.0}],
  "vat_groups": [{"base": 0.00, "vat": 0.00, "pct": 25.0}]
}

VRATI SAMO JSON, bez markdown wrappera."""


def pdf_to_png_base64(pdf_path: str) -> str:
    """Convert first page of PDF to PNG, return as base64 data URL."""
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            ["pdftoppm", "-png", "-r", "200", "-f", "1", "-l", "1", pdf_path, f"{tmp}/page"],
            check=True,
            capture_output=True,
        )
        png_files = list(Path(tmp).glob("page-*.png"))
        if not png_files:
            raise RuntimeError("pdftoppm produced no output")
        data = png_files[0].read_bytes()
        b64 = base64.b64encode(data).decode("ascii")
        return f"data:image/png;base64,{b64}"


def call_openrouter(api_key: str, model: str, image_data_url: str) -> dict:
    body = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": image_data_url}},
                    {"type": "text", "text": PROMPT},
                ],
            }
        ],
        "temperature": 0.0,
        "response_format": {"type": "json_object"},
    }
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://localhost:8501",
            "X-Title": "eracun-app test",
        },
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        print("ERROR: set OPENROUTER_API_KEY env var", file=sys.stderr)
        return 2

    print(f"Converting {PDF_PATH} to PNG...")
    image_url = pdf_to_png_base64(PDF_PATH)
    print(f"  → {len(image_url) // 1024} KB base64\n")

    models = [
        "nvidia/nemotron-nano-12b-v2-vl:free",    # truly free
        "google/gemma-4-31b-it:free",              # truly free
        "qwen/qwen3-vl-8b-instruct",               # paid, ~$0.001/invoice
        "qwen/qwen3-vl-32b-instruct",              # paid, ~$0.0014/invoice
    ]

    for model in models:
        print(f"=== {model} ===")
        try:
            resp = call_openrouter(api_key, model, image_url)
        except Exception as e:
            print(f"  ERROR: {e}\n")
            continue

        try:
            content = resp["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as e:
            print(f"  Unexpected response: {json.dumps(resp, indent=2)[:500]}")
            continue

        print(f"  Raw response ({len(content)} chars):")
        print("  " + content[:2000].replace("\n", "\n  "))
        print()

        try:
            data = json.loads(content)
            print("  Parsed JSON:")
            print("    invoice_id:", data.get("invoice_id"))
            print("    supplier:", data.get("supplier", {}).get("name"))
            print("    customer:", data.get("customer", {}).get("name") if data.get("customer") else "(none)")
            print("    lines:")
            for ln in data.get("lines", []):
                print(f"      - {ln.get('name')}: qty={ln.get('qty')} unit_price={ln.get('unit_price')} line_amount={ln.get('line_amount')} vat={ln.get('vat_pct')}%")
            print("    vat_groups:")
            for g in data.get("vat_groups", []):
                print(f"      - {g.get('pct')}%: base={g.get('base')} vat={g.get('vat')}")

            sum_lines = sum(float(l.get("line_amount", 0)) for l in data.get("lines", []))
            sum_base = sum(float(g.get("base", 0)) for g in data.get("vat_groups", []))
            sum_vat = sum(float(g.get("vat", 0)) for g in data.get("vat_groups", []))
            print(f"    sum(lines)={sum_lines:.2f}  sum(base)={sum_base:.2f}  sum(vat)={sum_vat:.2f}  total_incl={sum_base+sum_vat:.2f}")
            print(f"    Receipt actual: 36.17 € (33.16 base + 3.01 vat)")
            if abs(sum_lines - sum_base) < 0.05 and abs(sum_base - 33.16) < 0.05:
                print("    ✅ MATCHES expected values")
            else:
                print("    ❌ Mismatch")
        except json.JSONDecodeError:
            print("  Not valid JSON")
        print()

    return 0


if __name__ == "__main__":
    sys.exit(main())
