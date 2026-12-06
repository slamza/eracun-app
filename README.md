---
title: PDF e-Račun XML Converter
emoji: 🧾
colorFrom: blue
colorTo: green
sdk: streamlit
sdk_version: "1.40.0"
app_file: app.py
pinned: false
license: mit
---

# PDF → HR e-Račun XML

> **English:** Open-source batch converter that turns Croatian PDF invoices into UBL 2.1 e-invoice XML (HR CIUS 2025 / EN 16931) for import into accounting software. Built for bookkeepers handling dozens of incoming invoices a day. Croatia moved B2B invoicing to mandatory e-invoices in 2026, and there is almost no open tooling for it — this project aims to fill that gap. Contributions welcome.

Besplatna web aplikacija za batch konverziju hrvatskih PDF računa (fiskalnih, R-1, B2B) u UBL 2.1 e-Račun XML format (HR CIUS 2025 / EN 16931). Namijenjeno **knjigovođama** koji obrađuju desetke ulaznih računa dnevno za uvoz u Minimax, Pantheon, Synesis, 4D Wand i sl.

**▶ Isprobaj odmah: [eracun-app.streamlit.app](https://eracun-app.streamlit.app)** (potreban besplatan Gemini API ključ)

## Što radi

- Učitaš jedan ili više PDF-ova (ili ZIP s više njih)
- Aplikacija detektira tip (digitalni / skenirani) i šalje na Gemini 2.5 Flash za ekstrakciju
- Generira validan UBL 2.1 XML s automatskom validacijom matematike (osnovica × stopa = PDV)
- Vraća ZIP sa svim XML-ovima + CSV sažetak za Excel

## Kako koristiti

1. Otvori web app (URL nakon deploya)
2. U sidebar unesi besplatan **Gemini API ključ** (https://aistudio.google.com/apikey — registracija 1 min)
3. Učitaj PDF račune (drag & drop, više odjednom, ili ZIP)
4. Klik **"Konvertiraj u XML"**
5. Preuzmi ZIP

PDF-ovi se obrađuju u memoriji i **ne spremaju se** na server.

## Lokalni razvoj

```bash
git clone <repo>
cd eracun-app
pip install -r requirements.txt
export GEMINI_API_KEY=your-key
export ERACUN_PERSIST=1   # opcionalno: trajno pamti kupce u customers.json
streamlit run app.py
```

Otvori http://localhost:8501.

## Deploy na Hugging Face Spaces (besplatno)

1. Napravi novi Space na https://huggingface.co/new-space
   - SDK: **Streamlit**
   - Hardware: **CPU basic (free)**
2. Upload sve datoteke iz ovog foldera u Space
3. U Space *Settings → Variables and secrets* dodaj `GEMINI_API_KEY` kao **secret**
4. Restart Space — gotovo

`packages.txt` automatski instalira `poppler-utils` na Space.

## Deploy na Streamlit Community Cloud (besplatno)

1. Push folder na GitHub repo
2. Idi na https://share.streamlit.io i poveži repo
3. U *Settings → Secrets* dodaj:
   ```toml
   GEMINI_API_KEY = "your-key-here"
   ```

## Granice besplatnog plana

**Gemini 2.5 Flash free tier** (na 2025-05):
- 15 zahtjeva u minuti
- 1.500 zahtjeva dnevno
- 1M tokena dnevno

Za prosječnog knjigovođu (~50-200 računa dnevno) — više nego dovoljno.

## Što NIJE u aplikaciji

- ❌ XAdES digitalni potpis (treba Fina certifikat — radi se na klijentskoj strani)
- ❌ SBDH omotnica za FINA B2B mrežu (dodaje posrednik kao Moj-eRačun)
- ❌ Slanje XML-a u FINA e-Račun mrežu

Output XML je validan za **uvoz** u računovodstveni softver — za **slanje** u B2B mrežu trebaš posrednika.

## Status i plan razvoja

Projekt je u ranoj fazi i aktivno se razvija. Plan:

- [ ] Validacija izlaza prema službenim HR CIUS / EN 16931 Schematron pravilima
- [ ] Izravni uvozni formati za Minimax, Synesis i Pantheon
- [ ] CLI za batch obradu bez web sučelja
- [ ] Testni skup anonimiziranih primjera računa i automatski testovi
- [ ] Podrška za lokalne / alternativne modele (bez slanja PDF-a vanjskom API-ju)
- [ ] Čitanje ulaznih e-Račun XML-ova i izvoz u knjige URA

## Doprinosi

Prijedlozi, prijave grešaka i pull requestovi su dobrodošli — otvori *issue* s opisom problema ili primjerom računa (**bez stvarnih osobnih podataka i OIB-a**).

## Datoteke

- `app.py` — Streamlit UI
- `extract.py` — Gemini-based PDF ekstrakcija
- `generate_xml.py` — UBL 2.1 XML generator + validacija
- `requirements.txt` — Python ovisnosti
- `packages.txt` — sistemski paketi (poppler-utils za HF Spaces)
- `.env.example` — primjer env varijable

## Licenca

MIT — vidi [LICENSE](LICENSE).
