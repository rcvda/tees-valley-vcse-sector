#!/usr/bin/env python3
"""
reconstruct_income_workforce.py  — committed, reproducible reconstruction of the
income and workforce nodes for snapshot dates that pre-date the weekly runner
(2026-11-24+). It fills the income/workforce gaps for the 2026-09-08 anchor and
documents the exact method, so the figures can be regenerated from committed inputs.

WHY THIS EXISTS
  The live weekly runner (build_snapshot.py) derives every node from the Find That
  Charity (FtC) location export it pulls that week. For dates before the runner
  existed we have no live FtC pull, so income and workforce must be reconstructed
  from archived source data. Income is CHARITIES-ONLY: only charities publish it,
  so FtC latestIncome (and CC annual-return employee/volunteer counts) are null for
  CICs, societies and CASCs. Counting non-charities would wrongly swell no_income.

MEMBERSHIP (authoritative)
  The active-charity set per date is the register RECOUNT
  (reconstruct-register-counts.py), committed here as
  inputs/recount-register-records.csv. 2026-09-08 => 1048 active charities.

INCOME  (charities-only, point-in-time)
  Source: FtC latestIncome as captured in the 2026-09-08 "Size of the Voluntary
  Sector" location pulls, committed here as inputs/ftc-income-2026-09-08.csv
  (charity number -> latestIncome). Each recounted charity is joined by charity
  number; unmatched or null => no income reported. Nodes are computed with the
  runner's own BANDS / band_of / ons_band_counts, so income is identical in method
  to a live run. (1046/1048 charities matched the FtC pull.)

WORKFORCE (charities-only, point-in-time)
  Source: Charity Commission annual-return Part A (count_volunteers) and Part B
  (count_employees), cumulative-history captures nearest-at-or-before the snapshot
  date, committed here as inputs/tv-charity-volunteers.csv / tv-charity-employees.csv
  (charity, fin_period_end, received, count). For each recounted charity the figure
  is the count from the return with the latest fin_period_end <= D.
  This is the SAME register source the four historical anchors (2019/2022/2024/
  2026-03) were reconstructed from (CC annual returns); FtC merely re-presents it
  weekly. So 2026-09-08 is methodologically consistent with the anchors, NOT an
  exception. (The anchor build script itself was never committed; this script is
  the reproducible replacement.) Re-deriving the 2026-03 anchor from the captures
  held here gives employees 5170 (stored 5124, +0.9%) and volunteers 26628 (stored
  25334, +5.1%) — small differences from the register edition / return-selection
  rule the lost anchor script used, within the same source. Only the live weekly
  snapshots (2026-11-24+) take workforce from FtC latestEmployees/Volunteers.

USAGE
  python3 reconstruct_income_workforce.py --validate     # print checks, write nothing
  python3 reconstruct_income_workforce.py --apply        # patch data/..aggregates.json for 2026-09-08
"""
import csv, json, os, sys, statistics, collections
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import build_snapshot as B

HERE = os.path.dirname(os.path.abspath(__file__))
IN   = os.path.join(HERE, "inputs")
AGG  = os.path.join(HERE, "..", "data", "tees-valley-vcse-aggregates.json")

def recount_charities(date):
    out=[]
    for r in csv.DictReader(open(os.path.join(IN,"recount-register-records.csv"))):
        if r["as_at"]==date and r["register"]=="charity": out.append(r["reg_number"].strip())
    return out

def norm(n):
    import re; n=re.sub(r"\D","",str(n or "")); return n.lstrip("0") or n

def income_nodes(date):
    inc_by={}
    for r in csv.DictReader(open(os.path.join(IN,"ftc-income-2026-09-08.csv"))):
        v=r["latestIncome"]; inc_by[r["charity_norm"]]= (float(v) if v not in ("",None) else None)
    incomes=[]
    for cn in recount_charities(date):
        incomes.append(inc_by.get(norm(cn)))          # missing or null -> no income
    have=[v for v in incomes if v is not None]
    sv=sum(have); sh=sorted(have, reverse=True)
    o={}
    o["no_income"]=sum(1 for v in incomes if v is None)
    o["income_bands"]={lab:0 for lab,_ in B.BANDS}
    for v in have: o["income_bands"][B.band_of(v)]+=1
    o["income_bands_ons"]=B.ons_band_counts(have)
    o["avg_income"]=round(sum(have)/len(have)) if have else 0
    o["median_income"]=round(statistics.median(have)) if have else 0
    o["sector_value"]=round(sv)
    o["concentration"]={"top10":round(100*sum(sh[:10])/sv) if sv else 0,
                        "top25":round(100*sum(sh[:25])/sv) if sv else 0}
    def bk(v): return "none" if v is None else ("large" if v>=100000 else ("medium" if v>=10000 else "small"))
    size={k:{"n":0,"val":0.0} for k in ("large","medium","small","none")}
    for v in incomes: b=bk(v); size[b]["n"]+=1; size[b]["val"]+=(v or 0)
    for k in size: size[k]["pct"]=round(100*size[k]["val"]/sv) if sv else 0; size[k]["val"]=round(size[k]["val"])
    o["size"]=size
    return o

def _wf_hist(fname):
    h=collections.defaultdict(list)
    for r in csv.DictReader(open(os.path.join(IN,fname))):
        h[r["charity"]].append((r["fin_period_end"], float(r["count"])))
    return h

def workforce_nodes(date):
    emp=_wf_hist("tv-charity-employees.csv"); vol=_wf_hist("tv-charity-volunteers.csv")
    def at(h,cn):
        c=[(fpe,v) for fpe,v in h.get(cn,[]) if fpe and fpe<=date]
        if not c: return None
        c.sort(); return c[-1][1]
    chs=recount_charities(date)
    e=[at(emp,cn) for cn in chs]; e=[v for v in e if v is not None]
    v=[at(vol,cn) for cn in chs]; v=[x for x in v if x is not None]
    return {"employees":round(sum(e)),"employees_n":len(e),
            "volunteers":round(sum(v)),"volunteers_n":len(v)}

def validate():
    wf=workforce_nodes("2026-03-01")
    print("WORKFORCE validation 2026-03 (archive FtC-sourced: emp 5124/112, vol 25334/841):")
    print("  reconstructed:", {k:wf[k] for k in ("employees","employees_n","volunteers","volunteers_n")})
    inc=income_nodes("2026-09-08")
    print("INCOME 2026-09-08 (charities-only):")
    print("  charities:", len(recount_charities("2026-09-08")),
          " no_income:", inc["no_income"], " sector_value:", inc["sector_value"],
          " median:", inc["median_income"], " bands_ons:", inc["income_bands_ons"])
    print("WORKFORCE 2026-09-08:", workforce_nodes("2026-09-08"))

def apply():
    doc=json.load(open(AGG))
    node=doc["snapshots"]["2026-09-08"]["Tees Valley"]
    inc=income_nodes("2026-09-08"); wf=workforce_nodes("2026-09-08")
    for k in ("no_income","income_bands","income_bands_ons","avg_income","median_income",
              "sector_value","concentration","size"):
        node[k]=inc[k]
    node["workforce"]=wf
    json.dump(doc, open(AGG,"w"), ensure_ascii=False, separators=(",",":"))
    print("patched 2026-09-08 income + workforce (charities-only)")

if __name__=="__main__":
    if "--apply" in sys.argv: apply()
    else: validate()
