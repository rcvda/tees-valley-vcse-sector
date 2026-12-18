#!/usr/bin/env python3
"""Refresh data/cache/cic_company_types.json from the Companies House public
register for CICs that appear in the snapshots but are not yet cached.

Mirrors how the cache was first built (see _meta.source): each CIC's public
page at find-and-update.company-information.service.gov.uk/company/<number>,
fields 'Company type' and 'Company status'. The public register is open, so no
API key is required. Entries are written in the identical {"status","type"}
shape, so backfill_cic_structure.py and its classify() stay unchanged.

Usage:
  python3 refresh_cic_company_types.py                       # newest snapshot
  python3 refresh_cic_company_types.py 2026-12-01 2026-12-07 2026-12-14
  python3 refresh_cic_company_types.py --all                 # every snapshot
  python3 refresh_cic_company_types.py --force 2026-12-14    # refetch even if cached
"""
import csv, json, re, sys, time, html, urllib.request, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
CACHE = HERE / "data" / "cache" / "cic_company_types.json"
SNAP_DIR = HERE / "data" / "snapshots"
BASE = "https://find-and-update.company-information.service.gov.uk/company/"
UA = "Mozilla/5.0 (compatible; rcvda-vcse-sector/1.0)"


def resolve_scope(argv):
    force = "--force" in argv
    argv = [a for a in argv if a != "--force"]
    all_dates = sorted(d.name for d in SNAP_DIR.iterdir() if d.is_dir())
    if "--all" in argv:
        dates = all_dates
    elif argv:
        dates = argv
    else:
        dates = [all_dates[-1]] if all_dates else []
    return dates, force


def cic_numbers(dates):
    nums = {}
    for d in dates:
        ddir = SNAP_DIR / d
        if not ddir.is_dir():
            print("  (no snapshot dir %s)" % d)
            continue
        for csvp in sorted(ddir.glob("*.csv")):
            with open(csvp, encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    if (r.get("segment") or "").strip() != "CICs":
                        continue
                    num = (r.get("companyNumber") or "").strip().zfill(8)
                    if num and num != "0" * 8:
                        nums.setdefault(num, (r.get("name") or "").strip())
    return nums


def _span(h, ident):
    m = re.search(r'id="' + ident + r'"[^>]*>(.*?)</span>', h, re.S)
    return html.unescape(re.sub(r"\s+", " ", m.group(1)).strip()) if m else ""


def fetch(num):
    req = urllib.request.Request(BASE + num, headers={"User-Agent": UA})
    h = urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "replace")
    structure = _span(h, "company-type-value")
    subtype = _span(h, "company_subtype")
    typ = (structure + (" " + subtype if subtype else "")).strip()
    m = re.search(r'id="company-status"[^>]*>(.*?)</dd>', h, re.S)
    status = html.unescape(re.sub(r"\s+", " ", m.group(1)).strip()) if m else ""
    return typ, status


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


def main():
    dates, force = resolve_scope(sys.argv[1:])
    print("Snapshots:", dates, "| force=%s" % force)
    raw = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    meta = raw.pop("_meta", {})
    cache = raw
    want = cic_numbers(dates)
    todo = sorted(n for n in want if force or n not in cache)
    print("%d CICs in scope; %d to fetch" % (len(want), len(todo)))
    added = 0
    failed = []
    for num in todo:
        try:
            typ, status = fetch(num)
        except Exception as e:
            failed.append((num, str(e)))
            print("  FAIL %s %s" % (num, e))
            time.sleep(0.5)
            continue
        if not typ:
            failed.append((num, "no type on page"))
            print("  NOTYPE %s %s" % (num, want.get(num, "")))
            time.sleep(0.5)
            continue
        cache[num] = {"status": status, "type": typ}
        print("  %s | %-9s | %-9s | %s" % (num, classify(typ), status, typ))
        added += 1
        time.sleep(0.5)
    meta["checked"] = datetime.date.today().isoformat()
    meta.setdefault(
        "source",
        "Companies House public company pages, "
        "find-and-update.company-information.service.gov.uk/company/<number>, "
        "field 'Company type' and 'Company status'",
    )
    meta["note"] = ("Looked up for every based-in CIC appearing in the snapshots "
                    "(active and inactive); refreshed incrementally for new CICs.")
    out = dict(cache)
    out["_meta"] = meta
    CACHE.write_text(json.dumps(out, ensure_ascii=False, indent=0))
    print("Added/updated %d; failed %d: %s" % (added, len(failed), failed))


if __name__ == "__main__":
    main()
