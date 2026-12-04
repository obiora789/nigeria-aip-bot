#!/usr/bin/env python3
"""
check_gen3.py — is gen3.py exactly what GEN 3 prints? Free: reads the PDF.

    python checks/check_gen3.py                 # the PDF named by PDF_PATH
    python checks/check_gen3.py Complete_AIP2026.pdf

Two checks per subsection:
  LINES  every printed line kept in gen3.PARAGRAPHS is a line on its page
         (or the next one, for a paragraph that runs over);
  WORDS  all the words of the subsection's pages (page headers and footers
         removed) are exactly the words gen3.py holds: headings, paragraph
         lines, table headers and table rows. Nothing missing, nothing extra.
Exits 1 on any difference. Run again with each new AIRAC.
"""
import sys as _sys, pathlib as _pl  # repo layout: bot at the top, scripts in folders
_R = next(d for d in _pl.Path(__file__).resolve().parents if (d / "main.py").exists())
_sys.path[1:1] = [str(p) for p in (_R, _R / "checks", _R / "ingestion", _R / "ingestion" / "validate")
                  if str(p) not in _sys.path]
import os
import re
import sys
from collections import Counter

import gen3 as G

# Per subsection: its pages, its title line and its table's printed header.
SUBSECTIONS = {
    "3.5": dict(pages=(102, 103, 104), title="GEN 3.5 METEOROLOGICAL SERVICES",
                table_header=("Aerodrome Location indicator Type and frequency of "
                              "observation/automatic observing equipment Types of MET "
                              "reports and Supplementary Information included Observation "
                              "System and Sites Hours of operation Climatological "
                              "information 1 2 3 4 56"),
                table_header_times=2),
}
_FOOT = re.compile(r"^\s*(\d\d [A-Z]{3} \d\d|AIRAC AMDT \d\d/\d{4})\s*$")


def page_text(pdf: str, page_no: int) -> str:
    try:
        import pypdfium2 as pdfium
        return pdfium.PdfDocument(pdf)[page_no - 1].get_textpage().get_text_range()
    except ImportError:
        import fitz  # PyMuPDF, used by the chart extractor
        return fitz.open(pdf)[page_no - 1].get_text()


def body_lines(text: str) -> list:
    ls = [l.strip() for l in text.splitlines() if l.strip()]
    ls = ls[3:]                      # GEN 3.x-n / NIGERIA AIP / NIGERIAN AIRSPACE MANAGEMENT AGENCY
    while ls and _FOOT.match(ls[-1]):
        ls.pop()
    return ls


def _rows_words(sub: str) -> list:
    out = []
    if sub == "3.5":
        for r in G.MET_STATIONS:
            for v in (r["name"], r["code"], r["observation"], r["reports"], r["hours"]):
                out += (v or "").split()
    return out


def _table_stream(sub: str, lines: dict) -> list:
    """The table's printed words in reading order, row after row."""
    if sub != "3.5":
        return []
    hdr = SUBSECTIONS[sub]["table_header"].split()
    a = [w for l in lines[102][lines[102].index("3.5.3 Meteorological observations and reports") + 1:]
         for w in l.split()][len(hdr):]
    b_lines = lines[103]
    b = [w for l in b_lines[b_lines.index("KANO"):] for w in l.split()]
    if b[-len(hdr):] == hdr:
        b = b[:-len(hdr)]
    return a + b


def compare(pages: dict) -> list:
    problems = []
    for sub, cfg in SUBSECTIONS.items():
        lines = {n: body_lines(pages[n]) for n in cfg["pages"]}
        paras = [p for p in G.PARAGRAPHS if p["num"].startswith(sub + ".")]
        for p in paras:
            here = set(lines.get(p["pdf_page"], [])) | set(lines.get(p["pdf_page"] + 1, []))
            for l in p["lines"]:
                if l.strip() not in here:
                    problems.append(f"{p['num']}: line not printed on its page: '{l[:70]}'")
        printed = Counter(w for n in cfg["pages"] for l in lines[n] for w in l.split())
        mine = Counter(cfg["title"].split())
        for p in paras:
            mine.update(f"{p['num']} {p['title']}".split())
            for l in p["lines"]:
                mine.update(l.split())
        for _ in range(cfg["table_header_times"]):
            mine.update(cfg["table_header"].split())
        mine.update(_rows_words(sub))
        got, want = _table_stream(sub, lines), _rows_words(sub)
        for i, (g, m) in enumerate(zip(got, want)):
            if g != m:
                problems.append(f"GEN {sub} table, word {i}: printed '{g}' but gen3.py has "
                                f"'{m}' (printed: {' '.join(got[max(0, i - 6):i + 6])})")
                break
        if len(got) != len(want):
            problems.append(f"GEN {sub} table: {len(got)} printed words, gen3.py has {len(want)}")
        for w, k in (printed - mine).items():
            problems.append(f"GEN {sub}: printed but not in gen3.py: '{w}' x{k}")
        for w, k in (mine - printed).items():
            problems.append(f"GEN {sub}: in gen3.py but not printed: '{w}' x{k}")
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
    need = sorted({n for c in SUBSECTIONS.values() for n in c["pages"]})
    problems = compare({n: page_text(pdf, n) for n in need})
    print(f"GEN {', '.join(SUBSECTIONS)}: {len([p for p in G.PARAGRAPHS])} paragraphs, "
          f"{len(G.MET_STATIONS)} MET rows checked against PDF pages {need[0]}-{need[-1]}")
    for p in problems:
        print("  " + p)
    print("ALL MATCH" if not problems else f"{len(problems)} DIFFERENCES")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
