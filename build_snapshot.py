#!/usr/bin/env python3
"""Weekly Tees Valley VCSE sector snapshot (based-in measure).

Counts registered VCSE organisations BASED IN each Tees Valley local authority
(registered office / HQ in the borough) — the canonical headline measure.

Design: the Find That Charity CSV location export already carries organisation
type, active status, dates, income and website, so segment classification, the
active count and the richer analytics all come straight from it each run (always
current). The one field it lacks is the HQ geo-code needed for the based-in test,
so that is cached per org in data/cache/hq_geocodes.json and an org is only
re-fetched when it is new or the CSV says its record changed (dateModified
advanced). After the cache is seeded a weekly run is five CSV downloads plus a
handful of lookups.

Preserve by default (DATA-STANDARD §2-3): nothing fetched is discarded.

Outputs each run:
  data/snapshots/<YYYY-MM-DD>/raw/<LA code>-<Borough>.csv.gz
                                              the five FTC location exports, byte-for-byte
                                              as downloaded (unfiltered: every org FTC returns)
  data/snapshots/<YYYY-MM-DD>/records.jsonl.gz
                                              the full FTC org record (orgid JSON) for every
                                              based-in VCSE org that week — address, finances,
                                              employees, volunteers, trustees, links, etc.
  data/snapshots/<YYYY-MM-DD>/<Borough>.csv   based-in VCSE orgs that week: the 10 legacy
                                              columns, then EVERY other column of the FTC
                                              export, then the scalar record fields
                                              (RECORD_FIELDS), then borough / laCode / hqGeoCode
  data/tees-valley-vcse-timeseries.csv        the living spine — counts (appended, deduped)
  data/tees-valley-vcse-aggregates.json       the living detail — per-snapshot analytics
  data/cache/hq_geocodes.json                 HQ-geocode cache (committed)
  data/cache/org_records.jsonl.gz             full-record cache; a record is re-fetched when
                                              FTC's dateModified for it changes (committed)
"""
from __future__ import annotations
import ast, csv, gzip, io, json, os, re, datetime, time, statistics
from collections import Counter
from pathlib import Path
import requests
import concurrent.futures, threading

FTC = "https://findthatcharity.uk"
BOROUGHS = [("E06000001","Hartlepool"),("E06000002","Middlesbrough"),
            ("E06000003","Redcar-and-Cleveland"),("E06000004","Stockton-on-Tees"),
            ("E06000005","Darlington")]
BOROUGH_NAMES = [n for _, n in BOROUGHS]
SEGMENTS = ["Charities","CICs","Societies","CASCs"]

CORE = {'registered-charity','registered-charity-england-and-wales',
 'charitable-incorporated-organisation','charitable-incorporated-organisation-foundation',
 'charitable-incorporated-organisation-association','community-interest-company',
 'registered-society','community-benefit-society','co-operative-society',
 'community-amateur-sports-club','credit-union','working-mens-club','friendly-society',
 'parochial-church-council','mutual'}
CHAR = {'registered-charity','registered-charity-england-and-wales',
 'charitable-incorporated-organisation','charitable-incorporated-organisation-foundation',
 'charitable-incorporated-organisation-association'}
CIO = {'charitable-incorporated-organisation','charitable-incorporated-organisation-foundation',
 'charitable-incorporated-organisation-association'}
SOC = {'registered-society','community-benefit-society','co-operative-society',
 'credit-union','working-mens-club','friendly-society','mutual'}
EXCL_PRIM = {'Local authority maintained school','Academy','Academy converter','Academy sponsor led',
 'Special school','Independent school','Community school','Foundation school','Voluntary aided school',
 'Voluntary controlled school','Community special school','College','Pupil referral unit',
 'Other education provider','Other independent school','Other independent special school',
 'Health organisation','NHS organisation','GP practice','NHS Trust','Local Authority','Government Organisation'}
EXCL_SRC = {'gias','nhsods-epraccur','nhsods-etr','lae'}
BANDS = [("£1m +",1_000_000),("£500k - £1m",500_000),("£250k - £500k",250_000),
         ("£100k - £250k",100_000),("£75k - £100k",75_000),("£50k - £75k",50_000),
         ("Over 25k",25_000),("Over 10k",10_000),("Under 10k",0)]
DECADES = ["2020s","2010s","2000s","1990s","1980s","1970s","1960s","Pre-1960"]
# ONS UK Business Counts turnover size bands (Nomis NM_199_1), lower bounds in £,
# lowest first — so the charities can be set against the Tees Valley business base.
ONS_TURNOVER_BANDS = [("£0–£49k",0),("£50k–£99k",50_000),("£100k–£249k",100_000),
    ("£250k–£499k",250_000),("£500k–£999k",500_000),("£1m–£1.99m",1_000_000),
    ("£2m–£4.99m",2_000_000),("£5m–£9.99m",5_000_000),("£10m–£49.99m",10_000_000),
    ("£50m+",50_000_000)]
