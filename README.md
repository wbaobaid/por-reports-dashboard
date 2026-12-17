# Public Opinion Research Reports Explorer (unofficial)

> **Disclaimer.** This is an independent, volunteer project. It is **not an official
> Government of Canada website**, and it is not affiliated with, endorsed by, or
> maintained by the Government of Canada, Library and Archives Canada (LAC), or Public
> Services and Procurement Canada (PSPC). The data is compiled automatically and may
> contain errors, omissions or outdated information; supplier names and budgets in
> particular may be incomplete or wrong. **Do not rely on it as your only source**:
> always check facts against the original reports and official government sources.
> It is provided "as is", without warranty of any kind, and to the fullest extent
> permitted by law the creator accepts no liability for any loss or damage arising
> from its use. Nothing here is legal, financial or professional advice. The reports
> remain © His Majesty the King in Right of Canada; this project links to them and
> stores short excerpts only to make them searchable. Contains information licensed
> under the [Open Government Licence – Canada](https://open.canada.ca/en/open-government-licence-canada).
> Found an error? Please [open an issue](https://github.com/wbaobaid/por-reports-dashboard/issues).
> Full bilingual text: [`disclaimer.html`](disclaimer.html).

A daily-updated CSV and dashboard of every **Government of Canada Public Opinion
Research (POR) report** in the Library and Archives Canada archive
(<https://epe.lac-bac.gc.ca/100/200/301/pwgsc-tpsgc/por-ef/>), with each study's
supplier and budget joined from the PSPC open data set
[Data Extracts from Annual Reports on Government of Canada Public Opinion Research Activities](https://open.canada.ca/data/en/dataset/543297c5-b7f7-46da-8fcd-7ba03c77b088)
and from the reports themselves.

The dashboard is **bilingual**: an English / Français button switches the whole
page. Each study is listed once, under its English title in English and its
French title in French (studies published in only one language show in that
language, with a link to the other version when there is one). The choice is
remembered, and French-language browsers open in French.

It has keyword search (titles, suppliers, POR numbers and an excerpt
of each report), multi-select department and research-firm filters, a
year filter, budget totals, and a paged list of reports (5, 10, 20, 50 or 100 per
page). Filters are kept in the page address, so a filtered view can be shared as a link.
Click the known-budget total to cycle between all studies, studies with a known budget,
and studies without one. The research-firms tile similarly filters studies with or
without a named firm.

| File | What it does |
|---|---|
| `scraper.py` | Crawls the archive (departments, then years, then reports) and writes `data/por_reports.csv` |
| `details.py` | Adds supplier, budget and contract number to the CSV (open data + report files) and writes `data/search_text.json` |
| `.github/workflows/update-data.yml` | Runs both scripts every day at 09:17 UTC and commits the data when it changes |
| `.github/workflows/check-site.yml` | Runs on every change to a page: fails if text was saved in the wrong encoding or a page script no longer parses |
| `.github/copilot-instructions.md` | Rules for GitHub Copilot and other AI assistants editing this repository (encoding, bilingual text, versions, data) |
| `disclaimer.html` | The bilingual disclaimer page, linked from the dashboard |
| `changelog.html` | The bilingual "What's new" page: every version and what changed |
| `CHANGELOG.md` | The same version history, in English |
| `index.html` | The dashboard. It reads `data/por_reports.csv` from the same site, so it shows the new data after each daily run |
| `data/por_reports.csv` | The data |
| `data/corrections.csv` | Hand-checked corrections applied on every run (see below) |
| `data/search_text.json` | About 1,200 characters of each report (its executive summary where one is found), for keyword search |

## CSV columns

| Column | Example |
|---|---|
| `por_number` | `052-23` (older entries use the format `2003-1032`) |
| `language` | `EN` / `FR` (blank when the archive doesn't say) |
| `title` | Report title as listed in the archive |
| `department_en`, `department_fr`, `department_slug` | Department that commissioned the study |
| `year` | The archive's year folder |
| `report_url` | The report's page in the archive (or the file itself, for older entries) |
| `pdf_url`, `html_url`, `summary_url` | Direct links to the report files, when they exist |
| `data_urls`, `other_files` | Data tables (CSV/Excel) and other files such as Word documents, separated by ` \| ` |
| `first_seen` | Date the scraper first found the report. The first run stamps every row with the same date; later dates mark new reports |
| `supplier` | Research firm. From the open data when the study is in it, otherwise from the report ("Supplier name", "Prepared by") |
| `supplier_group` | The firm under one name across years, e.g. `Ipsos-Reid Corporation` and `Ipsos Limited Partnership` → `Ipsos` |
| `budget` | Contract value in dollars. Open data value (summed over fiscal years) when available, otherwise the value stated in the report |
| `budget_source` | `open data`, `report` or `correction` |
| `contract_number`, `fiscal_year` | From the report and the open data |
| `doc_supplier`, `doc_contract_value`, `details_checked` | What was read from the report file, and when (so each file is read only once) |

**About budgets:** the open data covers fiscal years 2015-16 onward. Reports
began stating their contract value around 2014, so most older studies have no
known budget, and totals cover only the studies that do.

Most studies are listed twice, once in English and once in French. The
dashboard counts **studies** (unique POR numbers) and **listings** (rows) separately.

## Corrections

`data/corrections.csv` holds values checked by hand against the reports, for cases the
automatic reading gets wrong. `details.py` applies it last on every run, so these values
survive the daily update (editing `data/por_reports.csv` directly would not).

| Column | Meaning |
|---|---|
| `report_url` | The row to correct (as in `data/por_reports.csv`) |
| `field` | `supplier`, `budget` or `contract_number` |
| `value` | The correct value; leave it empty to clear a wrong value |
| `source_note` | Where the value comes from, e.g. the quoted line of the report |

After improving the parsing rules, `python details.py --recheck` re-reads the reports whose
supplier or budget is still blank.

## Setup

The live dashboard is at **https://ca.por-rop.workers.dev**, hosted free on Cloudflare
Workers.

1. **Hosting on Cloudflare (current):** a Cloudflare Workers project connected to this
   repository's `main` branch, with no build step. Each push to `main`, including the
   daily data commit, redeploys the site within a minute or two. The project's
   *Deployments* tab shows each build ("Ready" means it worked).
   - **Alternative, GitHub Pages:** *Settings → Pages → Build and deployment → Source:
     Deploy from a branch → `main` / `(root)`*. The dashboard is then at
     `https://<your-user>.github.io/<repo-name>/`.
2. **Run it once by hand** if you like: *Actions → Update POR reports CSV → Run workflow*.

GitHub pauses scheduled workflows in repositories that have had no activity for
60 days. The daily data commits count as activity as long as the archive keeps
changing. If the workflow does get paused, re-enable it from the Actions tab.

## Versions

The current version is shown at the bottom of the dashboard. Each release raises the
number by 0.01: **0.11, 0.12, 0.13** and so on; 1.0 will mark the first stable release.
Daily data refreshes are not versions. `CHANGELOG.md` links each version to the code as it was then.

To release a new version:
1. Change `VERSION` near the top of the script in `index.html`.
2. Add the entry at the top of `RELEASES` in `changelog.html` (English and French) and in `CHANGELOG.md`.
3. Commit. Optionally, create a matching release on GitHub (*Releases → Draft a new release*, tag `v0.18` and so on).

The full step-by-step release procedure, the editing rules (UTF-8, both languages) and an
owner checklist are in [`.github/copilot-instructions.md`](.github/copilot-instructions.md),
which GitHub Copilot also reads automatically.

## Run locally

```bash
pip install -r requirements.txt
python scraper.py                    # full crawl, ~5,000 reports
python details.py                    # suppliers, budgets, search text (first run reads ~5,000 files)
python -m http.server 8000           # then open http://localhost:8000
```

The first run fetches every report page and file. After that, only new reports are
fetched in full, because report pages don't change. The open data is downloaded
again every run, so budget and supplier updates there flow through. If a crawl finds far fewer
reports than the previous CSV (for example, during a site outage), the scraper
keeps the old file and exits with an error rather than overwriting the data.

## Notes

- The archive shows a disclaimer before its subfolders. Its "Continue" button only
  sets the cookie `disclaimed=1`, and the scraper sends that cookie.
- Requests are spaced out (4 workers, 0.2 s pause each) to stay light on the
  archive's server.
