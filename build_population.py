#!/usr/bin/env python3
"""Build the committed per-year population denominator for the VCFSE density measure.

Reads two ONS mid-year population estimate files (Nomis NM_2002_1, total persons,
all ages, Open Government Licence v3.0) and writes data/population-mid-year.csv —
one row per area per year for the five Tees Valley boroughs, the Tees Valley total
(sum of the five), the North East region and England.

The density runner (build_snapshot.py) and the one-off backfill read ONLY the
committed CSV this writes, so the weekly GitHub Actions run needs no access to the
ONS source files. Re-run this when ONS releases a new mid-year estimate.

Sources (held in RCVDA's Data store, not in this public repo):
  ONS-population-by-local-authority-1991-2025-nomis-NM_2002_1.csv   (boroughs)
  ONS-population-by-countries-regions-1991-2025-nomis-NM_2002_1.csv (NE region, England)
Both: Nomis dataset NM_2002_1, geography per file, gender=0, c_age=200, measures=20100.

Usage: python3 build_population.py --ons "<path to the Nomis folder>"
"""
import argparse, csv
from pathlib import Path

BOROUGHS = {"E06000001":"Hartlepool","E06000002":"Middlesbrough",
            "E06000003":"Redcar-and-Cleveland","E06000004":"Stockton-on-Tees",
            "E06000005":"Darlington"}
REGIONS = {"E12000001":"North East","E92000001":"England"}
LA_FILE = "ONS-population-by-local-authority-1991-2025-nomis-NM_2002_1.csv"
REG_FILE = "ONS-population-by-countries-regions-1991-2025-nomis-NM_2002_1.csv"
HERE = Path(__file__).resolve().parent
OUT = HERE/"data"/"population-mid-year.csv"

def read(path, wanted):
    out = {}
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            code = (row.get("GEOGRAPHY_CODE") or "").strip()
            if code not in wanted: continue
            year = (row.get("DATE_NAME") or "").strip()
            val = (row.get("OBS_VALUE") or "").strip().replace(",","")
            if not year or not val: continue
            out.setdefault(code, {})[int(year)] = int(float(val))
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ons", required=True, help="path to the Nomis population folder")
    a = ap.parse_args()
    base = Path(a.ons)
    la = read(base/LA_FILE, set(BOROUGHS))
    reg = read(base/REG_FILE, set(REGIONS))
    years = sorted({y for d in la.values() for y in d} | {y for d in reg.values() for y in d})
    rows = []
    for code, name in BOROUGHS.items():
        for y in years:
            if y in la.get(code, {}): rows.append((name, code, y, la[code][y]))
    for y in years:
        vals = [la[c][y] for c in BOROUGHS if y in la.get(c, {})]
        if len(vals) == len(BOROUGHS): rows.append(("Tees Valley", "TV5", y, sum(vals)))
    for code, name in REGIONS.items():
        for y in years:
            if y in reg.get(code, {}): rows.append((name, code, y, reg[code][y]))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh); w.writerow(["area","gss_code","year","population"])
        for r in sorted(rows, key=lambda r: (r[0], r[2])): w.writerow(r)
    print(f"wrote {OUT} — {len(rows)} rows, years {years[0]}-{years[-1]}")

if __name__ == "__main__":
    main()
