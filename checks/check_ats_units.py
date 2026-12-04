#!/usr/bin/env python3
"""
check_ats_units.py — is ats_units.py exactly the GEN 3.3 ATS units address
list (3.3.6.1) and the 3.3.1 contact, as printed? Free: reads the PDF only.

    python checks/check_ats_units.py                 # the PDF named by PDF_PATH
    python checks/check_ats_units.py Complete_AIP2026.pdf

The table is read as one stream of words, row after row (unit name, postal
address, telephones, e-mails, AFS address). Every unit in ats_units.py,
joined in order, must give EXACTLY that stream: a word missing, added,
changed or out of order anywhere is reported with its position. Exits 1 on
any difference. Run again with each new AIRAC.
"""
import sys as _sys, pathlib as _pl  # repo layout: bot at the top, scripts in folders
_R = next(d for d in _pl.Path(__file__).resolve().parents if (d / "main.py").exists())
_sys.path[1:1] = [str(p) for p in (_R, _R / "checks", _R / "ingestion", _R / "ingestion" / "validate")
                  if str(p) not in _sys.path]
import os
import re
import sys

import ats_units as A

_HEADER = "Unit name Postal address Telephone NR Telefax NR Email AFS address".split()


def page_text(pdf: str, page_no: int) -> str:
    try:
        import pypdfium2 as pdfium
        return pdfium.PdfDocument(pdf)[page_no - 1].get_textpage().get_text_range()
    except ImportError:
        import fitz  # PyMuPDF, used by the chart extractor
        return fitz.open(pdf)[page_no - 1].get_text()


def table_words(pages: dict) -> list:
    """The address-list words, page headers, column headers and footers removed."""
    out = []
    for n in sorted(A.PAGES):
        w = pages[n].split()
        if n == min(A.PAGES):
            i = w.index("3.3.6.1")
            w = w[i + 1:]
        else:
            w = w[len(f"{A.PAGES[n]} NIGERIA AIP NIGERIAN AIRSPACE MANAGEMENT AGENCY".split()):]
        if w[:len(_HEADER)] == _HEADER:
            w = w[len(_HEADER):]
        if _HEADER[0] in w and w[w.index(_HEADER[0]):][:len(_HEADER)] == _HEADER:
            w = w[:w.index(_HEADER[0])]
        # footer: "<dd MON yy> AIRAC AMDT nn/yyyy" (and nothing after)
        while w and (re.fullmatch(r"\d\d|[A-Z]{3}|\d\d|AIRAC|AMDT|\d\d/\d{4}", w[-1])):
            w = w[:-1]
        out += w
    return out


def mine_words() -> list:
    out = []
    for u in A.UNITS:
        out += u["unit"].split()
        out += (u["address"] or "").split()
        for p in u["phones"]:
            out += p.split()
        out += list(u["emails"])
        if u["afs"]:
            out.append(u["afs"])
    return out


def responsible_problems(text: str) -> list:
    flat = " ".join(text.split())
    r = A.RESPONSIBLE
    want = [r["text"], " ".join(r["address"]), "TEL: " + ", ".join(r["phones"]),
            "e-mail: " + ", ".join(r["emails"])]
    return [f"3.3.1: '{s[:60]}' not printed as such" for s in want if s not in flat]


def compare(pages: dict) -> list:
    got, mine = table_words(pages), mine_words()
    problems = responsible_problems(pages[min(A.PAGES)])
    for i, (g, m) in enumerate(zip(got, mine)):
        if g != m:
            problems.append(f"word {i}: printed '{g}' but ats_units.py has '{m}' "
                            f"(printed context: {' '.join(got[max(0, i - 6):i + 6])})")
            break
    if len(got) != len(mine):
        problems.append(f"printed table has {len(got)} words, ats_units.py has {len(mine)}")
    return problems


def main(argv):
    pdf = argv[0] if argv else ""
    if not pdf:
        import config  # noqa: F401 — loads .env, as rebuild_airac.sh does
        pdf = os.path.expanduser(os.getenv("PDF_PATH") or "")
    if not pdf or not os.path.isfile(pdf):
        print(__doc__)
        print("PDF not found: pass its path, or set PDF_PATH in .env")
        return 2
    pages = {n: page_text(pdf, n) for n in A.PAGES}
    problems = compare(pages)
    print(f"{len(A.UNITS)} ATS units and 3.3.1 checked against PDF pages "
          f"{min(A.PAGES)}-{max(A.PAGES)} (GEN 3.3)")
    for p in problems:
        print("  " + p)
    print("ALL MATCH" if not problems else f"{len(problems)} DIFFERENCES")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
