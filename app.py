"""Streamlit web app: PDF → HR e-Račun XML batch converter for accountants."""
from __future__ import annotations

import io
import json
import os
import zipfile
from pathlib import Path

import pandas as pd
import streamlit as st

from extract import extract_invoice_data, ExtractionError
from generate_xml import build_invoice_xml
from validate_xml import validate_invoice_xml

CUSTOMERS_FILE = Path(__file__).parent / "customers.json"
# Customers are kept only in the browser session by default, so a shared/public
# deployment never writes one visitor's customers where others could see them.
# For a private local install set ERACUN_PERSIST=1 to remember them in customers.json.
PERSIST_CUSTOMERS = os.environ.get("ERACUN_PERSIST") == "1"


def _load_customers() -> list[dict]:
    if PERSIST_CUSTOMERS and CUSTOMERS_FILE.exists():
        try:
            data = json.loads(CUSTOMERS_FILE.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (json.JSONDecodeError, OSError):
            return []
    return []


def _save_customers(customers: list[dict]) -> None:
    if not PERSIST_CUSTOMERS:
        return
    CUSTOMERS_FILE.write_text(
        json.dumps(customers, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

def _get_api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key:
        try:
            key = st.secrets.get("GEMINI_API_KEY", "")
        except Exception:
            key = ""
    if not key:
        with st.sidebar:
            st.subheader("Gemini API ključ")
            st.caption(
                "Besplatan ključ: [aistudio.google.com/apikey]"
                "(https://aistudio.google.com/apikey)"
            )
            key = st.text_input("API ključ", type="password", label_visibility="collapsed")
    return key


def _get_default_customer() -> dict | None:
    """Sidebar UI: dropdown of saved customers + add/delete form.

    Returns the currently-selected customer, or None if none active.
    Customers persist to customers.json in the app folder.
    """
    if "customers" not in st.session_state:
        st.session_state.customers = _load_customers()

    customers: list[dict] = st.session_state.customers
    active: dict | None = None

    with st.sidebar:
        st.divider()
        st.subheader("📌 Default kupac")
        st.caption(
            "Koristi se za POS račune (Plodine, Müller, restorani...) gdje Gemini "
            "ne uspije naći OIB kupca na PDF-u. Kupci se pamte samo dok je stranica otvorena "
            "(lokalno: ERACUN_PERSIST=1 za trajno spremanje)."
        )

        if customers:
            options = ["(ne koristi default)"] + [
                f"{c['name']} — {c['oib']}" for c in customers
            ]
            choice = st.selectbox(
                "Aktivni kupac",
                options,
                key="active_customer_label",
            )
            if choice != options[0]:
                idx = options.index(choice) - 1
                active = customers[idx]
                st.caption(
                    f"📍 {active.get('street', '')}, "
                    f"{active.get('zip', '')} {active.get('city', '')}"
                )
                if st.button(
                    f"🗑️ Obriši «{active['name']}»",
                    key="del_customer",
                    use_container_width=True,
                ):
                    customers.pop(idx)
                    _save_customers(customers)
                    st.session_state.pop("active_customer_label", None)
                    st.rerun()
        else:
            st.info("Nema spremljenih kupaca. Dodaj prvog ispod.")

        with st.expander("➕ Dodaj novog kupca", expanded=not customers):
            with st.form("add_customer", clear_on_submit=True):
                new_oib = st.text_input("OIB", placeholder="11 znamenki")
                new_name = st.text_input("Naziv tvrtke", placeholder="npr. PROTOSTAR LABS d.o.o.")
                new_street = st.text_input("Ulica i kbr.")
                c1, c2 = st.columns([1, 2])
                new_zip = c1.text_input("Pošt. broj")
                new_city = c2.text_input("Grad")

                if st.form_submit_button("💾 Spremi", use_container_width=True):
                    digits = "".join(ch for ch in (new_oib or "") if ch.isdigit())
                    if len(digits) != 11:
                        st.error("OIB mora imati točno 11 znamenki.")
                    elif not (new_name or "").strip():
                        st.error("Naziv tvrtke je obavezan.")
                    elif any(c["oib"] == digits for c in customers):
                        st.error(f"Kupac s OIB-om {digits} već postoji.")
                    else:
                        customers.append({
                            "oib": digits,
                            "name": new_name.strip(),
                            "street": (new_street or "").strip(),
                            "zip": (new_zip or "").strip(),
                            "city": (new_city or "").strip(),
                            "country": "HR",
                        })
                        _save_customers(customers)
                        st.success(f"✓ Spremljen: {new_name}")
                        st.rerun()

        st.session_state.customers = customers

    return active


def _collect_pdfs(uploads) -> list[tuple[str, bytes]]:
    pdfs: list[tuple[str, bytes]] = []
    for u in uploads:
        if u.name.lower().endswith(".zip"):
            with zipfile.ZipFile(u) as z:
                for name in z.namelist():
                    if name.lower().endswith(".pdf") and not name.startswith("__MACOSX"):
                        pdfs.append((Path(name).name, z.read(name)))
        elif u.name.lower().endswith(".pdf"):
            pdfs.append((u.name, u.read()))
    return pdfs


def _process(
    pdfs: list[tuple[str, bytes]],
    api_key: str,
    default_customer: dict | None = None,
    embed_pdf: bool = False,
) -> list[dict]:
    results: list[dict] = []
    progress = st.progress(0.0, text="Spreman...")
    for i, (name, content) in enumerate(pdfs, start=1):
        progress.progress((i - 1) / len(pdfs), text=f"Obrađujem {name} ({i}/{len(pdfs)})...")
        try:
            data = extract_invoice_data(content, api_key, default_customer=default_customer)
            if embed_pdf:
                data["pdf_attachment"] = {"filename": name, "bytes": content}
            xml = build_invoice_xml(data)
            try:
                validation = validate_invoice_xml(xml).to_dict()
            except Exception as exc:
                validation = {
                    "ok": False,
                    "checks": [{
                        "name": "Validacija",
                        "status": "fail",
                        "messages": [f"Validacija nije dovršena: {exc}"],
                        "warnings": [],
                    }],
                }
            results.append({
                "name": name,
                "xml": xml,
                "data": data,
                "error": None,
                "validation": validation,
            })
        except (ExtractionError, ValueError) as e:
            results.append({"name": name, "xml": None, "data": None, "error": str(e)})
        except Exception as e:
            results.append({"name": name, "xml": None, "data": None, "error": f"Neočekivana greška: {e}"})
    progress.progress(1.0, text=f"Gotovo. {len(pdfs)} obrađeno.")
    return results


def _validation_label(v: dict | None) -> str:
    if not v:
        return ""
    bits = []
    for check in v.get("checks") or []:
        name = check.get("name", "")
        status = check.get("status")
        if status == "pass":
            warnings = len(check.get("warnings") or [])
            bits.append(f"{name} OK" + (f" ({warnings} upozorenja)" if warnings else ""))
        elif status == "skipped":
            bits.append(f"{name} preskočeno")
        else:
            n = len(check.get("messages") or [])
            word = "greška" if n == 1 else "greške" if 2 <= n <= 4 else "grešaka"
            bits.append(f"{name} {n} {word}")
    return " · ".join(bits)


def _summary_df(results: list[dict]) -> pd.DataFrame:
    rows = []
    for r in results:
        if r["xml"]:
            d = r["data"]
            total = sum(float(g["base"]) + float(g["vat"]) for g in d["vat_groups"])
            rows.append({
                "Datoteka": r["name"],
                "Status": "OK",
                "Validacija": _validation_label(r.get("validation")),
                "Broj računa": d["invoice_id"],
                "Dobavljač": d["supplier"]["name"],
                "OIB dobavljača": d["supplier"]["oib"],
                "Datum": d["issue_date"],
                "Ukupno EUR": round(total, 2),
                "Napomena": "",
            })
        else:
            rows.append({
                "Datoteka": r["name"],
                "Status": "GREŠKA",
                "Validacija": "",
                "Broj računa": "",
                "Dobavljač": "",
                "OIB dobavljača": "",
                "Datum": "",
                "Ukupno EUR": 0,
                "Napomena": (r["error"] or "")[:200],
            })
    return pd.DataFrame(rows)


def _build_zip(results: list[dict], summary: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for r in results:
            if r["xml"]:
                xml_name = Path(r["name"]).stem + ".xml"
                z.writestr(xml_name, r["xml"])
        csv = summary.to_csv(index=False, sep=";")
        z.writestr("sazetak.csv", "﻿" + csv)  # BOM za Excel HR
    return buf.getvalue()


def main() -> None:
    st.set_page_config(
        page_title="PDF → e-Račun XML",
        page_icon="🧾",
        layout="wide",
    )
    st.title("🧾 PDF → HR e-Račun XML")
    st.caption(
        "Batch konverter PDF računa u UBL 2.1 e-Račun XML (HR CIUS 2025). "
        "Datoteke se obrađuju u memoriji i ne spremaju se na server."
    )

    api_key = _get_api_key()
    default_customer = _get_default_customer()

    with st.sidebar:
        st.divider()
        embed_pdf = st.checkbox(
            "📎 Ugradi PDF kao privitak u XML",
            value=True,
            help=(
                "Originalni PDF se base64-enkodira i ubacuje u XML "
                "(AdditionalDocumentReference). Synesis ePortal i sličan softver "
                "tada prikazuju PDF uz dokument bez potrebe za odvojenom datotekom. "
                "XML postaje ~1.5× veći. Isključi ako želiš manje XML-ove i imaš "
                "PDF arhiviran negdje drugdje."
            ),
        )

    if not api_key:
        st.info("👈 Unesi Gemini API ključ u sidebar da krenemo.")
        st.stop()


    uploads = st.file_uploader(
        "Učitaj PDF račune (ili ZIP s više PDF-ova)",
        type=["pdf", "zip"],
        accept_multiple_files=True,
        help="Možeš učitati više PDF-ova odjednom, ili jedan ZIP koji ih sadrži.",
    )

    if not uploads:
        st.info("📥 Učitaj jedan ili više PDF računa. Podržano: digitalni i skenirani PDF-ovi.")
        st.stop()

    pdfs = _collect_pdfs(uploads)
    st.write(f"Pronađeno **{len(pdfs)}** PDF datoteka.")

    if not pdfs:
        st.warning("Nema PDF datoteka u uploadu.")
        st.stop()

    if st.button("🚀 Konvertiraj u XML", type="primary", use_container_width=True):
        with st.spinner("Šaljem PDF-ove na Gemini API..."):
            results = _process(pdfs, api_key, default_customer=default_customer, embed_pdf=embed_pdf)
        st.session_state["results"] = results

    if "results" in st.session_state:
        results = st.session_state["results"]
        ok = [r for r in results if r["xml"]]
        fail = [r for r in results if r["error"]]

        c1, c2, c3 = st.columns(3)
        c1.metric("Ukupno", len(results))
        c2.metric("Uspješno", len(ok), delta=None)
        c3.metric("Greške", len(fail), delta=None, delta_color="inverse")

        summary = _summary_df(results)
        st.subheader("Pregled")
        st.dataframe(summary, use_container_width=True, hide_index=True)

        if ok:
            with st.expander("Validacija (UBL 2.1 XSD, EN 16931, HR CIUS)"):
                st.caption(
                    "XML se i dalje može preuzeti. Upozorenja UBL-CR (vrijeme izdavanja, UUID, "
                    "oznaka HR:PDV) EN 16931 vodi kao upozorenja; HR CIUS ta polja traži. "
                    "HR CIUS dodatno traži OIB operatera i KPD klasifikaciju stavke (listID CG). "
                    "Pretvarač ih još ne izvlači iz PDF-a, pa tipičan račun prijavi HR-BR-9, HR-BR-37 i HR-BR-25."
                )
                for r in ok:
                    st.markdown(f"**{r['name']}** — {_validation_label(r.get('validation'))}")
                    checks = (r.get("validation") or {}).get("checks") or []
                    errors = [f"- {msg}" for c in checks for msg in (c.get("messages") or [])]
                    warnings = [f"- {msg}" for c in checks for msg in (c.get("warnings") or [])]
                    if errors:
                        st.markdown("\n".join(errors))
                    if warnings:
                        with st.expander(f"Upozorenja ({len(warnings)}) — {r['name']}"):
                            st.markdown("\n".join(warnings))

            zip_bytes = _build_zip(results, summary)
            st.download_button(
                "📥 Preuzmi sve XML-ove (ZIP + CSV sažetak)",
                zip_bytes,
                file_name="eracun-xml.zip",
                mime="application/zip",
                type="primary",
                use_container_width=True,
            )

        if fail:
            st.subheader("Greške")
            for r in fail:
                with st.expander(f"❌ {r['name']}"):
                    st.error(r["error"])
                    st.caption("Tipično: nečitljiv sken, krivi format datuma, ili matematika ne štima. Probaj ručno popraviti JSON i pokrenuti `generate_xml.py` lokalno.")

        with st.expander("🔍 Detalji ekstrakcije (JSON)"):
            for r in ok:
                st.markdown(f"**{r['name']}**")
                st.json(r["data"], expanded=False)


if __name__ == "__main__":
    main()
