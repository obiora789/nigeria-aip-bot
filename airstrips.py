"""
airstrips.py — the AIP's list of airstrips and private aerodromes (AD 2-DNXX-1).

The 2026 AIP publishes a full AD 2 section for 40 aerodromes. Thirteen more
places get ONE ROW each in "DNXX* AD 2.1 - List of airstrips and private
aerodromes" (AD 2-DNXX-1, PDF page 1024, AIRAC AMDT 03/2026): coordinates,
elevation, runway, dimension, surface, operator and remarks. Before car 5
Vannie refused five of them (Old Bauchi, Bida, Gusau, Jalingo, Oshogbo) as
having "no published aerodrome section" and did not know the other eight at
all, while the AIP prints their row (Obiora's decision, 1 Dec: show the row).

This is DATA, like resolver.AERODROMES: it decides WHICH place was named,
never what is being asked. Every cell is copied exactly as printed; a cell
the AIP leaves blank is None and is not shown. A tuple is one entry per runway
line, as the AIP prints them on separate lines. checks/check_airstrips.py
checks every cell against the PDF page.

`code` is set only where the row itself prints an indicator. Jalingo's row
prints none: AD 1.3 lists JALINGO/Danbaba Suntai (DNJA) and refers to
"AD 2-DNJA", which is not printed, and nothing in the AIP ties DNJA to this
airstrip row, so the reply does not either.
"""
from typing import Dict, Optional, Tuple

PAGE = "AD 2-DNXX-1"
PDF_PAGE = 1024
AIRAC = "AIRAC AMDT 03/2026"

# (key in each entry, column heading as printed)
COLUMNS: Tuple[Tuple[str, str], ...] = (
    ("coordinates", "Coordinates"),
    ("elevation", "Elevation (FT)"),
    ("runway", "Runway"),
    ("dimension", "Dimension (M)"),
    ("surface", "Surface"),
    ("operator", "Operator"),
    ("remarks", "Remarks"),
)

AIRSTRIPS: Dict[str, dict] = {
    "ajaokuta": dict(
        label="Ajaokuta/ Kogi", state="Kogi", code=None, names=("ajaokuta",),
        coordinates="072725N 0062740E", elevation="620", runway="06/24",
        dimension="1500 x 45", surface="Asphalt/ Concrete",
        operator="Ajaokuta Steel Company",
        remarks="Fire Cover Category IV Max. ACFT. F27 manned"),
    "ashaka": dict(
        label="Ashaka/ Gombe", state="Gombe", code=None, names=("ashaka",),
        coordinates="1014N 1129E", elevation="1000 (328m)", runway="05/23",
        dimension="1300 x 30", surface="Asphalt", operator="Ashaka Cement",
        remarks=None),
    "azare": dict(
        label="Azare/ Bauchi", state="Bauchi", code=None, names=("azare",),
        coordinates="1014N 1012E", elevation="1200", runway="04/22",
        dimension="750 x 27", surface="Laterite bound with grass", operator=None,
        remarks="Govt. owned permanent obstruction near SW end of RWY"),
    "old bauchi": dict(
        label="Old Bauchi/ Bauchi", state="Bauchi", code="DNBA",
        names=("old bauchi",),
        coordinates="101732.2674N 094902.3271E", elevation="2003",
        runway=("05/23", "15/33"), dimension=("1190 x 46", "1830 x 46"),
        surface="Laterite bound with grass", operator=None,
        remarks="Abandoned Aerodrome"),
    "bida": dict(
        label="Bida/Niger", state="Niger", code="DNBI*", names=("bida",),
        coordinates="0906N 0601E", elevation="450", runway="04/22",
        dimension="1200 x 46", surface="Asphalt", operator=None,
        remarks="Govt. owned. Critical aircraft HS 125"),
    "choba": dict(
        label="Choba/ Rivers", state="Rivers", code=None, names=("choba",),
        coordinates=None, elevation="Not AVBL", runway="Not AVBL",
        dimension="Not AVBL", surface="Not AVBL", operator="Not AVBL",
        remarks="Water Aerodrome"),
    "gusau": dict(
        label="Gusau/ Zamfara", state="Zamfara", code="DNGU*", names=("gusau",),
        coordinates="1211N 0642E", elevation="1520", runway="05/23",
        dimension="1463 x 45", surface="Laterite (unsealed)", operator=None,
        remarks="Govt. owned. MET service AVBL 0600-1800"),
    "jalingo": dict(
        label="Jalingo/ Taraba", state="Taraba", code=None, names=("jalingo",),
        coordinates="0852N 1120E", elevation="1000", runway="07/25",
        dimension="610 x 27", surface="Laterite with grass", operator=None,
        remarks="Govt. owned"),
    "kontagora": dict(
        label="Kontagora/ Niger", state="Niger", code=None, names=("kontagora",),
        coordinates="102500.0000N 0052500.0000E", elevation="1100",
        runway="05/23", dimension="1500 x 23", surface="Laterite",
        operator=None, remarks="Govt. owned"),
    "lekki": dict(
        label="Lekki/Lagos", state="Lagos", code=None, names=("lekki",),
        coordinates="NOT AVBL", elevation="NOT AVBL", runway="NOT AVBL",
        dimension="NOT AVBL", surface="NOT AVBL", operator="Chevron Nig. Ltd",
        remarks="Water Aerodrome"),
    "oshogbo": dict(
        label="Oshogbo/ Osun", state="Osun", code="DNOS*", names=("oshogbo",),
        coordinates="0746N 0429E", elevation="1000", runway="05/23",
        dimension="1326 x 46", surface="Earth", operator=None,
        remarks=("Govt. owned AVBL HY.RWY. 08/26 Slope 0.5% visual landing "
                 "aid not available. No Fire Cover.")),
    "potiskum": dict(
        label="Potiskum/ Yobe", state="Yobe", code=None, names=("potiskum",),
        coordinates="101400.0000N 0101200.0000E", elevation="1600",
        runway=("05/23", "10/28"), dimension=("1370 x 91", "730 x 91"),
        surface=("Laterite", "Laterite"), operator=None,
        remarks="Govt. owned. MET service AVBL 0600-1800"),
    "shiroro": dict(
        label="Shiroro/ Niger", state="Niger", code=None, names=("shiroro",),
        coordinates="095034N 064557E", elevation="1305", runway="07/25",
        dimension="1270 x 15 (strip 1342 x 22)", surface="Asphalt",
        operator="NEPA HQ. 24-25 Marina PMB 12030, Lagos.", remarks=None),
}

