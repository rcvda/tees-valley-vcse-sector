#!/usr/bin/env python3
"""Rewrite social_enterprise.society_types for every snapshot using the FCA Mutuals
register classification (data/cache/fca_society_types.json). Supersedes the earlier
Find-That-Charity sub-type scheme. CIC counts and cic_structure are preserved.

  python3 reclassify_societies_fca.py <records-out CSV with archive society rows>

Archive dates are taken from the records-out file; live snapshots (with their own
CSVs) are classified directly. Each scope is checked to sum to by_segment.Societies.
"""
import csv, json, sys, collections
import build_snapshot as B
KEYS=["co_operative","community_benefit","credit_union","friendly_club","building_society","basis_not_recorded"]
BORO={"Hartlepool":"Hartlepool","Middlesbrough":"Middlesbrough","Redcar & Cleveland":"Redcar-and-Cleveland",
      "Stockton-on-Tees":"Stockton-on-Tees","Darlington":"Darlington"}
ARCH=["2019-01-01","2022-01-01","2024-10-01","2026-03-01"]
LIVE=["2026-11-24","2026-11-25"]
def counts(nums):
    st={k:0 for k in KEYS}
    for n in nums: st[B.FCA_SOC_TYPES.get(n,"basis_not_recorded")]+=1
    return st
def main():
    records=sys.argv[1]
    nums=collections.defaultdict(lambda: collections.defaultdict(list))
    for r in csv.DictReader(open(records,encoding="utf-8")):
        if r["register"]=="society" and r["as_at"] in ARCH:
            d=r["as_at"]; sc=BORO[r["borough"]]; n=r["reg_number"].strip()
            nums[d][sc].append(n); nums[d]["Tees Valley"].append(n)
    for d in LIVE:
        for name in B.BOROUGH_NAMES:
            for r in csv.DictReader(open(B.SNAP_DIR/d/(name+".csv"),encoding="utf-8")):
                if r["segment"]=="Societies" and str(r["active"])=="1":
                    n=(r.get("id") or "").replace("GB-MPR-","").strip()
                    nums[d][name].append(n); nums[d]["Tees Valley"].append(n)
    agg=json.loads(B.AGGREGATES.read_text()); ed=B.FCA_SOC_TYPES.get("_meta",{}).get("edition","?")
    for d in ARCH+LIVE:
        blk=agg["snapshots"][d]
        for scope in ["Tees Valley"]+list(BORO.values()):
            st=counts(nums[d][scope]); pub=blk[scope]["by_segment"]["Societies"]
            assert sum(st.values())==pub, (d,scope,sum(st.values()),pub)
            se=blk[scope].setdefault("social_enterprise",{})
            se["cic"]=blk[scope]["by_segment"]["CICs"]; se["society_types"]=st
            se["source"]=("society types classified by the FCA Mutuals Public Register "
                          "(Act/species, then co-operative vs community-benefit basis within the 2014 Act); edition "+ed)
        print(d, blk["Tees Valley"]["social_enterprise"]["society_types"])
    B.AGGREGATES.write_text(json.dumps(agg,separators=(',',':'),ensure_ascii=False))
    print("done")
if __name__=="__main__": main()