def ons_band_counts(incomes):
    """Counts of reported incomes in each ONS turnover band, lowest band first."""
    c = [0]*len(ONS_TURNOVER_BANDS)
    for v in incomes:
        c[max(i for i,(_,lo) in enumerate(ONS_TURNOVER_BANDS) if v >= lo)] += 1
    return c

HERE = Path(__file__).resolve().parent
SNAP_DIR = HERE/"data"/"snapshots"
TIMESERIES = HERE/"data"/"tees-valley-vcse-timeseries.csv"
AGGREGATES = HERE/"data"/"tees-valley-vcse-aggregates.json"
EMAIL_PRESENCE = HERE/"data"/"charity-email-presence.txt.gz"
EMAIL_SET = set()  # registered charity numbers with a recorded CCEW email; filled in main()
def load_email_presence():
    import gzip as _gz
    s = set()
    if EMAIL_PRESENCE.exists():
        with _gz.open(EMAIL_PRESENCE, "rt", encoding="utf-8") as fh:
            for ln in fh:
                ln = ln.strip()
                if ln and not ln.startswith("#"): s.add(ln)
    return s

POPULATION = HERE/"data"/"population-mid-year.csv"
_POP = None
def load_population():
    """Committed per-year ONS mid-year population denominator (data/population-mid-year.csv),
    keyed area -> year -> population. Read once; the weekly GitHub run needs no external source."""
    global _POP
    if _POP is None:
        _POP = {}
        if POPULATION.exists():
            with open(POPULATION, encoding="utf-8-sig", newline="") as fh:
                for row in csv.DictReader(fh):
                    try: _POP.setdefault(row["area"], {})[int(row["year"])] = int(row["population"])
                    except (KeyError, ValueError): pass
    return _POP

def density_block(area, snapshot_date, active):
    """Derived VCFSE density for one area at one snapshot: active based-in orgs per 10,000
    people. Denominator = ONS mid-year estimate for the snapshot's own calendar year, carrying
    the latest held year forward for points past the newest estimate. Additive and derived —
    rides on the point's already-published active count, never recomputes or alters it. Identical
    per-10,000 definition to the England benchmark and the Local Evidence Dashboard."""
    pops = load_population().get(area)
    if not pops or not active: return None
    y = int(str(snapshot_date)[:4])
    py = y if y in pops else max(pops)
    pop = pops[py]
    return {"active_orgs": active, "population": pop, "population_year": py,
            "per_10k": round(10000*active/pop, 1),
            "source": "ONS mid-year population estimates (Nomis NM_2002_1)"}
import json as _json
_FCA_SOC_PATH = HERE/"data"/"cache"/"fca_society_types.json"
FCA_SOC_TYPES = _json.loads(_FCA_SOC_PATH.read_text()) if _FCA_SOC_PATH.exists() else {}
CACHE = HERE/"data"/"cache"/"hq_geocodes.json"
RECORDS = HERE/"data"/"cache"/"org_records.jsonl.gz"
LINKED_DATES = HERE/"data"/"cache"/"linked_dates.json"   # orgid -> {"date","name","removed"}; linked COH/predecessor dates, cached permanently (dates do not change)
POSTCODE_LSOA = HERE/"data"/"cache"/"postcode_lsoa21.csv.gz"   # slim ONSPD (Aug 2026): normalised pcds -> (2021 LSOA, 2026 LAD), filtered to TV + neighbour LADs
CURATED_PRED = HERE/"data"/"curated_predecessors.json"   # orgid -> {"date","ref","source","confidence","note"}; adjudicated predecessors FtC does not link (e.g. CIC->charity, unincorporated transfers)
TS_HEADER = ["segment","borough","snapshot_date","definition","active","total","n_sources"]
SNAP_HEADER = ["id","name","charityNumber","companyNumber","postalCode","segment",
               "active","dateRegistered","dateRemoved","latestIncome"]   # legacy order kept
# scalar fields lifted from the full org record into the per-org CSV (the whole
# record is also kept, unflattened, in records.jsonl.gz)
RECORD_FIELDS = ["latestFinancialYearEnd","latestSpending","latestEmployees",
                 "latestVolunteers","trusteeCount","description","telephone","email"]
DERIVED = ["borough","laCode","hqGeoCode","hqLSOA"]
AGE_COLS = ["linkGroup","earliestRegistration"]   # the resolved FtC+curated lineage, and the earliest registration/incorporation date across it
SNAPSHOT_DATE = os.environ.get("SNAPSHOT_DATE") or datetime.date.today().isoformat()

