#!/usr/bin/env python3
"""
check_ats_contact.py — does a contact question get the right GEN 3.3 unit?

For each question: the model's extraction (one call), resolver.resolve, then
main._ats_contact_reply — the same three steps main.process takes. Cents.

CSV columns: question, must_contain, must_not_contain
  must_contain     text the reply must hold (several separated by " | "),
                   or NONE: the model must NOT treat it as a contact question
                   (frequencies, call signs, the airport operator's AD 2.2).
  must_not_contain text that must not appear (e.g. FAAN's AD 2.2 number).

    python checks/check_ats_contact.py checks/ats_contact.csv
"""
import sys as _sys, pathlib as _pl  # repo layout: bot at the top, scripts in folders
_R = next(d for d in _pl.Path(__file__).resolve().parents if (d / "main.py").exists())
_sys.path[1:1] = [str(p) for p in (_R, _R / "checks", _R / "ingestion", _R / "ingestion" / "validate")
                  if str(p) not in _sys.path]
import csv
import sys

import main
import resolver
from agent import extract_query_parameters


def _parts(s):
    return [p.strip() for p in (s or "").split("|") if p.strip()]


def run_one(q: str):
    ex = extract_query_parameters(q)
    if not getattr(ex, "ats_contact", False):
        return ex, None
    return ex, main._ats_contact_reply(resolver.resolve(ex), ex)


def main_(argv):
    if not argv:
        print(__doc__)
        return 2
    rows = list(csv.DictReader(open(argv[0], encoding="utf-8")))
    resolver.load_index()
    wrong = []
    for r in rows:
        ex, out = run_one(r["question"])
        want, never = _parts(r["must_contain"]), _parts(r.get("must_not_contain"))
        if want == ["NONE"]:
            ok = out is None
            why = "treated as a contact question" if not ok else ""
        else:
            missing = [w for w in want if not out or w not in out]
            shown = [n for n in never if out and n in out]
            ok = not missing and not shown
            why = ("not a contact question (ats_contact false)" if out is None and
                   not getattr(ex, "ats_contact", False) else
                   "no reply (place not found)" if out is None else
                   f"missing {missing}" if missing else f"shows {shown}")
        if not ok:
            wrong.append((r["question"], why, getattr(ex, "aerodrome_name", None),
                          getattr(ex, "intent", None)))
    print(f"{len(rows) - len(wrong)}/{len(rows)} correct")
    print(f"\nwrong ({len(wrong)}):")
    for q, why, name, intent in wrong:
        print(f"  {q!r}: {why}  (model: name={name!r} intent={intent})")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main_(sys.argv[1:]))
