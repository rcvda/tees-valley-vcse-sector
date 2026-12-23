#!/usr/bin/env python3
"""Build the slim postcode -> 2021 LSOA lookup (data/cache/postcode_lsoa21.csv.gz)
from the ONS Postcode Directory (ONSPD).

The State of the Sector build resolves each VCSE organisation's registered-office
postcode to its 2021 LSOA (E01) so density can be reported below borough. That
geography matches the RCVDA Local Evidence Dashboard, which works entirely in 2021
LSOAs (the English Indices of Deprivation 2025 are published on 2021 LSOAs). ONSPD
carries pcds -> lsoa21cd directly, so no geocoding service is needed.

The lookup is filtered to the five Tees Valley unitary authorities plus the two
neighbouring LADs (County Durham, North Yorkshire) so border registered offices
still resolve; this keeps it small enough to commit to a public repo.

Usage:
    python3 build_postcode_lsoa.py /path/to/ONSPD_<MON>_<YEAR>_UK.csv

Source: ONS Postcode Directory, Open Government Licence v3.0.
Regenerate when ONSPD is updated and record the vintage in README.md.
"""
import csv, gzip, sys
from pathlib import Path

TV_LADS = {"E06000001", "E06000002", "E06000003", "E06000004", "E06000005",  # Tees Valley
           "E06000047", "E06000065"}                                          # County Durham, North Yorkshire
OUT = Path(__file__).resolve().parent / "data" / "cache" / "postcode_lsoa21.csv.gz"

def main(src):
    scanned = kept = 0
    with open(src, encoding="latin-1", newline="") as fh, \
         gzip.open(OUT, "wt", encoding="utf-8", newline="") as w:
        rd = csv.reader(fh); out = csv.writer(w)
        hdr = next(rd)
        lad_col = "lad26cd" if "lad26cd" in hdr else "oslaua"   # ONSPD renamed oslaua -> lad26cd
        i_pcds, i_lad, i_lsoa = hdr.index("pcds"), hdr.index(lad_col), hdr.index("lsoa21cd")
        out.writerow(["pcds", "lsoa21cd", "lad26cd"])
        for r in rd:
            scanned += 1
            if r[i_lad] in TV_LADS:
                lsoa = r[i_lsoa].strip()
                if lsoa.startswith("E01"):
                    out.writerow([r[i_pcds].strip(), lsoa, r[i_lad]]); kept += 1
    print(f"scanned {scanned} postcodes; wrote {kept} to {OUT}")

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python3 build_postcode_lsoa.py /path/to/ONSPD_..._UK.csv")
    main(sys.argv[1])