def slugs(r):
    try: return set(ast.literal_eval(r["organisationType"]))
    except Exception: return set()
def is_vcse(r):
    return bool(slugs(r)&CORE) and r["organisationTypePrimary"] not in EXCL_PRIM and r["source"] not in EXCL_SRC
def segment(s):
    if s&CHAR: return "Charities"
    if "community-interest-company" in s: return "CICs"
    if "community-amateur-sports-club" in s: return "CASCs"
    if s&SOC: return "Societies"
    return "Other VCSE"
def income_of(r):
    v = r.get("latestIncome","")
    try: return float(v) if v not in (None,"") else None
    except Exception: return None
def band_of(v):
    for lab, lo in BANDS:
        if v >= lo: return lab
    return "Under 10k"
def _d10(d):
    return (d or "")[:10]
def decade_from(d):
    if not d or len(d) < 4: return None
    try: y = int(d[:4])
    except Exception: return None
    return "Pre-1960" if y < 1960 else f"{(y//10)*10}s"
def decade_of(r):
    """Decade of the organisation's EARLIEST registration across its lineage
    (_earliest); falls back to its own dateRegistered if not yet resolved."""
    return decade_from(r.get("_earliest") or r.get("dateRegistered",""))

def linked_orgids(r):
    """FtC-linked orgids for a CSV row (the linked_orgs column), excluding blanks."""
    try: lo = ast.literal_eval(r.get("linked_orgs") or "[]")
    except Exception: lo = []
    return [x for x in lo if x]

def load_json(path, default):
    if path.exists():
        try: return json.loads(path.read_text())
        except Exception: return default
    return default

def _norm_pc(pc):
    pc = re.sub(r"\s+", "", (pc or "").upper())
    return pc[:-3] + " " + pc[-3:] if len(pc) > 3 else pc

def _postcode_of(data):
    pc = ((data.get("address") or {}).get("postalCode") or "").strip()
    if pc: return pc
    for l in (data.get("location") or []):
        if (l.get("type") or "").upper() == "HQ":
            return (l.get("id") or "").strip()
    return ""

def load_postcode_lsoa():
    out = {}
    if POSTCODE_LSOA.exists():
        with gzip.open(POSTCODE_LSOA, "rt", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                out[_norm_pc(row["pcds"])] = (row["lsoa21cd"], row.get("lad26cd",""))
    return out

def compute_by_lsoa(based):
    """Sub-borough active VCSE counts keyed by 2021 LSOA (E01). Each org is placed
    at its registered-office postcode's LSOA and counted under its HEADLINE borough
    (the FTC HQ geoCode), so the per-borough sums reconcile exactly to the headline
    borough totals. Additive to the aggregates; does not alter the borough blocks."""
    out = {}
    for name in BOROUGH_NAMES:
        for r in based[name]:
            if r.get("active") != "True": continue
            lsoa = r.get("_lsoa") or ""
            if not lsoa: continue
            e = out.setdefault(lsoa, {"borough": name, "active": 0, "by_segment": {s: 0 for s in SEGMENTS}})
            e["active"] += 1
            if r["_seg"] in e["by_segment"]: e["by_segment"][r["_seg"]] += 1
    return out

def earliest_registration(r, records, linked_cache, curated):
    """Earliest registration/incorporation date (YYYY-MM-DD) across the org's own
    date, every FtC-linked orgid's date, and any curated predecessor date. Returns
    "" when no dated record is available (e.g. CASCs carry no registration date)."""
    cands = []
    own = _d10(r.get("dateRegistered"))
    if own: cands.append(own)
    for oid in linked_orgids(r):
        if oid == r.get("id"): continue
        rec = records.get(oid)
        d = _d10(rec.get("dateRegistered")) if rec else linked_cache.get(oid, {}).get("date","")
        if d: cands.append(d)
    cur = curated.get(r.get("id"))
    if cur and cur.get("date"): cands.append(_d10(cur["date"]))
    cands = [c for c in cands if len(c) >= 4]
    return min(cands) if cands else ""

def age_years(d, asof):
    """Age in years of date d as at the snapshot date asof (both YYYY-MM-DD)."""
    if not d or len(d) < 4: return None
    try:
        p = (d.split("-") + ["1","1"])[:3]
        born = datetime.date(int(p[0]), int(p[1] or 1), int(p[2] or 1))
        y = (asof.split("-") + ["1","1"])[:3]
        ref = datetime.date(int(y[0]), int(y[1] or 1), int(y[2] or 1))
        return max((ref - born).days / 365.25, 0.0)
    except Exception: return None

def fetch_csv(code, session):
    r = session.get(FTC+"/", params={"q":"","location":code,"filetype":"csv"}, timeout=120)
    r.raise_for_status()
    rows = list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))))
    header = next(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))), [])
    return rows, header, r.content

