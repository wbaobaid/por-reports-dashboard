#!/usr/bin/env python3
"""Crawl the Library and Archives Canada copy of the Government of Canada
Public Opinion Research (POR) reports and write them to a CSV file.

Site layout (static HTML, three levels):
    por-ef/index.html                     -> departments
    por-ef/<dept>/index.html              -> years
    por-ef/<dept>/<year>/index.html       -> reports (one entry per language)
    por-ef/<dept>/<year>/<report>/index.html -> report files (HTML, PDF, CSV...)

The archive shows a disclaimer page first. Its "Continue" button only sets the
cookie ``disclaimed=1``, so the crawler sends that cookie.

Report pages never change once published, so their file lists are cached in the
previous CSV and only new reports are fetched in full. Rows also keep the date a
report was first seen, which the dashboard uses for "recently added".
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin

import requests

BASE = "https://epe.lac-bac.gc.ca/100/200/301/pwgsc-tpsgc/por-ef/"
LINK_RE = re.compile(r'<A\s+HREF="([^"]+)"[^>]*>(.*?)</A>', re.I | re.S)
TAG_RE = re.compile(r"<[^>]+>")
# "POR 052-23 - Title" (recent) or "2003-1032 - Title" (older)
# English "POR", French "ROP" / "POE"
POR_RE = re.compile(r"^\s*(?:POR|ROP|POE)\s*([0-9]{2,4}\s*-\s*[0-9A-Za-z]+)\s*[-–:]?\s*(.*)$", re.I | re.S)
# Without the "POR" prefix, insist on a " - " separator so titles that start
# with a fiscal year ("2023-24 Survey of ...") aren't read as a POR number.
OLD_POR_RE = re.compile(r"^\s*([0-9]{2,4}\s*-\s*[0-9]{2,6}[A-Za-z]?)(?:\s+[-–]\s+(.*))?$", re.S)
# ".../052-23-e/", ".../2003-1032-e.pdf", ".../2003-1032-f.doc"
LANG_RE = re.compile(r"-([ef])(?:/|\.[a-z0-9]+)?$", re.I)
FILE_RE = re.compile(r"\.(pdf|docx?|pptx?|xlsx?|rtf|txt|zip|wpd)$", re.I)

FIELDS = [
    "por_number", "language", "title", "department_en", "department_fr",
    "department_slug", "year", "report_url", "pdf_url", "html_url",
    "summary_url", "data_urls", "other_files", "first_seen",
]

session = requests.Session()
session.headers.update({"User-Agent": "por-reports-dashboard (+GitHub Actions)"})
session.cookies.set("disclaimed", "1", domain="epe.lac-bac.gc.ca", path="/")


def get(url: str, delay: float) -> str | None:
    """Fetch a page, retrying a few times. Returns None on a 404."""
    for attempt in range(4):
        try:
            time.sleep(delay)
            r = session.get(url, timeout=60)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            raw = r.content
            try:  # pages are a mix of UTF-8 and Windows-1252
                return raw.decode("utf-8")
            except UnicodeDecodeError:
                return raw.decode("cp1252", errors="replace")
        except requests.RequestException as e:
            if attempt == 3:
                print(f"  ! giving up on {url}: {e}", file=sys.stderr)
                return None
            time.sleep(2 ** attempt * 3)
    return None


def clean(text: str) -> str:
    return " ".join(html.unescape(TAG_RE.sub(" ", text)).split())


def links(page: str, page_url: str) -> list[tuple[str, str]]:
    out = []
    for href, text in LINK_RE.findall(page):
        href = href.strip()
        if href.startswith(("mailto:", "#", "javascript:")):
            continue
        # a few links point at a folder without a trailing slash
        if not href.endswith("/") and "." not in href.rsplit("/", 1)[-1]:
            href += "/"
        out.append((urljoin(page_url, href), clean(text)))
    return out


def folder(url: str) -> str:
    return url[: -len("index.html")] if url.endswith("index.html") else url


def parse_report_page(page: str, url: str) -> dict:
    files = {"pdf_url": "", "html_url": "", "summary_url": "", "data": [], "other": []}
    for href, label in links(page, url):
        lab = label.lower()
        if "summary" in lab or "sommaire" in lab or "résumé" in lab:
            files["summary_url"] = files["summary_url"] or href
        elif href.lower().endswith(".pdf"):
            files["pdf_url"] = files["pdf_url"] or href
        elif re.search(r"\.(csv|xlsx?|zip|txt|sav)$", href, re.I):
            files["data"].append(href)
        elif href.lower().endswith((".html", ".htm")) and not href.endswith("index.html"):
            files["html_url"] = files["html_url"] or href
        else:
            files["other"].append(href)
    return files


def load_previous(path: str) -> dict[str, dict]:
    if not os.path.exists(path):
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {row["report_url"]: row for row in csv.DictReader(f)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/por_reports.csv")
    ap.add_argument("--delay", type=float, default=0.2, help="seconds between requests per worker")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit-depts", type=int, default=0, help="for testing")
    args = ap.parse_args()

    previous = load_previous(args.out)
    today = dt.date.today().isoformat()

    root = get(BASE, args.delay)
    if not root:
        print("Could not load the index page", file=sys.stderr)
        return 1
    depts = []
    for href, label in links(root, BASE):
        if not href.startswith(BASE) or href == BASE:
            continue
        en, _, fr = label.partition(" = ")
        slug = folder(href)[len(BASE):].strip("/")
        depts.append({"url": href, "slug": slug, "en": en.strip(), "fr": fr.strip()})
    if args.limit_depts:
        depts = depts[: args.limit_depts]
    print(f"{len(depts)} departments")

    # Level 2 + 3: years and report listings
    def crawl_dept(d):
        rows = []
        page = get(d["url"], args.delay)
        if not page:
            return rows
        for year_url, year_label in links(page, d["url"]):
            if not year_url.startswith(folder(d["url"])):
                continue
            year_page = get(year_url, args.delay)
            if not year_page:
                continue
            for rep_url, rep_label in links(year_page, year_url):
                if not rep_url.startswith(folder(year_url)):
                    continue
                m = POR_RE.match(rep_label) or OLD_POR_RE.match(rep_label)
                por, title = (re.sub(r"\s+", "", m.group(1)), m.group(2) or "") if m else ("", rep_label)
                title = title.lstrip("-–: ") or rep_label
                lm = LANG_RE.search(folder(rep_url).rstrip("/"))
                lang = {"e": "EN", "f": "FR"}.get(lm.group(1).lower(), "") if lm else ""
                rows.append({
                    "por_number": por, "language": lang, "title": title.strip(),
                    "department_en": d["en"], "department_fr": d["fr"],
                    "department_slug": d["slug"], "year": year_label.strip(),
                    "report_url": rep_url,
                })
        print(f"  {d['slug']}: {len(rows)} reports", flush=True)
        return rows

    with ThreadPoolExecutor(args.workers) as pool:
        rows = [r for batch in pool.map(crawl_dept, depts) for r in batch]

    # Level 4: report pages — only for reports we have not seen before
    def fill(row):
        old = previous.get(row["report_url"])
        if old:
            # keep file links plus anything details.py added (supplier, budget...)
            for k, v in old.items():
                if k not in row:
                    row[k] = v
            return row
        row["first_seen"] = today
        url = row["report_url"]
        if FILE_RE.search(url):  # older entries link straight to a file
            is_pdf = url.lower().endswith(".pdf")
            row.update(pdf_url=url if is_pdf else "", html_url="", summary_url="",
                       data_urls="", other_files="" if is_pdf else url)
            return row
        page = get(row["report_url"], args.delay)
        f = parse_report_page(page, row["report_url"]) if page else {
            "pdf_url": "", "html_url": "", "summary_url": "", "data": [], "other": []}
        row.update(pdf_url=f["pdf_url"], html_url=f["html_url"], summary_url=f["summary_url"],
                   data_urls=" | ".join(f["data"]), other_files=" | ".join(f["other"]))
        return row

    new = sum(1 for r in rows if r["report_url"] not in previous)
    print(f"{len(rows)} reports in total, {new} new — fetching their pages")
    with ThreadPoolExecutor(args.workers) as pool:
        rows = list(pool.map(fill, rows))

    # Never wipe the data because of a bad crawl
    if previous and len(rows) < 0.9 * len(previous):
        print(f"Only {len(rows)} reports found vs {len(previous)} before; keeping the old file.",
              file=sys.stderr)
        return 1

    rows.sort(key=lambda r: (r["department_en"].lower(), r["year"], r["por_number"], r["language"]))
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    extra = []  # columns added by details.py
    for r in previous.values():
        extra = [k for k in r if k not in FIELDS]
        break
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS + extra, restval="")
        w.writeheader()
        w.writerows(rows)
    print(f"Wrote {len(rows)} rows to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
