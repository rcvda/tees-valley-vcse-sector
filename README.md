# Tees Valley VCSE Sector Size - a living time series

A weekly-updated count of the registered Voluntary, Community and Social
Enterprise (VCSE) organisations **based in** each Tees Valley local authority -
registered charities and CIOs, Community Interest Companies, registered
societies / mutuals, and Community Amateur Sports Clubs.

"Based in" means the organisation's registered office (HQ) is in the borough -
the canonical headline measure. (The wider "operating from" / area-of-benefit
count is a separate, secondary measure and is not published here.)

## How it updates

`build_snapshot.py` runs every Monday via GitHub Actions
(`.github/workflows/weekly-snapshot.yml`). Each run queries
[Find That Charity](https://findthatcharity.uk) for every Tees Valley borough,
applies the based-in + registered-VCSE filter, and writes:

Nothing fetched is discarded (RCVDA `DATA-STANDARD.md` §2-3, preserve by default).

- `data/snapshots/<date>/raw/<LA code>-<Borough>.csv.gz` - the five Find That Charity
  location exports exactly as downloaded, unfiltered (every organisation FTC returns
  for the area, before the based-in and VCSE filters).
- `data/snapshots/<date>/records.jsonl.gz` - the full FTC organisation record (JSON)
  for every based-in VCSE organisation that week: address, finances, employees,
  volunteers, trustees, description, links and all other fields.
- `data/snapshots/<date>/<Borough>.csv` - one row per based-in VCSE organisation (the
  audit trail for that week). Columns: the 10 original columns (`id`, `name`,
  `charityNumber`, `companyNumber`, `postalCode`, `segment`, `active` (1/0),
  `dateRegistered`, `dateRemoved`, `latestIncome`), then every other column of the FTC
  export (`url`, `latestIncomeDate`, `dateModified`, `orgIDs`, `linked_orgs`,
  `linked_orgs_verified`, `organisationType`, `organisationTypePrimary`, `source`, plus any
  FTC adds later), then `latestFinancialYearEnd`, `latestSpending`, `latestEmployees`,
  `latestVolunteers`, `trusteeCount`, `description`, `telephone`, `email` from the full
  record, then `borough`, `laCode`, `hqGeoCode`, `hqLSOA` (the 2021 LSOA of the
  registered-office postcode).
- `data/tees-valley-vcse-aggregates.json` - per-snapshot summary analytics for the
  dashboard (a summary only; the full data is in the files above), now including
  `workforce` (employees, volunteers, trustees, spending and the number reporting each),
  and `by_lsoa` - active VCSE counts per 2021 LSOA (E01), each keyed to its headline
  borough so the sub-borough sums reconcile exactly to the borough totals (from 2026-12-23).
- `data/snapshots/<date>/fetch-report.json` - completeness check for that week: based-in
  organisations, full records written, any organisation without a full record, and any
  fetch errors (each record fetch is tried up to three times).
- `data/cache/org_records.jsonl.gz` - full-record cache; a record is re-fetched when FTC's
  `dateModified` for it changes.
- `data/cache/postcode_lsoa21.csv.gz` - slim lookup of postcode -> 2021 LSOA (E01) and
  2026 LAD, filtered to the five Tees Valley authorities plus County Durham and North
  Yorkshire, derived from the ONS Postcode Directory (ONSPD, Aug 2026; OGL v3.0) by
  `build_postcode_lsoa.py`. Used to place each organisation at its registered-office LSOA.

**Known gap:** the 2026-11-24 snapshot (the first run) kept only the 10 original
columns; the other FTC fields and the full records for that week were not saved and
cannot be recovered (FTC serves current records only). Every snapshot from the
2026-11-25 re-run onwards is complete.

**Postcode / sub-borough geography:** `postalCode` is populated from the full
organisation record from 2026-12-23 onwards (FTC's CSV location export leaves it blank;
the per-org record carries it), and `hqLSOA` (2021 LSOA) is added alongside it. Earlier
snapshots have a blank `postalCode` and no `hqLSOA` - sub-borough geography is go-forward
only and is not back-filled. A registered office is the legal address (often a trustee's
home or the accountant), not where the organisation works, so sub-borough figures are
indicative and noisiest where numbers are small.
- `data/tees-valley-vcse-timeseries.csv` - the living spine: one row per
  `snapshot_date x borough x segment`, with the active and total counts.
  Weeks with no change are not duplicated.

No API keys are required - all sources are public.

## Changes

Notable data and method changes are recorded in [`CHANGELOG.md`](CHANGELOG.md),
most recent first. Routine weekly snapshots are automated and not listed
individually. Points before 2026-11-24 are reconstructed estimates, not live
captures (see the provenance note in the changelog).

## Reproduce locally

```
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python build_snapshot.py
```

## Licensing

- **Code** (`build_snapshot.py` and the workflow): MIT - see `LICENSE`.
- **Data** (everything under `data/`): Creative Commons Attribution 4.0
  International (CC BY 4.0) - see `data/LICENSE`. Underlying register data is
  Crown copyright / Open Government Licence (OGL) via Find That Charity.

### Why CC BY 4.0

The data licence is derived from the source, not chosen independently. The
underlying records come from the UK charity and company regulators, via Find
That Charity, under the Open Government Licence - which is attribution-only
(commercial use permitted, no share-alike) and expressly compatible with CC BY
4.0. RCVDA's compiled dataset therefore reflects its source as CC BY 4.0, the
same basis as the sister dataset `north-east-lottery-funding`. Adding
NonCommercial or ShareAlike terms would impose restrictions the source does not
carry, and could not in any case bind the underlying public-register records.

Author: Peter Neal (https://orcid.org/0009-0005-8101-5785).
Publisher: Redcar and Cleveland Voluntary Development Agency (RCVDA).