def hq_of(data):
    for l in (data.get("location") or []):
        if isinstance(l,dict) and (l.get("type") or "").upper()=="HQ":
            return (l.get("geoCode") or "").strip()
    return ""

def load_cache():
    if CACHE.exists():
        try: return json.loads(CACHE.read_text())
        except Exception: return {}
    return {}

def load_records():
    out = {}
    if RECORDS.exists():
        try:
            with gzip.open(RECORDS, "rt", encoding="utf-8") as fh:
                for line in fh:
                    if line.strip():
                        d = json.loads(line); out[d["id"]] = d
        except Exception: return {}
    return out

def save_records(records):
    with gzip.open(RECORDS, "wt", encoding="utf-8", compresslevel=9) as fh:
        for oid in sorted(records):
            fh.write(json.dumps(records[oid], ensure_ascii=False, sort_keys=True)+"\n")

def refresh_hq(vcse_rows, cache, session, records):
    """Fetch the full org record for ids that are new, whose record changed, or
    whose full record is not yet held. Keeps the WHOLE record (records) and the
    HQ geocode (cache)."""
    need = []
    for r in vcse_rows:
        rec = cache.get(r["id"]); dm = r.get("dateModified","")
        if rec is None or rec.get("dm","") != dm or r["id"] not in records:
            need.append((r["id"], dm))
    fetched, failed = 0, {}
    total = len(need)
    print(f"[{datetime.datetime.now():%H:%M:%S}] refresh_hq: {total} org record(s) to fetch (12-way concurrent)", flush=True)
    _local = threading.local()
    def _sess():
        s = getattr(_local, "s", None)
        if s is None:
            s = _local.s = requests.Session()
        return s
    def one(oid, dm):
        resp = _sess().get(f"{FTC}/orgid/{oid}.json", timeout=(10, 30))
        if resp.status_code == 404:
            return ("missing", None)
        resp.raise_for_status()
        return ("ok", resp.json())
    # Concurrent fetch; up to three passes with back-off, for transient errors.
    # Workers only do the HTTP GET and return data — all cache/records mutation
    # happens here in the main thread, so there are no shared-state races and the
    # output is identical to the old sequential version, just far faster. This
    # keeps a full Find That Charity re-import (which bumps dateModified on
    # thousands of orgs at once) inside the job budget instead of hanging it.
    todo = list(need); done = 0
    for attempt in range(3):
        if attempt:
            print(f"[{datetime.datetime.now():%H:%M:%S}] refresh_hq: retry pass {attempt} for {len(todo)} org(s) after back-off", flush=True)
            time.sleep(10*attempt)
        nxt = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
            futs = {ex.submit(one, oid, dm): (oid, dm) for oid, dm in todo}
            for fut in concurrent.futures.as_completed(futs):
                oid, dm = futs[fut]
                try:
                    status, data = fut.result()
                    if status == "missing":
                        cache[oid] = {"geoCode":"","dm":dm,"missing":True}
                    else:
                        records[oid] = data
                        cache[oid] = {"geoCode":hq_of(data),"postcode":_postcode_of(data),"dm":dm}
                    fetched += 1; failed.pop(oid, None)
                except Exception as e:
                    failed[oid] = f"{type(e).__name__}: {str(e)[:120]}"
                    nxt.append((oid, dm))
                done += 1
                if done % 250 == 0 or done == total:
                    print(f"[{datetime.datetime.now():%H:%M:%S}] refresh_hq: {done}/{total} processed, {fetched} ok, {len(failed)} pending", flush=True)
        todo = nxt
        if not todo: break
    for oid, err in failed.items():
        if oid in cache:                    # keep the prior geocode, but record the failure
            cache[oid]["error"] = err[:60]
        else:
            cache[oid] = {"geoCode":"","dm":"","error":err[:60]}   # dm blank -> retried next run
    refresh_hq.failed = failed
    if failed:
        print(f"WARNING: {len(failed)} org record(s) could not be fetched after 3 attempts:")
        for oid, err in sorted(failed.items()): print(f"  {oid}  {err}")
    return fetched

