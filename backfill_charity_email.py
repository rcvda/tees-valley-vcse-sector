#!/usr/bin/env python3
"""Add has_email / no_email / email_pct to existing aggregate snapshots.

Additive derived field, exactly like the density backfill: it never alters published
counts. Uses the per-snapshot borough member CSVs (segment, active, charityNumber)
joined to data/charity-email-presence.txt.gz. Only snapshots that have member CSVs
get the field (the reconstructed anchors, built from counts not records, do not).
"""
import os, csv, gzip, json, glob, pathlib
HERE = pathlib.Path(__file__).resolve().parent
AGG  = HERE/"data"/"tees-valley-vcse-aggregates.json"
PRES = HERE/"data"/"charity-email-presence.txt.gz"
SNAPS= HERE/"data"/"snapshots"
BOROUGHS=["Darlington","Hartlepool","Middlesbrough","Redcar-and-Cleveland","Stockton-on-Tees"]

def load_presence():
    s=set()
    with gzip.open(PRES,"rt",encoding="utf-8") as fh:
        for ln in fh:
            ln=ln.strip()
            if ln and not ln.startswith("#"): s.add(ln)
    return s

def charities_in(csv_path):
    out=[]
    csv.field_size_limit(10**7)
    with open(csv_path,encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r.get("segment")!="Charities": continue
            if (r.get("active") or "").strip()!="1": continue
            out.append((r.get("charityNumber") or "").strip())
    return out

def main():
    EMAIL=load_presence()
    agg=json.load(open(AGG,encoding="utf-8"))
    touched=0; snaps_done=0
    for date in sorted(agg["snapshots"]):
        sdir=SNAPS/date
        if not all((sdir/f"{b}.csv").exists() for b in BOROUGHS): continue
        per={b:charities_in(sdir/f"{b}.csv") for b in BOROUGHS}
        scopes={"Tees Valley":[n for b in BOROUGHS for n in per[b]]}
        for b in BOROUGHS: scopes[b]=per[b]
        for scope,nums in scopes.items():
            blk=agg["snapshots"][date].get(scope)
            if blk is None: continue
            he=sum(1 for n in nums if n and n in EMAIL)
            tot=len(nums)
            blk["has_email"]=he
            blk["no_email"]=tot-he
            blk["email_pct"]=round(100*he/tot,1) if tot else 0
            touched+=1
        snaps_done+=1
    json.dump(agg,open(AGG,"w",encoding="utf-8"),ensure_ascii=False,separators=(",",":"))
    print(f"has_email added to {touched} scope-blocks across {snaps_done} snapshots")
    # reconciliation: latest TV
    latest=sorted(agg["snapshots"])[-1]
    tv=agg["snapshots"][latest]["Tees Valley"]
    print(f"latest {latest} TV: has_email={tv.get('has_email')} no_email={tv.get('no_email')} email_pct={tv.get('email_pct')}")

if __name__=="__main__": main()
