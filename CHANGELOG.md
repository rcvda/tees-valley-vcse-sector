# Changelog — Tees Valley VCSE Sector (data)

All notable changes to the published data and the runner, most recent first.
Routine weekly snapshots (every Monday, automated via `.github/workflows/weekly-snapshot.yml`)
are not listed individually — see the git history. Dates are the day the change was made.

**Provenance note.** Points from 2026-11-24 onward are live weekly captures from Find That
Charity. The five earlier anchors (2019-01-01, 2022-01-01, 2024-10-01, 2026-03-01, 2026-09-08)
are **reconstructed** from archived register data (Charity Commission / FCA Mutuals / Companies
House), not live captures — treat them as reconstructed estimates.

## 2026-12-30 — Charity email presence (Digital Presence)

- New derived field `has_email` / `no_email` / `email_pct` on each scope of the recent snapshots: active registered charities with and without a recorded email. Charities only — the other registers carry no email.
- Source: the Charity Commission’s monthly `publicextract.charity` (`charity_contact_email`), which the weekly Find That Charity feed does not carry. `build_charity_email.py` distils an extract to `data/charity-email-presence.txt.gz` (presence only — registered charity numbers that have an email, never the addresses); `build_snapshot.py` joins it each run; `backfill_charity_email.py` applied it to the existing captures (2026-11-24 → 2026-12-28) from their member CSVs. Refreshed when a new extract is filed.
- Additive and derived; published counts are unchanged. Not present on the reconstructed anchors (built from counts, not records).

## 2026-12-29 — VCFSE density derived field

- Added `vcse_density` to every area block in `data/tees-valley-vcse-aggregates.json` (five boroughs + Tees Valley): active based-in orgs per 10,000 people = active / ONS mid-year population x 10,000 (1dp), identical to the England benchmark and Local Evidence Dashboard. Additive and derived — it rides on the already-published `active` count and never recomputes or alters any count or total.
- Denominator is **time-varying**: each point uses its own calendar-year ONS mid-year estimate (Nomis NM_2002_1), carrying the latest held year forward for points past the newest estimate. Committed as `data/population-mid-year.csv` (built by `build_population.py`); the weekly runner (`build_snapshot.py`) now derives density on each run, and `backfill_density.py` applied it to all existing points.

## 2026-12-23 — Registered-office postcode + sub-borough geography (2021 LSOA)

- The build now captures each organisation's registered-office **postcode** (previously blank -
  FTC's CSV location export does not populate it; the per-org record does) into the `postalCode`
  column, and derives **`hqLSOA`** (2021 LSOA, E01) from it. Postcode is cached in
  `data/cache/hq_geocodes.json` alongside the HQ geocode.
- LSOA is resolved offline from a committed slim ONSPD lookup (`data/cache/postcode_lsoa21.csv.gz`,
  built by `build_postcode_lsoa.py` from ONSPD Aug 2026, OGL v3.0), filtered to the five Tees
  Valley authorities plus County Durham and North Yorkshire. 2021 LSOAs match the Local Evidence
  Dashboard (the Indices of Deprivation 2025 are published on 2021 LSOAs).
- The aggregates gain an additive **`by_lsoa`** block per snapshot: active VCSE counts per 2021
  LSOA, each keyed to its headline borough so the sub-borough sums reconcile exactly to the borough
  totals. The borough blocks are unchanged.
- Go-forward only: earlier snapshots keep a blank `postalCode` and carry no `hqLSOA`; sub-borough
  geography is not back-filled.
- Verified on the 2026-12-14 universe: 2,457/2,457 postcodes resolved, 0 unresolved, 0 border
  mismatches; by_lsoa reconciles to every borough total.

## 2026-12-18 — CIC legal-form split completed across the series; reproducible

- The CIC legal-form split (`social_enterprise.cic_structure`: shares / guarantee / converted)
  is now populated on **every** point, the five reconstructed anchors included, each summing
  exactly to that point's published CIC count.
- Historical anchors backfilled reproducibly by `backfill_cic_structure_historical.py` (offline,
  from committed inputs: the 2026-11-25 FtC universe, the CH company-type cache, and
  `reconstruction/inputs/cic-dissolution-dates-ftc-gaps.csv`). Method: shares and converted are
  counted from the CICs active-as-at each date (FtC dates + CH dissolution dates where FtC lacks
  them), classified by CH company type; guarantee is the residual to the published count. Verified
  to reproduce the live 2026-11-25 split exactly (385 → 35 / 349 / 1).
- Weekly runner now self-refreshes the CIC company-type cache (`refresh_cic_company_types.py`)
  and re-runs `backfill_cic_structure.py`, so the split no longer drops out on new snapshots.
- Dropped the broken **2026-11-30** snapshot point from the published series (its CIC fetch
  returned empty at capture; unrecoverable, 1 Dec covers it). The raw capture is retained on disk.

## 2026-12-09 — Licence

- Relicensed the data CC BY-NC-SA 4.0 → **CC BY 4.0** (derived from OGL source); rationale
  documented; Zenodo deposit metadata added.

## 2026-12-07/08 — Runner resilience

- Parallelised the linked-date and HQ organisation-record fetches so the runner survives Find
  That Charity bulk re-imports; live progress output.

## 2026-11-30 — Income/workforce basis + cross-border dedupe + register reconstruction

- Income and workforce are **charities-only** (only charities file these through their registers);
  counting non-charities wrongly swelled "no income".
- Corrected cross-border `linked_orgs` de-duplication (active-only, different register prefix);
  applied to the stored 2026-11-25 snapshot.
- Added the reproducible register reconstruction `reconstruct_income_workforce.py` and its
  committed inputs; per-borough income reconciled to the Tees Valley total.

## 2026-11-29 — Registered societies

- Registered societies reclassified from the **FCA Mutuals Public Register** (Act / species, then
  co-operative vs community-benefit basis); runner reads an `fca_society_types.json` cache.
- Historical society sub-types reconstructed for the 2019/2022/2024/2026-03 anchors.

## 2026-11-28 — Reconstructed historical anchors

- Added the reconstructed anchors **2019 / 2022 / 2024-10 / 2026-03** (counts, founding decade,
  income, workforce, legal form, projection), placed to borough on a registered-address basis.
  These are reconstructed estimates, not live captures (see the provenance note above).
- Removed 11 partial seed snapshots (single-borough / single-segment ad-hoc exports); kept only
  full four-segment × five-borough snapshots.

## 2026-11-26 — Social-enterprise detail

- CIC legal form (shares vs guarantee) added from Companies House public company pages; backfilled
  2026-11-24/25.
- Added ONS turnover (income) bands to the runner.

## 2026-11-24/25 — Initial release

- Weekly based-in VCSE sector snapshot runner, GitHub Actions workflow, and seed time series.
- Weekly analytics aggregates (by type, legal form, decade founded, income, size, concentration,
  digital, NAVCA membership, ten largest); social-enterprise types; workforce.
- 2026-09-08 analytics backfilled from the September per-org workbook (matches published figures).
- Everything fetched preserved — raw FtC exports, full org records, all CSV columns
  (per RCVDA `DATA-STANDARD.md`).
