#!/usr/bin/env python3
"""One-off: add the derived vcse_density field to EVERY area in EVERY existing snapshot of
data/tees-valley-vcse-aggregates.json, additively. Uses each point's already-published active
count and the committed population input (data/population-mid-year.csv); never recomputes or
alters any count or total. Idempotent — re-running only (re)writes vcse_density. After this,
build_snapshot.py maintains the field on each weekly run. The five reconstructed anchors receive
a density on the same basis as every other field they already carry (authorised 2026-12-29)."""
import json
from build_snapshot import AGGREGATES, density_block, load_population

def main():
    agg = json.loads(AGGREGATES.read_text())
    load_population()
    points = fields = 0
    for date, block in agg.get("snapshots", {}).items():
        if not isinstance(block, dict): continue
        points += 1
        for scope, b in block.items():
            if scope == "by_lsoa" or not isinstance(b, dict): continue
            d = density_block(scope, date, b.get("active"))
            if d is not None:
                b["vcse_density"] = d; fields += 1
    AGGREGATES.write_text(json.dumps(agg, separators=(',',':'), ensure_ascii=False))
    print(f"vcse_density added to {fields} area-blocks across {points} snapshots")

if __name__ == "__main__":
    main()
