#!/usr/bin/env python3
"""
check_airstrips.py — is every cell in airstrips.py exactly what AD 2-DNXX-1
prints? Free: reads the PDF page, no model, no database.

    python checks/check_airstrips.py                 # the PDF named by PDF_PATH
    python checks/check_airstrips.py Complete_AIP2026.pdf

Each row of the AIP table is the text from its airstrip name to the next one.
Both directions are checked, word by word:
  * every word of every cell (and the name and indicator) is in that row;
  * every word printed in that row is in one of its cells, so a cell left as
    "blank" in airstrips.py really is blank in the AIP.
Exits 1 on any difference. Run it again whenever a new AIRAC is loaded.
"""
import sys as _sys, pathlib as _pl  # repo layout: bot at the top, scripts in folders
_R = next(d for d in _pl.Path(__file__).resolve().parents if (d / "main.py").exists())
_sys.path[1:1] = [str(p) for p in (_R, _R / "checks", _R / "ingestion", _R / "ingestion" / "validate")
                  if str(p) not in _sys.path]
import os
import sys

import airstrips as A


def page_text(pdf: str, page_no: int) -> str:
    try:
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(pdf)
        return doc[page_no - 1].get_textpage().get_text_range()
    except ImportError:
        import fitz  # PyMuPDF, used by the chart extractor
        return fitz.open(pdf)[page_no - 1].get_text()


def _cell_words(a) -> list:
    out = list(a["label"].split()) + ([f"({a['code']})", a["code"]] if a["code"] else [])
    for k, _ in A.COLUMNS:
        v = a.get(k)
        for part in (v if isinstance(v, tuple) else (v,) if v else ()):
            out += part.split()
    return out


def compare(text: str) -> list:
    toks = text.split()
    keys = list(A.AIRSTRIPS)
    problems = []
    if A.PAGE not in text:
        return [f"page heading {A.PAGE} not on this page"]
    for i, key in enumerate(keys):
        a = A.AIRSTRIPS[key]
        first = a["label"].split()[0]
        if first not in toks:
            problems.append(f"{key}: name '{first}' not on the page")
            continue
        start = toks.index(first)
        if i + 1 < len(keys):
            nxt = A.AIRSTRIPS[keys[i + 1]]["label"].split()[0]
            end = toks.index(nxt, start + 1) if nxt in toks[start + 1:] else len(toks)
        else:
            end = toks.index("Note:", start) if "Note:" in toks[start:] else len(toks)
        row = toks[start:end]
        mine = _cell_words(a)
        code_forms = {f"({a['code']})", a["code"]} if a["code"] else set()
        if code_forms and not code_forms & set(row):
            problems.append(f"{key}: indicator {a['code']} not printed in its row")
        for w in mine:
            if w not in code_forms and w not in row:
                problems.append(f"{key}: '{w}' is in airstrips.py but not printed in its row")
        for w in row:
            if w not in mine:
                problems.append(f"{key}: '{w}' is printed in its row but in no cell of airstrips.py")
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
    problems = compare(page_text(pdf, A.PDF_PAGE))
    print(f"{len(A.AIRSTRIPS)} airstrips checked against PDF page {A.PDF_PAGE} ({A.PAGE})")
    for p in problems:
        print("  " + p)
    print("ALL MATCH" if not problems else f"{len(problems)} DIFFERENCES")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
