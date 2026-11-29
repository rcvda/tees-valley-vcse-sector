#!/usr/bin/env python3
"""Backfill `social_enterprise.society_types` for the reconstructed historical
anchors (pre-runner snapshots with no FtC organisationType CSVs).

Source of truth: the FCA Mutuals Public Register. Each society's registered type
("Registered As") is fixed, so the latest edition's type is valid for any date the
society was on the register. The set of societies active-as-at each date, placed to
borough, is produced by _Shared/Tools/reconstruct-register-counts.py --records-out
(the same logic that produced the published Societies counts), guaranteeing the
sub-types sum exactly to by_segment.Societies.

Prerequisite (run once, from _Shared/Tools):
  python3 reconstruct-register-counts.py --data "<Data>" --out <tmp> \
     --records-out <records.csv> --records-dates <dates> --skip-validation

Then:
  python3 backfill_social_enterprise_historical.py <records.csv> <FCA SocietyList.csv> <date> [<date> ...]

Verified against 2026-11-25: FCA-derived split is identical to the live FtC split.
"""
import csv, json, sys, collections
import build_snapshot as B

BUCKET = {"Community Benefit Society":"community_benefit","Co-operative Society":"co_operative",
          "Credit Union":"credit_union","Working Men's Club":"working_mens_club","Friendly Society":"friendly_society"}
BORO = {"Hartlepool":"Hartlepool","Middlesbrough":"Middlesbrough","Redcar & Cleveland":"Redcar-and-Cleveland",
        "Stockton-on-Tees":"Stockton-on-Tees","Darlington":"Darlington"}
KEYS = ["community_benefit","co_operative","credit_union","working_mens_club","friendly_society","other"]

def main():
    records_csv, fca_csv = sys.argv[1], sys.argv[2]
    dates = sys.argv[3:]
    typ = {}
    with open(fca_csv, encoding="utf-8-sig", errors="replace") as f:
        for r in csv.DictReader(f):
            typ[(r.get("Full Registation Number") or "").strip()] = (r.get("Registered As") or "").strip()
    rec = collections.defaultdict(lambda: collections.defaultdict(lambda: {k:0 for k in KEYS}))
    with open(records_csv, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["register"] != "society": continue
            d = r["as_at"]; scope = BORO[r["borough"]]
            k = BUCKET.get(typ.get(r["reg_number"].strip(), ""), "other")
            rec[d][scope][k] += 1; rec[d]["Tees Valley"][k] += 1
    agg = json.loads(B.AGGREGATES.read_text())
    for d in dates:
        blk = agg["snapshots"][d]
        for scope in ["Tees Valley"] + list(BORO.values()):
            st = rec[d][scope]
            pub = blk[scope]["by_segment"]["Societies"]
            assert sum(st.values()) == pub, (d, scope, sum(st.values()), pub)
            se = blk[scope].setdefault("social_enterprise", {})
            se["cic"] = blk[scope]["by_segment"]["CICs"]
            se["society_types"] = st
            se["source"] = ("backfill: society sub-types from the FCA Mutuals Public Register (each society's "
                            "registered type is fixed), placed to borough and active-as-at this date by "
                            "reconstruct-register-counts.py; sums to the published Societies count. "
                            "Method verified identical to the 2026-11-25 FtC split.")
        print(d, "Tees Valley:", blk["Tees Valley"]["social_enterprise"]["society_types"])
    B.AGGREGATES.write_text(json.dumps(agg, separators=(',',':'), ensure_ascii=False))
    print("written:", ", ".join(dates))

if __name__ == "__main__":
    main()
