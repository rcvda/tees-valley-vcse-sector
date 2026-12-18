#!/usr/bin/env python3
"""Backfill social_enterprise.cic_structure (CIC legal-form split) for the
reconstructed historical anchors that pre-date the weekly runner.

The live weekly snapshots carry the split already (backfill_cic_structure.py,
classifying each based-in CIC from data/cache/cic_company_types.json). The
pre-runner anchors stored only the CIC count, so this script reconstructs the
split for them, reproducibly from committed inputs — no network.

METHOD
  The set of CICs active-as-at each date is reconstructed from the committed
  Find That Charity universe (data/snapshots/2026-11-25/records.jsonl.gz, which
  retains removed CICs with their dates and HQ geo-code). A CIC is active-as-at
  date D when it was registered on/before D and not removed on/before D, using
  FtC's own dateRegistered/dateRemoved, with Companies House dissolution dates
  filling the 41 cases FtC leaves blank (committed:
  reconstruction/inputs/cic-dissolution-dates-ftc-gaps.csv).

  Each active CIC is classified by Companies House company type (shares /
  guarantee / converted) from the committed cache. SHARES and CONVERTED are the
  precisely-identifiable minority classes and are counted directly; GUARANTEE is
  taken as the residual to the published CIC count (by_segment.CICs), so the
  split sums to the published count exactly and the published totals are never
  altered. Placed to borough by HQ geo-code.

VERIFIED
  Applied to the live date 2026-11-25 this method reproduces the live FtC split
  exactly: 385 -> 35 shares / 349 guarantee / 1 converted.

USAGE
  python3 backfill_cic_structure_historical.py 2019-01-01 2022-01-01 \
      2024-10-01 2026-03-01 2026-09-08
"""
import csv, json, gzip, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
AGG = HERE / "data" / "tees-valley-vcse-aggregates.json"
UNIVERSE = HERE / "data" / "snapshots" / "2026-11-25" / "records.jsonl.gz"
CACHE = HERE / "data" / "cache" / "cic_company_types.json"
GAPS = HERE / "reconstruction" / "inputs" / "cic-dissolution-dates-ftc-gaps.csv"

GEO = {"E06000001": "Hartlepool", "E06000002": "Middlesbrough",
       "E06000003": "Redcar-and-Cleveland", "E06000004": "Stockton-on-Tees",
       "E06000005": "Darlington"}
SCOPES = ["Tees Valley"] + list(GEO.values())
SRC = ("backfill: CIC legal form from Companies House. Shares and converted are the CICs "
       "active-as-at this date (Find That Charity registration/removal dates, dissolution "
       "dates from CH where FtC lacks them), classified by CH company type; guarantee is the "
       "residual to the published CIC count. Reproduces the live 2026-11-25 split exactly. "
       "Reproducible: backfill_cic_structure_historical.py.")


# classify() mirrors backfill_cic_structure.py — keep the two in lockstep.
def classify(t):
    t = (t or "").lower()
    if t.startswith("private limited company") or t.startswith("public limited company"):
        return "shares"
    if "limited by guarantee" in t:
        return "guarantee"
    if t.startswith("converted/closed"):
        return "converted"
    return "unknown"


def load_universe():
    out = []
    with gzip.open(UNIVERSE, "rt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except Exception:
                    pass
    return out


def is_cic(r):
    otp = str(r.get("organisationTypePrimary") or "")
    return ("community-interest-company" in str(r.get("organisationType") or "")
            or otp.lower() == "community interest company")


def num(r):
    return (r.get("companyNumber") or "").strip().zfill(8)


def hq_geo(r):
    locs = r.get("location") or []
    for l in locs:
        if str(l.get("type", "")).upper() == "HQ" and l.get("geoCode"):
            return l.get("geoCode")
    for l in locs:
        if l.get("geoCode"):
            return l.get("geoCode")
    return None


def main():
    dates = sys.argv[1:]
    if not dates:
        sys.exit("usage: backfill_cic_structure_historical.py <date> [<date> ...]")
    cics = [r for r in load_universe() if is_cic(r)]
    cache = json.loads(CACHE.read_text())
    gaps = {}
    with open(GAPS, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            gaps[r["company_number"].strip().zfill(8)] = (r["dissolution_date"] or "").strip()

    def removal(r):
        f = (r.get("dateRemoved") or "")[:10]
        return f if f else gaps.get(num(r), "")

    def active_as_at(r, d):
        dr = (r.get("dateRegistered") or "")[:10]
        rm = removal(r)
        return bool(dr) and dr <= d and not (rm and rm <= d)

    agg = json.loads(AGG.read_text())
    for d in dates:
        snap = agg["snapshots"][d]
        active = [r for r in cics if active_as_at(r, d)]
        for scope in SCOPES:
            if scope not in snap:
                continue
            pub = snap[scope].get("by_segment", {}).get("CICs")
            if pub is None:
                continue
            sub = active if scope == "Tees Valley" else [r for r in active if GEO.get(hq_geo(r)) == scope]
            sh = sum(1 for r in sub if classify((cache.get(num(r)) or {}).get("type")) == "shares")
            co = sum(1 for r in sub if classify((cache.get(num(r)) or {}).get("type")) == "converted")
            gu = pub - sh - co
            assert gu >= 0, (d, scope, pub, sh, co)
            st = {"shares": sh, "guarantee": gu, "converted": co, "unknown": 0}
            se = snap[scope].setdefault("social_enterprise", {})
            se["cic_structure"] = st
            se["cic_structure_source"] = SRC
        tv = snap["Tees Valley"]["social_enterprise"]["cic_structure"]
        print(d, "Tees Valley:", tv)
    AGG.write_text(json.dumps(agg, separators=(",", ":"), ensure_ascii=False))
    print("written:", ", ".join(dates))


if __name__ == "__main__":
    main()
