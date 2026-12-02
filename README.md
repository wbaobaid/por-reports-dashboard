# POR Reports Dashboard

A daily-updated CSV and dashboard of every **Government of Canada Public Opinion
Research (POR) report** in the Library and Archives Canada archive:
<https://epe.lac-bac.gc.ca/100/200/301/pwgsc-tpsgc/por-ef/>

| File | What it does |
|---|---|
| `scraper.py` | Crawls the archive (departments, then years, then reports) and writes `data/por_reports.csv` |
| `.github/workflows/update-data.yml` | Runs the scraper every day at 09:17 UTC and commits the CSV when it changes |
| `index.html` | The dashboard. It reads `data/por_reports.csv` from the same site, so it shows the new data after each daily run |
| `data/por_reports.csv` | The data |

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

Most studies are listed twice, once in English and once in French. The
dashboard counts **studies** (unique POR numbers) and **listings** (rows) separately.

## Setup

1. **Turn on GitHub Pages:** *Settings → Pages → Build and deployment → Source:
   Deploy from a branch → `main` / `(root)`*. The dashboard is then at
   `https://<your-user>.github.io/<repo-name>/`.
2. **Let the workflow push:** *Settings → Actions → General → Workflow
   permissions → Read and write permissions*.
3. **Run it once by hand** if you like: *Actions → Update POR reports CSV → Run workflow*.

GitHub pauses scheduled workflows in repositories that have had no activity for
60 days. The daily data commits count as activity as long as the archive keeps
changing. If the workflow does get paused, re-enable it from the Actions tab.

## Run locally

```bash
pip install -r requirements.txt
python scraper.py                    # full crawl, ~5,000 reports
python -m http.server 8000           # then open http://localhost:8000
```

The first run fetches every report page. After that, only new reports are
fetched in full, because report pages don't change. If a crawl finds far fewer
reports than the previous CSV (for example, during a site outage), the scraper
keeps the old file and exits with an error rather than overwriting the data.

## Notes

- The archive shows a disclaimer before its subfolders. Its "Continue" button only
  sets the cookie `disclaimed=1`, and the scraper sends that cookie.
- Requests are spaced out (4 workers, 0.2 s pause each) to stay light on the
  archive's server.