def refresh_linked_dates(based_rows, records, linked_cache, session):
    """Fetch and cache the registration/incorporation date of every FtC-linked
    orgid we do not already hold — the company (GB-COH) record, a removed
    predecessor, a sibling registration. Dates never change, so each orgid is
    fetched once and kept forever."""
    want = set()
    for r in based_rows:
        for oid in linked_orgids(r):
            want.add(oid)
    need = [oid for oid in sorted(want)
            if oid not in records and oid not in linked_cache]
    fetched, failed = 0, {}
    total = len(need)
    print(f"[{datetime.datetime.now():%H:%M:%S}] refresh_linked_dates: {total} linked orgid(s) to fetch (12-way concurrent)", flush=True)
    _local = threading.local()
    def _sess():
        s = getattr(_local, "s", None)
        if s is None:
            s = _local.s = requests.Session()
        return s
    def one(oid):
        resp = _sess().get(f"{FTC}/orgid/{oid}.json", timeout=(10, 30))
        if resp.status_code == 404:
            return {"date":"","name":"","removed":"","missing":True}
        resp.raise_for_status()
        d = resp.json()
        return {"date":_d10(d.get("dateRegistered")),
                "name":d.get("name",""),
                "removed":_d10(d.get("dateRemoved"))}
    todo = list(need); done = 0
    for attempt in range(3):
        if attempt:
            print(f"[{datetime.datetime.now():%H:%M:%S}] refresh_linked_dates: retry pass {attempt} for {len(todo)} orgid(s) after back-off", flush=True)
            time.sleep(10*attempt)
        nxt = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
            futs = {ex.submit(one, oid): oid for oid in todo}
            for fut in concurrent.futures.as_completed(futs):
                oid = futs[fut]
                try:
                    linked_cache[oid] = fut.result()
                    fetched += 1; failed.pop(oid, None)
                except Exception as e:
                    failed[oid] = f"{type(e).__name__}: {str(e)[:100]}"
                    nxt.append(oid)
                done += 1
                if done % 250 == 0 or done == total:
                    print(f"[{datetime.datetime.now():%H:%M:%S}] refresh_linked_dates: {done}/{total} processed, {fetched} ok, {len(failed)} pending", flush=True)
        todo = nxt
        if not todo: break
    refresh_linked_dates.failed = failed
    if failed:
        print(f"WARNING: {len(failed)} linked orgid date(s) could not be fetched:")
        for oid, err in sorted(failed.items()): print(f"  {oid}  {err}")
    return fetched

