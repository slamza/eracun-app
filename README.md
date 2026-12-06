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

## Testovi

```bash
pip install -r requirements-dev.txt
python -m pytest
```

English: `pytest` mocks Gemini, so it needs no network and no API key. GitHub Actions runs the same suite on every push and pull request.

`requirements-dev.txt` povlači i aplikacijske ovisnosti. Testovi mockiraju Gemini: ne trebaju mrežu ni `GEMINI_API_KEY`. Pokrivaju matematiku PDV-a, rubne slučajeve parsiranja JSON-a i generiranje XML-a iz izmišljenih podataka (nema stvarnih tvrtki ni OIB-ova).

GitHub Actions (`.github/workflows/tests.yml`) pokreće `pytest` na svakom pushu i pull requestu, na Pythonu 3.12.

## Validacija XML-a

Nakon što se XML složi, aplikacija ga provjeri i rezultat upiše u stupac **Validacija** te u odjeljak "Validacija". ZIP se i dalje može preuzeti.

| Provjera | Artefakti | Uvjeti |
|---|---|---|
| UBL 2.1 XSD | `schemas/ubl/xsdrt/` (OASIS runtime sheme) | obavijest u svakoj datoteci; nije MIT |
| EN 16931 1.3.17 | `schemas/en16931/` | EUPL 1.2 |
| HR CIUS, objava 13. 3. 2026. (na snazi od 15. 3. 2026.) | `schemas/hr-cius/` | službeni Schematron Porezne uprave; dalje se smije dijeliti uz navođenje izvora. Nije MIT |

EN 16931 upozorenja `UBL-CR-*` (IssueTime, UUID, CopyIndicator, HR oznaka kategorije PDV-a) ostaju upozorenja. HR CIUS ta polja traži.

Trenutni generator još ne ispunjava cijeli HR CIUS: nema OIB operatera (`HR-BR-9`, `HR-BR-37`) ni KPD klasifikaciju stavke (`HR-BR-25`, `listID` `CG`). To se vidi u rezultatu. Sheme, checksume i kako ubaciti noviju objavu Porezne uprave: [schemas/NOTICE.md](schemas/NOTICE.md). Ukratko: zamijeni `.sch` datoteke i pokreni `python scripts/compile_hr_schematron.py`, ili postavi `ERACUN_HR_CIUS_XSLT` na vlastiti kompilirani XSLT.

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

- [x] Validacija izlaza prema UBL 2.1 XSD, EN 16931 i službenom HR CIUS Schematronu (HR CIUS još prijavljuje KPD i operatera — vidi gore)
- [ ] Izravni uvozni formati za Minimax, Synesis i Pantheon
- [ ] CLI za batch obradu bez web sučelja
- [x] Testni skup anonimiziranih primjera računa i automatski testovi
- [ ] Podrška za lokalne / alternativne modele (bez slanja PDF-a vanjskom API-ju)
- [ ] Čitanje ulaznih e-Račun XML-ova i izvoz u knjige URA

## Doprinosi

Prijedlozi, prijave grešaka i pull requestovi su dobrodošli — otvori *issue* s opisom problema ili primjerom računa (**bez stvarnih osobnih podataka i OIB-a**).

## Datoteke

- `app.py` — Streamlit UI
- `extract.py` — Gemini-based PDF ekstrakcija
- `generate_xml.py` — UBL 2.1 XML generator + provjera iznosa
- `validate_xml.py` — UBL XSD, EN 16931 i HR CIUS
- `schemas/` — službene sheme i pravila (licence: `schemas/NOTICE.md`)
- `tests/` — pytest
- `requirements.txt` — Python ovisnosti
- `requirements-dev.txt` — pytest
- `packages.txt` — sistemski paketi (poppler-utils za HF Spaces)
- `.env.example` — primjer env varijable

## Licenca

MIT — vidi [LICENSE](LICENSE).
