#!/usr/bin/env python3
"""Add supplier, budget and searchable text to data/por_reports.csv.

Run after scraper.py. Two sources:

1. The open data set "Data Extracts from Annual Reports on Government of Canada
   Public Opinion Research Activities" (Public Services and Procurement Canada),
   which lists POR number, supplier and contract value per fiscal year from
   2015-2016 on. Re-downloaded every run, joined on the POR number.
2. The report files themselves (HTML, PDF, Word). Since about 2014 their front
   page states the supplier ("Prepared by", "Supplier name"), the contract
   number and the contract value. Each file is read once; results are cached in
   the CSV columns doc_* and details_checked.

The open data wins when both have a value: it is the official figure and sums
every fiscal year of a multi-year contract.

Also writes data/search_text.json: {report_url: excerpt}, about 1,200
characters of each report (its executive summary where one can be found),
used by the dashboard's keyword search.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import time
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

import requests

OPEN_DATA_CSV = ("https://donnees-data.tpsgc-pwgsc.gc.ca/ba1/opinionpublique-publicopinion/"
                 "opinionpubliqueGC-GCpublicopinion.csv")
MAX_BYTES = 30_000_000          # skip report files larger than this
EXCERPT_CHARS = 1200
FRONT_CHARS = 20_000            # contract details are on the first pages

session = requests.Session()
session.headers.update({"User-Agent": "por-reports-dashboard (+GitHub Actions)"})
session.cookies.set("disclaimed", "1", domain="epe.lac-bac.gc.ca", path="/")

# --- fetching --------------------------------------------------------------

def download(url: str, delay: float) -> bytes | None:
    for attempt in range(3):
        try:
            time.sleep(delay)
            with session.get(url, timeout=120, stream=True) as r:
                if r.status_code == 404:
                    return None
                r.raise_for_status()
                if int(r.headers.get("content-length") or 0) > MAX_BYTES:
                    return None
                buf = io.BytesIO()
                for chunk in r.iter_content(65536):
                    buf.write(chunk)
                    if buf.tell() > MAX_BYTES:
                        return None
                return buf.getvalue()
        except requests.RequestException as e:
            if attempt == 2:
                print(f"  ! {url}: {e}", file=sys.stderr)
                return None
            time.sleep(3 * (attempt + 1))
    return None

# --- text extraction -------------------------------------------------------

def squash(t: str) -> str:
    return " ".join(t.split())


def text_from_html(raw: bytes) -> str:
    try:
        t = raw.decode("utf-8")
    except UnicodeDecodeError:
        t = raw.decode("cp1252", errors="replace")
    t = re.sub(r"(?is)<(script|style|title)[^>]*>.*?</\1>", " ", t)
    t = re.sub(r"(?i)<br\s*/?>|</(p|div|h\d|li|tr|td|th)>", "\n", t)
    return squash(html.unescape(re.sub(r"<[^>]+>", " ", t)))


def text_from_pdf(raw: bytes) -> str:
    from pypdf import PdfReader
    try:
        reader = PdfReader(io.BytesIO(raw))
        parts = []
        for page in reader.pages[:12]:
            try:
                parts.append(page.extract_text() or "")
            except Exception:
                pass
        return squash(" ".join(parts))
    except Exception:
        return ""


def text_from_docx(raw: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
    except Exception:
        return ""
    xml = re.sub(r"</w:p>", "\n", xml)
    return squash(html.unescape(re.sub(r"<[^>]+>", "", xml)))


def text_from_doc(raw: bytes) -> str:
    """Old binary Word files: use antiword when installed, else pull out text runs."""
    if shutil.which("antiword"):
        with tempfile.NamedTemporaryFile(suffix=".doc") as f:
            f.write(raw)
            f.flush()
            try:
                out = subprocess.run(["antiword", "-w", "0", f.name], capture_output=True, timeout=60)
                if out.returncode == 0 and out.stdout:
                    return squash(out.stdout.decode("utf-8", "replace"))
            except Exception:
                pass
    runs = []
    for enc, pat in (("utf-16-le", rb"(?:[\x20-\x7e\xa0-\xff]\x00){20,}"),
                     ("cp1252", rb"[\x20-\x7e\xa0-\xff]{20,}")):
        for m in re.finditer(pat, raw):
            s = m.group().decode(enc, "ignore")
            if sum(c.isalpha() for c in s) > 0.6 * len(s):
                runs.append(s)
        if len(" ".join(runs)) > 2000:
            break
    return squash(" ".join(runs))


def text_from_rtf(raw: bytes) -> str:
    t = raw.decode("cp1252", "replace")
    t = re.sub(r"\\'([0-9a-f]{2})", lambda m: bytes([int(m.group(1), 16)]).decode("cp1252", "replace"), t)
    t = re.sub(r"\\[a-z]+-?\d* ?|[{}]", " ", t)
    return squash(t)


def extract_text(url: str, raw: bytes) -> str:
    u = url.lower().split("?")[0]
    if u.endswith(".pdf") or raw[:5] == b"%PDF-":
        return text_from_pdf(raw)
    if u.endswith((".docx", ".docm")):
        return text_from_docx(raw)
    if u.endswith(".doc"):
        return text_from_doc(raw)
    if u.endswith(".rtf"):
        return text_from_rtf(raw)
    return text_from_html(raw)

# --- field parsing -----------------------------------------------------------

STOP = (r"(?=\s+(?:Contract|Contrat|POR\b|ROP\b|Award|Date|Prepared|Préparé|Ce rapport|This report|"
        r"Also available|Aussi disponible|Numéro|Valeur|Delivery|Registration|Fournisseur|Supplier|"
        r"Report|Rapport|Political|Neutralit|Department|Ministère|Pour plus|For more|Address|Adresse|"
        r"Phone|Tél|Email|Courriel|\d{4}\b)|$)")
SUPPLIER_RES = [re.compile(p + r"\s*:?\s*(.{3,100}?)" + STOP, re.I) for p in (
    r"Suppliers?(?:\s+names?)?\s*:", r"Noms?\s+des?\s+fournisseurs?\s*:?", r"Nom\s+du\s+fournisseur\s*:?", r"Fournisseurs?\s*:",
    r"Prepared by", r"Préparé par", r"Research firm\s*:", r"Submitted by",
)]
# A money amount: "17628.00", "199,998.70", "804 353,60", "52.665.69" (digit groups only, so a
# sentence-ending period followed by a page number is not swallowed)
NUM = r"(\d{1,3}(?:[ ,.\u00a0\u202f]\d{3})+(?:[.,]\d{1,2})?(?!\d)|\d+(?:[.,]\d{1,2})?(?!\d))"
VALUE_RES = [
    re.compile(r"(?:total\s+)?contract(?:ed)?\s+(?:value|amount)[^$0-9]{0,60}\$\s*" + NUM, re.I),
    re.compile(r"(?:total\s+)?contract(?:ed)?\s+(?:value|amount)[^$0-9]{0,60}" + NUM + r"\s*\$", re.I),
    re.compile(r"(?:valeur|montant)\s+(?:totale\s+)?d[ue]\s+contrat[^0-9$]{0,60}" + NUM + r"\s*\$", re.I),
    re.compile(r"(?:valeur|montant)\s+(?:totale\s+)?d[ue]\s+contrat[^0-9$]{0,60}\$\s*" + NUM, re.I),
]


def to_number(s: str) -> float | None:
    """'199,998.70', '38 950.49', '14 999,62', '1.234.567,00' -> float"""
    s = re.sub(r"[\s\u00a0\u202f]", "", s)
    m = re.search(r"[.,](\d{1,2})$", s)
    whole, dec = (s[: m.start()], m.group(1)) if m else (s, "0")
    whole = re.sub(r"[.,]", "", whole)
    try:
        return float(f"{whole}.{dec}")
    except ValueError:
        return None
CONTRACT_NO = re.compile(r"(?:Contract\s+(?:number|No\.?)|Numéro\s+(?:du|de)\s+contrat|N(?:o|º|°)\s+de\s+contrat)\s*:?\s*([A-Z0-9][A-Z0-9\-/]{6,30})", re.I)
BAD_SUPPLIER = re.compile(r"government|gouvernement|canada\.ca|public services|services publics|"
                          r"department|ministère|agency|agence|commission|health canada|santé canada|"
                          r"table of contents|http|www\.|@|division|directorate|branch|secretariat|"
                          r"\bdirection\b|programme?\b|\bstrategy\b|\bstratégie\b|\bunit\b", re.I)


def parse_value(text: str) -> str:
    for rx in VALUE_RES:
        for m in rx.finditer(text):
            v = to_number(m.group(1))
            if v and 500 <= v <= 50_000_000:
                return f"{v:.2f}"
    return ""


# Polling firms that appear in the reports before the open data starts (2015)
KNOWN_FIRMS = [
    "Ipsos Reid", "Ipsos", "EKOS Research Associates", "Environics Research", "Léger Marketing", "Léger", "Leger",
    "Harris/Decima", "Decima Research", "Phoenix Strategic Perspectives", "Phoenix SPI",
    "Earnscliffe Strategy Group", "Narrative Research", "Corporate Research Associates",
    "TNS Canadian Facts", "Kantar", "Pollara", "Nanos Research", "Abacus Data", "Quorus Consulting Group",
    "Advanis", "Les Études de marché Créatec", "Créatec", "SOM", "Sage Research", "Forum Research",
    "The Strategic Counsel", "GPC Research", "Millward Brown", "R.A. Malatest & Associates", "Malatest",
    "Prairie Research Associates", "PRA Inc.", "Probit", "Elemental Data Collection", "Nielsen",
    "Angus Reid", "Vector Research", "Patterson Langlois", "Opinion Search", "Western Opinion Research",
    "Circum Network", "Goss Gilroy", "Hill Strategies", "Ottawa Research", "Bristol Group",
    "Kelly Sears Consulting Group", "Big Village", "Yellow House", "Walker Research",
    "Vision Critical", "COMPAS", "Stratos", "Youthography", "D-Code", "Kubas Consultants",
    "Seer Research & Marketing", "Redfern Research", "InQuest Consumer Insights & Planning",
    "Delphi Group", "R.N. Hargreaves", "Clear Picture", "Vox Pop Labs", "Logit Group", "RIWI",
    "Capsana", "CareerJoy", "Antima Group", "Le Groupe Antima", "Hackney Research & Consulting",
    "DataPath Systems", "Walker Consulting Group", "Gaynor LePage",
]
MAX_REPORT_VALUE = 1_500_000  # larger "contract values" in reports are usually ad campaigns
FIRM_WORD = re.compile(
    r"^(.*?\b(?:Research|Recherche|Consulting|Consultants?|Group|Groupe|Associates|Associés|Inc|Ltd|Limited|"
    r"Corporation|Corp|Strategies|Marketing|Insights|Data|Analytics|Labs?|Partners|Systems|"
    r"Études|Communications|Solutions|Planning)\b\.?(?:\s*\([A-Z]{2,6}\))?)", re.S)
CANON: list[tuple[re.Pattern, str]] = []


def fold(s: str) -> str:
    """Lower-case and drop accents, so 'Léger' and 'Leger' match the same pattern."""
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").lower()

# Brand groups so one firm counts once in charts, whatever its legal name that year
FIRM_GROUPS = [
    (r"ipsos", "Ipsos"), (r"ekos", "EKOS Research Associates"), (r"l[ée]ger", "Léger"),
    (r"environics", "Environics Research"), (r"earnscliffe", "Earnscliffe Strategy Group"),
    (r"ph(?:o|œ)enix", "Phoenix SPI"), (r"harris.?decima|\bdecima", "Harris/Decima"),
    (r"strategic counsel|gregg,? kelly", "The Strategic Counsel"),
    (r"\btns\b|kantar|canadian facts", "Kantar / TNS"), (r"narrative research", "Narrative Research"),
    (r"corporate research associates|\bcra\b", "Corporate Research Associates"),
    (r"quorus", "Quorus Consulting Group"), (r"advanis", "Advanis"), (r"pollara", "Pollara"),
    (r"nanos", "Nanos Research"), (r"abacus", "Abacus Data"), (r"angus reid", "Angus Reid"),
    (r"cr[ée]atec", "Créatec"), (r"\bsom\b", "SOM"), (r"sage research", "Sage Research"),
    (r"forum research", "Forum Research"), (r"malatest", "R.A. Malatest & Associates"),
    (r"prairie research|\bpra\b", "Prairie Research Associates"), (r"elemental", "Elemental Data Collection"),
    (r"nielsen", "Nielsen"), (r"millward", "Millward Brown"), (r"patterson", "Patterson Langlois"),
    (r"\bnrg\b", "NRG Research Group"), (r"\bgpc\b", "GPC Research"), (r"big village", "Big Village"),
    (r"yellow house", "Yellow House"), (r"kelly sears", "Kelly Sears Consulting Group"),
    (r"antima", "Antima Group"), (r"d-?code", "D-Code"), (r"career\s?joy", "CareerJoy"),
    (r"phase.?5", "Phase 5"), (r"circum", "Circum Network"), (r"western opinion", "Western Opinion Research"),
    (r"omnifacts|bristol group", "Bristol Omnifacts Research"), (r"goss gilroy", "Goss Gilroy"),
    (r"globescan", "GlobeScan"), (r"\bfh canada", "FH Canada Research"), (r"\bsqm\b", "SQM Group"),
    (r"solugik", "Solugik Public Affairs"),
    # English and French names of the same organisation
    (r"safe boating council|securite nautique", "Canadian Safe Boating Council"),
    (r"royal canadian legion|legion royale canadienne", "Royal Canadian Legion"),
    (r"supply chain (?:&|and) logistics|chaine d.approvisionnement et logistique", "Supply Chain & Logistics Association Canada"),
    (r"water policy and governance|gouvernance dans le secteur de l.eau", "Water Policy and Governance Group"),
]
FIRM_GROUP_RES = [(re.compile(p, re.I), name) for p, name in FIRM_GROUPS]
ALIASES = {"Associés de recherche EKOS": "EKOS Research Associates",
           "Les Associés de Recherche EKOS": "EKOS Research Associates",
           "Phœnix Strategic Perspectives": "Phoenix Strategic Perspectives",
           "Le Groupe Antima": "Antima Group", "Career Joy": "CareerJoy", "DECODE": "D-Code"}


def supplier_group(name: str) -> str:
    """'Ipsos-Reid Corporation / Narrative Research' -> 'Ipsos' (first firm named)."""
    if not name:
        return ""
    first = name.split(" / ")[0]
    for rx, group in FIRM_GROUP_RES:
        if rx.search(fold(first)):
            return group
    first = re.sub(r"\b(incorporated|inc|ltd|limited|corporation|corp|partnership|lp|llp|gp)\b\.?|^the\s+", "", first, flags=re.I)
    first = re.sub(r"\(\s*\)", "", first)
    return " ".join(first.replace(",", " ").split()).strip(" .;") or name


def unify_groups(rows) -> None:
    """Merge groups spelled differently only in capitals, accents or punctuation
    ('DELTA MEDIA' and 'Delta Media'), keeping the most common spelling."""
    counts: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        if r.get("supplier_group"):
            counts[re.sub(r"[^a-z0-9]", "", fold(r["supplier_group"]))][r["supplier_group"]] += 1
    best = {k: max(c, key=lambda g: (g != g.upper(), c[g], g)) for k, c in counts.items()}
    for r in rows:
        if r.get("supplier_group"):
            r["supplier_group"] = best[re.sub(r"[^a-z0-9]", "", fold(r["supplier_group"]))]


def set_known_suppliers(names) -> None:
    """Build matchers from the open data supplier names plus KNOWN_FIRMS."""
    seen = set()
    for alias, canon in ALIASES.items():
        CANON.append((re.compile(re.escape(fold(alias))), canon))
        seen.add(fold(alias))
    # longest names first; between 'Léger' and 'Leger', keep the accented spelling
    for n in sorted(set(names) | set(KNOWN_FIRMS), key=lambda n: (len(n), n != fold(n).title(), n), reverse=True):
        key = re.sub(r"\b(inc|ltd|limited|corporation|corp|partnership|lp|llp|group|the)\b\.?", "", n, flags=re.I)
        key = " ".join(key.replace(",", " ").split())
        if len(key) < 3 or fold(key) in seen:
            continue
        seen.add(fold(key))
        CANON.append((re.compile(r"(?<![\w])" + re.escape(fold(key)).replace(r"\ ", r"[\s-]+") + r"(?![\w])"), n))


def parse_supplier(text: str) -> str:
    candidates = []
    for rx in SUPPLIER_RES:
        for m in rx.finditer(text):
            s = m.group(1).strip(" .,;:-–")
            s = re.sub(r"^(?:the\s+)?(?:firm\s+)?", "", s, flags=re.I)
            if 3 <= len(s) <= 100 and not BAD_SUPPLIER.search(s) and re.search(r"[A-Za-z]", s):
                candidates.append(s)
    for c in candidates:
        out = clean_supplier(c)
        if out:
            return out
    return ""


def clean_supplier(s: str) -> str:
    """Turn a captured phrase into a firm name, or '' if it doesn't look like one.
    Known firms win; otherwise keep text up to a firm word such as 'Research' or 'Inc.'."""
    if not s:
        return ""
    fs = fold(s)
    found = [(m.start(), -len(m.group()), name) for rx, name in CANON for m in [rx.search(fs)] if m]
    if found:
        names, groups = [], set()
        for _, _, name in sorted(found):
            g = supplier_group(name)
            if g not in groups:
                groups.add(g)
                names.append(name)
        return " / ".join(names[:3])
    # "X Inc. et Y Research" / "X and Y Ltd." -> "X Inc. / Y Research" when both halves are firms
    parts = re.split(r"\s+(?:et|and)\s+", s.split(",")[0])
    if len(parts) == 2:
        both = [clean_supplier(x) for x in parts]
        if all(both):
            return " / ".join(both)
    s = s.split(",")[0].strip(" .,;:-–")
    if re.search(r"\d", s) or BAD_SUPPLIER.search(s):
        return ""
    m = FIRM_WORD.match(s)
    if not m:
        return ""
    out = m.group(1).strip(" .,;:-–")
    words = out.split()
    if not (1 <= len(words) <= 7) or not words[0][:1].isupper():
        return ""
    if len(words) == 1 and words[0].lower() in ("research", "recherche", "group", "groupe", "inc", "ltd"):
        return ""
    return out


def parse_contract_no(text: str) -> str:
    m = CONTRACT_NO.search(text)
    return m.group(1).rstrip("-/") if m else ""


HEADING = re.compile(r"executive summary|sommaire|résumé|summary of findings|key findings|"
                     r"faits saillants|introduction|background|contexte", re.I)


def excerpt(text: str) -> str:
    """Prefer prose right after an 'Executive summary' heading (skipping the
    table of contents, which is full of page numbers)."""
    best = None
    for m in HEADING.finditer(text):
        chunk = text[m.end(): m.end() + EXCERPT_CHARS]
        if len(chunk) < 400:
            continue
        digits = sum(c.isdigit() for c in chunk[:400]) / 400
        dots = chunk[:400].count("...") + chunk[:400].count("…")
        if digits < 0.04 and dots < 2:
            best = chunk
            break
    if best is None:
        best = text[min(len(text) // 10, 1500):][:EXCERPT_CHARS]
    best = best.strip(" :.-–")
    cut = best.rfind(" ")
    return best[:cut] if len(best) == EXCERPT_CHARS and cut > 0 else best

# --- open data -------------------------------------------------------------

def norm_por(s: str) -> str:
    s = re.sub(r"^\s*(?:POR|ROP|POE)\s*", "", s or "", flags=re.I)
    return re.sub(r"\s+", "", s)


def load_open_data() -> tuple[dict, dict]:
    raw = requests.get(OPEN_DATA_CSV, timeout=120).content.decode("utf-8-sig")
    by_por: dict[str, dict] = defaultdict(lambda: {"value": 0.0, "suppliers": [], "fy": []})
    by_url: dict[str, str] = {}
    for r in csv.DictReader(io.StringIO(raw)):
        por = norm_por(r.get("Project-nbr_No-projet", ""))
        if not por:
            continue
        p = by_por[por]
        try:
            p["value"] += float(r.get("FY-contract-value_EF-valeur-contrat") or 0)
        except ValueError:
            pass
        sup = (r.get("Supplier_Fournisseur_eng") or "").strip()
        if not re.search(r"[A-Za-zÀ-ÿ]{3}", sup) or re.fullmatch(r"\d{1,2}-[A-Za-z]{3}", sup):
            sup = ""  # data-entry slips such as "24-Sep"
        if sup and sup not in p["suppliers"]:
            p["suppliers"].append(sup)
        fy = (r.get("Fscl-yr_Ex-fin") or "").strip()
        if fy and fy not in p["fy"]:
            p["fy"].append(fy)
        for k in ("URL_eng", "URL_fra", "URL2_eng", "URL2_fra"):
            if r.get(k):
                by_url[r[k].strip()] = por
    return dict(by_por), by_url

# --- main ------------------------------------------------------------------

NEW_FIELDS = ["supplier", "supplier_group", "budget", "budget_source", "contract_number", "fiscal_year",
              "doc_supplier", "doc_contract_value", "details_checked"]


def pick_document(row: dict) -> str:
    if row.get("html_url"):
        return row["html_url"]
    if row.get("pdf_url"):
        return row["pdf_url"]
    others = [u for u in (row.get("other_files") or "").split(" | ") if u]
    for ext in (".docx", ".doc", ".rtf", ".html", ".htm"):
        for u in others:
            if u.lower().endswith(ext):
                return u
    return ""


CORRECTABLE = ("supplier", "budget", "contract_number")
EARLY_CORRECTABLE = ("por_number",)  # applied before the open-data join, which uses it


def apply_corrections(rows: list[dict], path: str, fields: tuple = CORRECTABLE) -> int:
    """Apply data/corrections.csv (report_url, field, value, source_note). Each correction was
    checked against the report itself; an empty value clears a wrong value. Only the given
    fields are applied: POR numbers first (EARLY_CORRECTABLE), the rest after the join."""
    if not os.path.exists(path):
        return 0
    by_url = {r["report_url"]: r for r in rows}
    n = 0
    with open(path, newline="", encoding="utf-8") as f:
        for c in csv.DictReader(f):
            url = (c.get("report_url") or "").strip()
            field = (c.get("field") or "").strip()
            if not url and not field:
                continue  # blank line
            if field in CORRECTABLE + EARLY_CORRECTABLE and field not in fields:
                continue  # handled by the other pass
            r = by_url.get(url)
            if not r or field not in fields:
                print(f"  ! skipped correction {c}", file=sys.stderr)
                continue
            value = (c.get("value") or "").strip()
            r[field] = value
            if field == "supplier":
                r["supplier_group"] = supplier_group(value)
            if field == "budget":
                r["budget_source"] = "correction" if value else ""
            n += 1
    return n


def fill_twins(rows: list[dict]) -> None:
    """The English and French listings of one study should agree: fill blanks from the twin.
    Never overwrites a value."""
    twins: dict[tuple, list] = defaultdict(list)
    for r in rows:
        if r["por_number"]:
            twins[(r["department_slug"], r["por_number"])].append(r)
    for group in twins.values():
        for k in ("supplier", "supplier_group", "budget", "budget_source", "contract_number"):
            val = next((g[k] for g in group if g.get(k)), "")
            for g in group:
                if not g.get(k):
                    g[k] = val


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="data/por_reports.csv")
    ap.add_argument("--text", default="data/search_text.json")
    ap.add_argument("--delay", type=float, default=0.2)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--max-docs", type=int, default=0, help="limit report files read this run (0 = no limit)")
    ap.add_argument("--recheck", action="store_true",
                    help="also re-read report files whose supplier or budget is still blank (after a parser fix)")
    ap.add_argument("--corrections", default="data/corrections.csv")
    args = ap.parse_args()

    with open(args.csv, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fields = list(reader.fieldnames or [])
        rows = list(reader)
    for k in NEW_FIELDS:
        if k not in fields:
            fields.append(k)
    # POR numbers mistyped in the archive listing (checked against the report itself)
    n_por = apply_corrections(rows, args.corrections, EARLY_CORRECTABLE)
    if n_por:
        print(f"Applied {n_por} POR-number corrections")
    texts: dict[str, str] = {}
    if os.path.exists(args.text):
        with open(args.text, encoding="utf-8") as f:
            texts = json.load(f)

    try:
        by_por, by_url = load_open_data()
    except Exception as e:
        print(f"Open data download failed ({e}); keeping report-file values only", file=sys.stderr)
        by_por, by_url = {}, {}
    set_known_suppliers(s for p in by_por.values() for s in p["suppliers"])

    # 1. Read report files not read before
    todo = [r for r in rows if not r.get("details_checked")
            or (args.recheck and not (r.get("supplier") and r.get("budget")))]
    if args.max_docs:
        todo = todo[: args.max_docs]
    today = dt.date.today().isoformat()
    print(f"Reading {len(todo)} report files")
    done = [0]

    def work(row):
        url = pick_document(row)
        text = ""
        if url:
            raw = download(url, args.delay)
            if raw:
                try:
                    text = extract_text(url, raw)
                except Exception as e:
                    print(f"  ! could not read {url}: {e}", file=sys.stderr)
        front = text[:FRONT_CHARS]
        row["doc_supplier"] = parse_supplier(front)
        row["doc_contract_value"] = parse_value(front)
        row["contract_number"] = parse_contract_no(front)
        row["details_checked"] = today
        if text:
            texts[row["report_url"]] = excerpt(text)
        done[0] += 1
        if done[0] % 100 == 0:
            print(f"  {done[0]}/{len(todo)}", flush=True)

    with ThreadPoolExecutor(args.workers) as pool:
        list(pool.map(work, todo))

    # 2. Join the open data (refreshed every run)
    matched = 0
    for r in rows:
        url_match = by_url.get(r["report_url"])
        por = url_match or (r["por_number"] if r["por_number"] in by_por else "")
        od = by_por.get(por)
        if od and not url_match and r.get("doc_supplier") and r.get("doc_contract_value"):
            # matched on number only, and the report names a different firm: trust the report
            od_groups = {supplier_group(s) for s in od["suppliers"]}
            if supplier_group(r["doc_supplier"]) not in od_groups:
                od = None
        if od:
            matched += 1
            r["supplier"] = " / ".join(od["suppliers"]) or clean_supplier(r.get("doc_supplier", ""))
            doc_val = r.get("doc_contract_value", "")
            if doc_val and float(doc_val) > MAX_REPORT_VALUE:
                doc_val = ""
            r["budget"] = f"{od['value']:.2f}" if od["value"] else doc_val
            r["budget_source"] = "open data" if od["value"] else ("report" if r["budget"] else "")
            r["fiscal_year"] = ", ".join(sorted(od["fy"]))
        else:
            r["supplier"] = clean_supplier(r.get("doc_supplier", ""))
            r["budget"] = r.get("doc_contract_value", "")
            if r["budget"] and float(r["budget"]) > MAX_REPORT_VALUE:
                r["budget"] = ""
            r["budget_source"] = "report" if r["budget"] else ""
            r["fiscal_year"] = ""

    for r in rows:
        r["supplier_group"] = supplier_group(r["supplier"])

    # The English and French listings of one study should agree: fill gaps from the twin
    fill_twins(rows)

    # 3. Checked manual corrections win over everything else (data/corrections.csv)
    n_fix = apply_corrections(rows, args.corrections)
    if n_fix:
        print(f"Applied {n_fix} corrections from {args.corrections}")
    fill_twins(rows)  # a correction on one language also fills a blank twin
    unify_groups(rows)

    print(f"Open data matched {matched} listings; "
          f"budget known for {sum(1 for r in rows if r['budget'])}, "
          f"supplier for {sum(1 for r in rows if r['supplier'])} of {len(rows)}")

    with open(args.csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    keep = {r["report_url"] for r in rows}
    with open(args.text, "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in sorted(texts.items()) if k in keep}, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Wrote {args.csv} and {args.text}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