def compute_rich(rows):
    """Rich analytics for one scope (list of annotated based-in VCSE csv rows).

    Every metric is derived from the FTC location export the run already holds —
    no extra fetches. Figures describe the ACTIVE sector unless noted.
    """
    active = [r for r in rows if r["active"] == "True"]
    o = {"total_all": len(rows), "active": len(active), "inactive": len(rows)-len(active)}
    sc = Counter(r["_seg"] for r in active)
    o["by_segment"] = {k: sc.get(k,0) for k in SEGMENTS}
    char = [r for r in active if r["_seg"] == "Charities"]
    def is_inc(r): return bool(slugs(r)&CIO) or "incorporated-charity" in slugs(r)
    inc_n = sum(1 for r in char if is_inc(r))
    o["legal"] = {
        "total_charities": len(char),
        "incorporated": inc_n,
        "unincorporated": len(char)-inc_n,
        "cio_foundation": sum(1 for r in char if "charitable-incorporated-organisation-foundation" in slugs(r)),
        "cio_association": sum(1 for r in char if "charitable-incorporated-organisation-association" in slugs(r)),
        "charitable_company": sum(1 for r in char if "registered-company" in slugs(r) and not (slugs(r)&CIO)),
        "trust": sum(1 for r in char if "trust" in slugs(r)),
    }
    dc = Counter((decade_of(r), r["_seg"]) for r in active if decade_of(r))
    o["decades"] = {k: {s: dc.get((k,s),0) for s in SEGMENTS} for k in DECADES}
    # age / formation — measured on each org's EARLIEST registration across its
    # lineage (_earliest), as at the snapshot date. Organisations with no dated
    # record (CASCs) are excluded from the age stats but still counted elsewhere.
    def _earliest_of(x): return x.get("_earliest") or x.get("dateRegistered","") or ""
    def _agestats(rows_):
        ages, yrs = [], []
        for x in rows_:
            d = _earliest_of(x); a = age_years(d, SNAPSHOT_DATE)
            if a is not None:
                ages.append(a)
                if d[:4].isdigit(): yrs.append(int(d[:4]))
        n = len(ages)
        if not n: return {"n": 0}
        def share(c): return round(100*c/n, 1)
        return {"n": n,
                "median": round(statistics.median(ages), 1),
                "mean": round(sum(ages)/n, 1),
                "oldest": round(max(ages), 1),
                "formed_last_5y": share(sum(1 for a in ages if a < 5)),
                "formed_last_10y": share(sum(1 for a in ages if a < 10)),
                "over_25y": share(sum(1 for a in ages if a >= 25)),
                "pre_2000": share(sum(1 for y in yrs if y < 2000))}
    o["age"] = {"all": _agestats(active),
                "charities": _agestats(char),
                "by_segment": {seg: _agestats([r for r in active if r["_seg"]==seg]) for seg in SEGMENTS}}
    # income & workforce are CHARITIES-ONLY: only charities publish income/employee/
    # volunteer/trustee figures, so FtC latestIncome etc. are null for CICs, societies
    # and CASCs. Counting them would wrongly swell no_income and the "none" size band.
    incomes = [income_of(r) for r in char]
    have = [v for v in incomes if v is not None]
    o["no_income"] = sum(1 for v in incomes if v is None)
    o["income_bands"] = {lab: 0 for lab,_ in BANDS}
    for v in have: o["income_bands"][band_of(v)] += 1
    o["income_bands_ons"] = ons_band_counts(have)
    o["avg_income"] = round(sum(have)/len(have)) if have else 0
    o["median_income"] = round(statistics.median(have)) if have else 0
    sv = sum(have)
    o["sector_value"] = round(sv)
    sh = sorted(have, reverse=True)
    o["concentration"] = {"top10": round(100*sum(sh[:10])/sv) if sv else 0,
                          "top25": round(100*sum(sh[:25])/sv) if sv else 0}
    def bucket(v): return "none" if v is None else ("large" if v>=100000 else ("medium" if v>=10000 else "small"))
    size = {k: {"n":0,"val":0.0} for k in ("large","medium","small","none")}
    for r in char:
        v = income_of(r); b = bucket(v); size[b]["n"] += 1; size[b]["val"] += (v or 0)
    for k in size:
        size[k]["pct"] = round(100*size[k]["val"]/sv) if sv else 0
        size[k]["val"] = round(size[k]["val"])
    o["size"] = size
    def num(v):
        try: return float(v) if v not in (None,"") else None
        except Exception: return None
    wf = {}
    for f, k in (("latestEmployees","employees"),("latestVolunteers","volunteers"),
                 ("trusteeCount","trustees"),("latestSpending","spending")):
        vals = [num((r.get("_rec") or {}).get(f)) for r in char]
        vals = [v for v in vals if v is not None]
        wf[k] = round(sum(vals)); wf[k+"_n"] = len(vals)
    o["workforce"] = wf
    # social enterprise types: CICs, and registered societies classified by the FCA
    # Mutuals Public Register (data/cache/fca_society_types.json, keyed by registration
    # number): two-level — Act/species, then co-op vs community-benefit basis within the
    # 2014 Act. A society not in the cache falls to basis_not_recorded.
    SOC_KEYS = ["co_operative","community_benefit","credit_union","friendly_club","building_society","basis_not_recorded"]
    st = {k: 0 for k in SOC_KEYS}
    for r in active:
        if r["_seg"] != "Societies": continue
        num = (r.get("id") or "").replace("GB-MPR-","").strip()
        st[FCA_SOC_TYPES.get(num, "basis_not_recorded")] += 1
    o["social_enterprise"] = {"cic": sum(1 for r in active if r["_seg"] == "CICs"), "society_types": st}
    o["has_web"] = sum(1 for r in active if (r.get("url") or "").strip())
    o["web_pct"] = round(100*o["has_web"]/len(active), 1) if active else 0
    # charities with a recorded email (CCEW charity_contact_email; charities only,
    # since the other registers carry no email). Computed only when the presence
    # lookup is loaded, so a missing lookup hides the stat rather than showing 0.
    if EMAIL_SET:
        he = sum(1 for r in char if (r.get("charityNumber") or "").strip() in EMAIL_SET)
        o["has_email"] = he
        o["no_email"] = len(char) - he
        o["email_pct"] = round(100*he/len(char), 1) if char else 0
    top = sorted(active, key=lambda r: (income_of(r) or -1), reverse=True)[:10]
    o["top10"] = [{"name": r["name"], "income": round(income_of(r)) if income_of(r) else 0,
                   "segment": r["organisationTypePrimary"] or r["_seg"], "la": r["_la"],
                   "url": (r.get("url") or "").strip()} for r in top]
    reg = len(char); total = round(reg/0.26) if reg else 0
    o["navca"] = {"registered": reg, "community": round(total*0.68),
                  "social": round(total*0.06), "total": total}
    return o

