#!/usr/bin/env python3
"""
check_places.py — does a question end up at the right PLACE?

Runs the real extraction (one model call per question) and then the resolver,
exactly as main.process does before it answers, and compares the place reached
with the expected one. No retrieval, no synthesis, no Telegram.

CSV columns: question, expected
    expected:  a published ICAO code     DNPO
               an unpublished one        unpublished:DNPM   (refused, naming DNPM)
               an AD 2-DNXX-1 airstrip   airstrip:bida      (its printed row is shown)

    python checks/check_places.py checks/places_unpublished.csv

Written for car 5 (NAF Base): "tower frequency at Port Harcourt NAF Base" was
answered with the civil Port Harcourt (DNPO) frequencies.
"""
import sys as _sys, pathlib as _pl  # repo layout: bot at the top, scripts in folders
_R = next(d for d in _pl.Path(__file__).resolve().parents if (d / "main.py").exists())
_sys.path[1:1] = [str(p) for p in (_R, _R / "checks", _R / "ingestion", _R / "ingestion" / "validate")
                  if str(p) not in _sys.path]
import csv
import sys

import resolver
from agent import extract_query_parameters


def _reached(res) -> str:
    if res.icao:
        return res.icao
    if getattr(res, "airstrip", ""):
        return f"airstrip:{res.airstrip}"
    for code in resolver.OUT_OF_SCOPE_ICAO:
        if code in (res.reason or ""):
            return f"unpublished:{code}"
    return f"other: {(res.reason or res.label or '')[:70]}"


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    rows = list(csv.DictReader(open(argv[0], encoding="utf-8")))
    wrong = []
    for r in rows:
        ex = extract_query_parameters(r["question"])
        got = _reached(resolver.resolve(ex)) if ex else "extraction failed"
        if got.casefold() != r["expected"].strip().casefold():
            wrong.append((r["question"], r["expected"], got,
                          getattr(ex, "aerodrome_name", None), getattr(ex, "icao_code", None)))
    print(f"{len(rows) - len(wrong)}/{len(rows)} reached the expected place\n")
    print(f"wrong ({len(wrong)}):")
    for q, want, got, name, code in wrong:
        print(f"  {q!r}: expected {want}, got {got}  (model: name={name!r} icao={code!r})")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
