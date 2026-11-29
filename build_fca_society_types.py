#!/usr/bin/env python3
"""Build data/cache/fca_society_types.json: each registered society's classification
by the FCA Mutuals Public Register, keyed by Full Registration Number.

Buckets (two-level — Act/species, then basis within the 2014 Act):
  co_operative / community_benefit  — Co-operative and Community Benefit Societies Act 2014,
                                      split by the register's Statistics Condition
  credit_union                      — Credit Unions Act 1979
  friendly_club                     — Friendly Societies Act 1974 (working men's clubs etc.)
  building_society                  — Building Societies Act 1986
  basis_not_recorded                — 2014-Act society whose basis the FCA no longer shows
                                      (e.g. deregistered); fallback bucket

Usage: python3 build_fca_society_types.py "<path to latest *SocietyList.csv>"
"""
import csv, json, sys
from pathlib import Path

def classify(reg_as, act, cond):
    reg_as, act, cond = (reg_as or "").strip(), (act or "").strip(), (cond or "").strip()
    if "Credit Union" in reg_as or "Credit Unions Act" in act: return "credit_union"
    if reg_as == "Building Society" or "Building Societies Act" in act: return "building_society"
    if "Friendly Societies Act" in act: return "friendly_club"
    if reg_as == "Community Benefit Society" or cond == "Community Benefit": return "community_benefit"
    if reg_as == "Co-operative Society" or cond == "Co-operative": return "co_operative"
    return "basis_not_recorded"

def main():
    src = Path(sys.argv[1])
    out = Path(__file__).resolve().parent/"data"/"cache"/"fca_society_types.json"
    cache = {"_meta": {"source": "FCA Mutuals Public Register", "edition": src.name[:10]}}
    with open(src, encoding="utf-8-sig", errors="replace") as f:
        for r in csv.DictReader(f):
            num = (r.get("Full Registation Number") or "").strip()
            if not num: continue
            cache[num] = classify(r.get("Registered As"), r.get("Registration Act"), r.get("Statistics Condition"))
    out.write_text(json.dumps(cache, separators=(",", ":"), ensure_ascii=False))
    import collections
    print("wrote", out, "-", len(cache)-1, "societies")
    print(dict(collections.Counter(v for k,v in cache.items() if k!="_meta")))

if __name__ == "__main__":
    main()