def main():
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    cache = load_cache()
    records = load_records()
    linked_cache = load_json(LINKED_DATES, {})
    curated = load_json(CURATED_PRED, {})
    pc_lsoa = load_postcode_lsoa()
    summary = []
    based = {name: [] for name in BOROUGH_NAMES}   # annotated based-in VCSE rows per borough
    with requests.Session() as s:
        print(f"[{datetime.datetime.now():%H:%M:%S}] fetching {len(BOROUGHS)} borough CSV exports from Find That Charity...", flush=True)
        fetched_csv = {code: fetch_csv(code, s) for code,_ in BOROUGHS}
        print(f"[{datetime.datetime.now():%H:%M:%S}] borough CSVs fetched", flush=True)
        csvs = {code: v[0] for code, v in fetched_csv.items()}
        outdir = SNAP_DIR/SNAPSHOT_DATE; (outdir/"raw").mkdir(parents=True, exist_ok=True)
        ftc_cols = []
        for code, name in BOROUGHS:
            with open(outdir/"raw"/f"{code}-{name}.csv.gz", "wb") as fh:
                fh.write(gzip.compress(fetched_csv[code][2], mtime=0))
            for c in fetched_csv[code][1]:
                if c not in ftc_cols: ftc_cols.append(c)
        extra_cols = [c for c in ftc_cols if c not in SNAP_HEADER]
        header = SNAP_HEADER + extra_cols + RECORD_FIELDS + DERIVED + AGE_COLS
        vcse_all = {}
        for rows in csvs.values():
            for r in rows:
                if is_vcse(r): vcse_all[r["id"]] = r
        # Cross-border dedupe: an organisation on more than one register (e.g. a charity registered
        # in both England & Wales (GB-CHC) and Scotland (GB-SC)) appears as one FtC record per
        # register and would be counted twice. Among ACTIVE orgs only, collapse a linked_orgs group
        # to one record ONLY when its members span different register prefixes (the same body on
        # several registers), keeping the E&W/GB-CHC entry which carries the CC income & workforce.
        # linked_orgs also ties together DISTINCT bodies (successor registrations, renamed charities,
        # congregations sharing a lineage); those share a single prefix and are left untouched, as
        # are inactive records.
        def _links(r):
            try: lo = ast.literal_eval(r.get("linked_orgs") or "[]")
            except Exception: lo = []
            return [x for x in lo if x] or [r["id"]]
        def _rank(oid):
            for i, pre in enumerate(("GB-CHC-", "GB-COH-", "GB-SC-", "GB-NIC-", "GB-MPR-", "GB-CASC-")):
                if oid.startswith(pre): return i
            return 99
        _grp = {}
        for _r in vcse_all.values():
            if _r.get("active") != "True": continue
            _grp.setdefault(frozenset(_links(_r)), []).append(_r["id"])
        skip = set()
        for _oids in _grp.values():
            if len(_oids) > 1 and len({o.rsplit("-", 1)[0] for o in _oids}) > 1:
                _keep = sorted(_oids, key=lambda o: (_rank(o), o))[0]
                skip |= {o for o in _oids if o != _keep}
        if skip: print(f"cross-border dedupe: {len(skip)} duplicate register entr{'y' if len(skip)==1 else 'ies'} collapsed")
        fetched = refresh_hq(list(vcse_all.values()), cache, s, records)
        for _oid, _rec in cache.items():
            if "postcode" not in _rec:
                _fr = records.get(_oid)
                if _fr: _rec["postcode"] = _postcode_of(_fr)
        print(f"hq cache: {len(cache)} entries; full records held: {len(records)} ({fetched} fetched this run)")
        lf = refresh_linked_dates(list(vcse_all.values()), records, linked_cache, s)
        print(f"linked-date cache: {len(linked_cache)} entries ({lf} fetched this run)")
        week_records = []
        lsoa_resolved = 0; lsoa_unresolved = 0; lsoa_border = []
        for code, name in BOROUGHS:
            act, tot, snap = Counter(), Counter(), []
            for r in csvs[code]:
                if not is_vcse(r): continue
                if r["id"] in skip: continue
                rec = cache.get(r["id"])
                if not rec or rec.get("geoCode") != code: continue
                seg = segment(slugs(r))
                r["_seg"] = seg; r["_la"] = name
                full = records.get(r["id"]) or {}
                r["_rec"] = full
                pc = (rec or {}).get("postcode") or (full.get("address") or {}).get("postalCode","")
                lsoa, lsoa_lad = pc_lsoa.get(_norm_pc(pc), ("",""))
                r["_pc"] = pc; r["_lsoa"] = lsoa; r["_lsoa_lad"] = lsoa_lad
                if lsoa:
                    lsoa_resolved += 1
                    if lsoa_lad and lsoa_lad != code:
                        lsoa_border.append({"id": r["id"], "headline": name, "pc": pc, "lsoa": lsoa, "lsoa_lad": lsoa_lad})
                else:
                    lsoa_unresolved += 1
                r["_earliest"] = earliest_registration(r, records, linked_cache, curated)
                r["_linkgroup"] = " ".join(linked_orgids(r) or [r["id"]])
                if full: week_records.append(full)
                based[name].append(r)
                tot[seg]+=1; active = 1 if r["active"]=="True" else 0
                if active: act[seg]+=1
                snap.append([r["id"], r["name"], r["charityNumber"], r["companyNumber"],
                             pc, seg, active, r["dateRegistered"],
                             r["dateRemoved"], r["latestIncome"]]
                            + [r.get(c,"") for c in extra_cols]
                            + [("" if full.get(f) is None else full.get(f)) for f in RECORD_FIELDS]
                            + [name, code, rec.get("geoCode",""), lsoa]
                            + [r["_linkgroup"], r["_earliest"]])
            with open(outdir/(name+".csv"), "w", newline="", encoding="utf-8") as fh:
                w=csv.writer(fh); w.writerow(header); w.writerows(snap)
            for seg in SEGMENTS:
                summary.append([seg, name, SNAPSHOT_DATE, "based-in", act[seg], tot[seg], 1])
            print(f"  {name}: active {sum(act[seg] for seg in SEGMENTS)}  (" +
                  ", ".join(f"{seg} {act[seg]}/{tot[seg]}" for seg in SEGMENTS) + ")")
        with gzip.open(outdir/"records.jsonl.gz", "wt", encoding="utf-8", compresslevel=9) as fh:
            for d in sorted(week_records, key=lambda d: d.get("id","")):
                fh.write(json.dumps(d, ensure_ascii=False, sort_keys=True)+"\n")
        print(f"records: {len(week_records)} full org records written for {SNAPSHOT_DATE}")
        based_ids = [r["id"] for name in BOROUGH_NAMES for r in based[name]]
        no_record = sorted(i for i in based_ids if i not in records)
        (outdir/"fetch-report.json").write_text(json.dumps({
            "snapshot": SNAPSHOT_DATE,
            "based_in_orgs": len(based_ids),
            "full_records_written": len(week_records),
            "orgs_without_full_record": no_record,
            "fetch_errors_this_run": getattr(refresh_hq, "failed", {}),
            "lsoa_resolved": lsoa_resolved,
            "lsoa_unresolved": lsoa_unresolved,
            "lsoa_border_mismatches": lsoa_border,
        }, indent=1, ensure_ascii=False))
        if no_record: print(f"WARNING: {len(no_record)} based-in org(s) have no full record this week (see fetch-report.json)")
        print(f"lsoa: {lsoa_resolved} resolved, {lsoa_unresolved} unresolved, {len(lsoa_border)} border mismatch(es)")
    CACHE.write_text(json.dumps(cache, separators=(',',':'), sort_keys=True))
    LINKED_DATES.write_text(json.dumps(linked_cache, separators=(',',':'), sort_keys=True))
    save_records(records)

    # append to timeseries (counts spine), dedup on (segment,borough,date)
    existing = []
    if TIMESERIES.exists():
        rd = list(csv.reader(open(TIMESERIES, encoding="utf-8")))
        existing = rd[1:] if rd else []
    seen = {(r[0],r[1],r[2]) for r in existing if len(r)>=3}
    added = [r for r in summary if (r[0],r[1],str(r[2])) not in seen]
    with open(TIMESERIES, "w", newline="", encoding="utf-8") as fh:
        w=csv.writer(fh); w.writerow(TS_HEADER); w.writerows(existing); w.writerows(added)
    print(f"timeseries: +{len(added)} rows (total now {len(existing)+len(added)})")

    # write/append the rich analytics for this snapshot (per borough + Tees Valley)
    scopes = {"Tees Valley": [r for name in BOROUGH_NAMES for r in based[name]]}
    for name in BOROUGH_NAMES:
        scopes[name] = based[name]
    EMAIL_SET.update(load_email_presence())
    block = {scope: compute_rich(rows) for scope, rows in scopes.items()}
    block["by_lsoa"] = compute_by_lsoa(based)
    # derived VCFSE density per area (additive; rides on the active count, never alters it)
    for _scope in [s for s in block if s != "by_lsoa"]:
        _d = density_block(_scope, SNAPSHOT_DATE, block[_scope].get("active"))
        if _d is not None: block[_scope]["vcse_density"] = _d
    agg = {"latest": SNAPSHOT_DATE, "generated": SNAPSHOT_DATE, "snapshots": {}}
    if AGGREGATES.exists():
        try:
            prev = json.loads(AGGREGATES.read_text())
            if isinstance(prev.get("snapshots"), dict): agg["snapshots"] = prev["snapshots"]
        except Exception: pass
    agg["snapshots"][SNAPSHOT_DATE] = block
    agg["latest"] = max(agg["snapshots"])
    AGGREGATES.write_text(json.dumps(agg, separators=(',',':'), ensure_ascii=False))
    print(f"aggregates: snapshot {SNAPSHOT_DATE} written ({len(agg['snapshots'])} snapshot(s) total)")

if __name__ == "__main__":
    main()