# What AD 1.3 (the index to aerodromes) adds, quoted as printed.
AD13_NOTES: Dict[str, str] = {
    "old bauchi": "AD 1.3 also marks BAUCHI/Old Bauchi (DNBA) \"AD closed\".",
    "jalingo": ("AD 1.3 lists JALINGO/Danbaba Suntai (DNJA) and refers to "
                "\"AD 2-DNJA\", but no such section is printed, and the AIP does "
                "not say that this airstrip row is DNJA."),
}


def _words(s: str) -> set:
    import re
    return set(re.sub(r"[^a-z0-9 ]", " ", (s or "").lower()).split())


def named(name: str) -> Optional[str]:
    """The airstrip whose name is in `name` (every word, any order), or None."""
    words = _words(name)
    for key, a in AIRSTRIPS.items():
        if any(_words(n) <= words for n in a["names"]):
            return key
    return None


def by_code(code: str) -> Optional[str]:
    """The airstrip whose row prints this indicator (with or without '*')."""
    c = (code or "").upper().rstrip("*")
    for key, a in AIRSTRIPS.items():
        if a["code"] and a["code"].rstrip("*") == c:
            return key
    return None


def own_words(key: str) -> set:
    """Words that only qualify this airstrip: its names and its printed state.
    'Azare, Bauchi' names Azare; 'Bauchi' there is the state, not DNBC."""
    a = AIRSTRIPS[key]
    out = _words(a["state"])
    for n in a["names"]:
        out |= _words(n)
    return out


def title(key: str) -> str:
    a = AIRSTRIPS[key]
    code = f" ({a['code']})" if a["code"] else ""
    return f"{a['label'].replace('/ ', '/')}{code}"


def _cell(v) -> str:
    return "; ".join(v) if isinstance(v, tuple) else v


def reply(key: str, disclaimer: str = "") -> str:
    """The row exactly as printed, and plainly what it is: a list entry, not a
    full aerodrome section, so anything not in the row is not published."""
    a = AIRSTRIPS[key]
    lines = [
        f"{title(key)}",
        "",
        "The 2026 AIP has no full aerodrome section for this place. It appears "
        f"only as one row in the list of airstrips and private aerodromes "
        f"({PAGE}). This is that row, as printed:",
        "",
    ]
    for k, heading in COLUMNS:
        if a.get(k) is not None:
            lines.append(f"{heading}: {_cell(a[k])}")
    note = AD13_NOTES.get(key)
    if note:
        lines += ["", note]
    lines += ["", "Nothing else about it (frequencies, services, procedures, "
                  "charts) is published in that list.",
              "", f"Source: AIP {PAGE} ({AIRAC})"]
    if disclaimer:
        lines += ["", disclaimer]
    return "\n".join(lines)
