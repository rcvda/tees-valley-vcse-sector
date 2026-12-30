#!/usr/bin/env python3
"""Refresh data/charity-email-presence.txt.gz from a CCEW publicextract.charity edition.

Email presence (charity_contact_email) is the one Digital-Presence field the weekly
findthatcharity feed does not carry, so it is sourced from the Charity Commission's
monthly publicextract.charity table instead and refreshed whenever a new edition is
filed. Output is presence only (the set of registered charity numbers that have a
recorded email), never the addresses themselves.

Usage:
    python3 build_charity_email.py /path/to/<date>_publicextract.charity.zip
    python3 build_charity_email.py /path/to/publicextract.charity.txt
"""
import sys, gzip, zipfile, io, pathlib

HERE = pathlib.Path(__file__).resolve().parent
OUT  = HERE / "data" / "charity-email-presence.txt.gz"

def rows(src):
    p = pathlib.Path(src)
    if p.suffix == ".zip":
        with zipfile.ZipFile(p) as z:
            name = next(n for n in z.namelist() if n.endswith("publicextract.charity.txt"))
            with z.open(name) as fh:
                yield from io.TextIOWrapper(fh, encoding="utf-8", errors="replace")
    else:
        with open(p, encoding="utf-8", errors="replace") as fh:
            yield from fh

def main():
    if len(sys.argv) != 2:
        sys.exit("usage: build_charity_email.py <publicextract.charity .zip|.txt>")
    src = sys.argv[1]
    it = rows(src)
    hdr = next(it).rstrip("\n").split("\t")
    i_no, i_lnk, i_sts, i_eml = (hdr.index(c) for c in
        ("registered_charity_number","linked_charity_number","charity_registration_status","charity_contact_email"))
    nums = set()
    for line in it:
        c = line.rstrip("\n").split("\t")
        if len(c) <= i_eml: continue
        if c[i_lnk] not in ("0",""): continue
        if c[i_sts] != "Registered": continue
        if c[i_no].strip() and c[i_eml].strip(): nums.add(c[i_no].strip())
    nums = sorted(nums, key=lambda x: (len(x), x))
    name = pathlib.Path(src).name
    with gzip.open(OUT, "wt", encoding="utf-8") as fh:
        fh.write("# registered CCEW charities with a recorded charity_contact_email\n")
        fh.write(f"# source: {name}; presence only (no addresses)\n")
        for n in nums: fh.write(n + "\n")
    print(f"wrote {OUT}: {len(nums):,} charity numbers with email (from {name})")

if __name__ == "__main__":
    main()
