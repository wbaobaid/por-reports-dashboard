# Changelog

All notable changes to the Public Opinion Research Reports Explorer are listed here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Each release raises the version number by 0.01 (0.11, 0.12, 0.13 and so on);
version 1.0 will mark the first stable release.

The data itself is refreshed every day by an automated job; those daily data updates
are not versions. Versions track changes to the dashboard and the data collection.

A bilingual version of this log is on the dashboard's "What's new" page (`changelog.html`).

## [0.21] - 2026-12-23

### Added
- Download the reports that match your filters as a CSV file, with the button above the list.

### Changed
- The list now shows the most recently added reports first, then the newest year and the
  highest POR number. Click a column heading to sort another way.

### Fixed
- Corrected the supplier and budget of Agriculture and Agri-Food Canada POR 001-21 (French
  listing) and the budget of Natural Resources Canada POR 089-18, and the POR number of an
  Innovation, Science and Economic Development Canada study (059-22, not 059-23), checked
  against the reports and the government's annual POR reports.
- A supplier corrected on one language version of a report now also fills in the other
  language version when it is blank.

## [0.20] - 2026-12-17

### Added
- Click the budget total to cycle between all studies, studies with a known budget and studies without one.
- Click the research-firms total to show studies with a named firm, studies without one or all studies.

## [0.19] - 2026-12-17

### Fixed
- Research firms that appear under several spellings, or under both an English and a French
  name (for example Phase 5, Decima and Circum), are now counted once, so the number of
  research firms is more accurate.

## [0.18] - 2026-12-09

### Added
- Verified supplier, budget and contract-number corrections for reports from 2010 to 2025.

## [0.17] - 2026-12-09

### Fixed
- The dashboard failed to load because of a character-encoding error introduced in an edit.

### Added
- "First seen" column: the date each report was first found in the archive.
- Click the "Added in last 30 days" number to list only those reports; click again to show all.

## [0.16] - 2026-12-03

### Fixed
- More budgets and suppliers are read from the reports: "Contracted Value",
  "Valeur de contrat", "Nom des fournisseurs" and firm names with or without accents
  (such as Léger) are now recognized.
- A budget misread as $5.3 million (Official Languages survey, 2016) now shows the
  correct $52,665.69.
- A contract shared by several studies is counted once in the budget totals and charts.

### Added
- `data/corrections.csv` for values checked by hand against the reports. Corrected
  budgets are labelled "corrected" on the dashboard.

## [0.15] - 2026-12-02

### Fixed
- The department and research firm charts now follow every filter. Selecting
  departments shows only those departments' figures in all charts and tiles.

### Added
- "What's new" page listing every version, in English and French.
- Version number shown at the bottom of the dashboard.

## [0.14] - 2026-12-02

### Added
- Disclaimer page (English and French), linked from a notice under the title and from
  the bottom of the dashboard.
- Open Government Licence – Canada attribution.
- "Research firms" tile: how many firms appear in the filtered studies.

### Changed
- Renamed to "Public Opinion Research Reports Explorer (unofficial)".

### Removed
- "Median budget" tile.

## [0.13] - 2026-12-02

### Added
- English / Français button that switches the whole dashboard, remembers the choice,
  and opens in French for French-language browsers.
- Link from each report to its version in the other language.

### Changed
- The reports list shows each study once, in the chosen language, instead of separate
  English and French rows. Studies published in one language only appear in that language.
- Keyword search covers both languages.

### Removed
- "English & French / English only / French only" filter, replaced by the language button.

## [0.12] - 2026-12-02

### Added
- Supplier and budget for each study, from the PSPC open data on public opinion research
  and from the reports themselves.
- Keyword search across report excerpts, with highlighted matches.
- Multi-select filters for departments and research firms.
- Budget tiles and a "known budget per year" chart; "top research firms" chart.
- Choice of 5, 10, 20, 50 or 100 reports per page.
- Filters kept in the page address so a view can be shared as a link.

## [0.11] - 2026-12-02

### Added
- CSV of every report in the Library and Archives Canada public opinion research archive.
- Daily automatic update of the CSV through GitHub Actions.
- Dashboard with summary tiles, studies-per-year and top-departments charts,
  filters, and a searchable list of reports.

[0.21]: https://github.com/wbaobaid/por-reports-dashboard/tree/main
[0.20]: https://github.com/wbaobaid/por-reports-dashboard/tree/b2f974e
[0.19]: https://github.com/wbaobaid/por-reports-dashboard/tree/fd7159b
[0.18]: https://github.com/wbaobaid/por-reports-dashboard/tree/fd4b313
[0.17]: https://github.com/wbaobaid/por-reports-dashboard/tree/4a5cbc0
[0.16]: https://github.com/wbaobaid/por-reports-dashboard/tree/a08999a
[0.15]: https://github.com/wbaobaid/por-reports-dashboard/tree/896122b
[0.14]: https://github.com/wbaobaid/por-reports-dashboard/tree/89986c0
[0.13]: https://github.com/wbaobaid/por-reports-dashboard/tree/014d20e
[0.12]: https://github.com/wbaobaid/por-reports-dashboard/tree/767bc01
[0.11]: https://github.com/wbaobaid/por-reports-dashboard/tree/cebe284
