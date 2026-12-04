"""
gen3.py — GEN 3 SERVICES, kept as the AIP prints it (car 5, 3 Dec).

Obiora: "Build all the GENs. 3.1 till the end because all the information
are relevant." Vannie read none of GEN 3 before (GEN 3.3 contacts came first,
in ats_units.py). Each subsection is added here as DATA, checked against the
PDF by checks/check_gen3.py:

  PARAGRAPHS  every numbered paragraph (3.5.1 ... 3.5.9), its words exactly
              as printed. `lines` are the printed lines; reply() joins them
              into readable paragraphs without changing a word.
  MET_STATIONS  the 3.5.3 table, one row per aerodrome, columns as printed.
              Columns 4 (observation system and sites) and 6 (climatological
              information) are empty for every row, so they are not kept.

The model chooses a paragraph by NUMBER (schemas.gen3_para) from contents(),
the AIP's own numbers and titles, exactly as it chooses an AD 2 subsection.
"""
import re
from typing import Dict, List, Optional

AIRAC = "AIRAC AMDT 03/2026"
PAGE_LABELS = {102: "GEN 3.5-1", 103: "GEN 3.5-2", 104: "GEN 3.5-3"}

# Paragraphs whose answer is a per-place TABLE rather than text.
TABLES = {"3.5.3": "met_stations"}

PARAGRAPHS: List[dict] = [
    dict(num='3.5.1', title='Responsible services', pdf_page=102,
         lines=(
             '3.5.1.1 The meteorological services for civil aviation are',
             'provided by the Nigerian Meteorological Agency.',
             'Postal address: The Director General/CEO',
             'Nigerian Meteorological Agency (NIMET)',
             'National Weather Forecasting and Climate',
             'Research Centre.',
             'P.M.B 615 Garki Abuja',
             'Bill Clinton Drive Nnamdi Azikiwe Int’l Airport',
             'Abuja F.C.T',
             'TEL: +2348136579287',
         )),
    dict(num='3.5.2', title='Area of responsibility', pdf_page=102,
         lines=(
             'Area covered by Kano FIR and Lagos Sub-FIR.',
         )),
    dict(num='3.5.3', title='Meteorological observations and reports', pdf_page=102,
         lines=(

         )),
    dict(num='3.5.4', title='Types of services provided', pdf_page=103,
         lines=(
             'a) Area Met Watch Services is provided for the Kano ACC and',
             'Lagos ACC.',
             'b) Pre-flight documentation from the Aerodrome Meteorological',
             'Offices at Kano, Port Harcourt, Abuja and Lagos and also the',
             'Meteorological Offices at Sokoto, Maiduguri, Kaduna, Minna,',
             'Yola, Ilorin, Dutse,Bauchi, Gombe airports are available during',
             'hajj period.',
             'c) Crew briefing is available at all airports Meteorological Offices/',
             'Stations.',
             'd) Flight originating from non-forecast office aerodromes must',
             'request their flight (route) weather and terminal forecasts',
             'through the meteorological observatory at the aerodromes and',
             'should allow for at least 3 hours, prior to their departure, for',
             'these reports to be obtained from the responsible Aerodrome',
             'Meteorological Office. However, an advance aircraft movement',
             'schedule from the regular operators will speed up this process.',
             'e) Trend-type aerodrome forecasts are provided routinely from',
             'Aerodrome Meteorological Offices.',
             'f) Area forecasts for special flights are available on request from',
             'the responsible Aerodrome Meteorological Office.',
             'g) Runway visual range observations are provided at Kano, Abuja,',
             'Enugu, Lagos and Port Harcourt only.',
         )),
    dict(num='3.5.5', title='Notifications required from operators', pdf_page=104,
         lines=(
             'Notifications from operators in respect of briefing, flight',
             'documentation and other meteorological information needed by',
             'them (in accordance with Nigeria Civil Aviation Regulation',
             '(Nig.CAR) Part 14.6 is normally required sufficiently in advance.',
             '3.5.5.1 The meteorological Agency shall be notified by the',
             'operator requiring service when:',
             '1. new routes or new types of operations are planned;',
             '2. changes of a lasting character are to be made in scheduled',
             'operations; and',
             '3. other changes, affecting the provision of Meteorological Service,',
             'are planned.',
             'Such information shall contain all details necessary for the planning',
             'of appropriate arrangements by the Meteorological authority.',
             '3.5.5.2 The aerodrome meteorological office, or the',
             'meteorological office concerned, shall be notified by the operator or',
             'a flight crew member of flight schedules:',
             '1. when non-scheduled flights are to be operated; and',
             '2. when flights are delayed, advanced or cancelled.',
             '3.5.5.3 The notification to the aerodrome Meteorological',
             'Office or the Meteorological Office concerned, of individual flights',
             'should contain the following information except that, in the case of',
             'scheduled flights, the requirement for some or all of this information',
             'may be waived by agreement between the meteorological office and',
             'the operator:',
             'a) aerodrome of departure and estimated time of departure;',
             'destination and estimated time of arrival.',
             'b) route to be flown and estimated times of arrival at, and departure',
             'from, any intermediate aerodrome(s);',
             'c) alternate aerodromes needed to complete the operational flight',
             'plan and taken from the relevant list contained in the regional air',
             'navigational plan;',
             'd) cruising level;',
             'e) type of meteorological information requested for a flight crew',
             'member; whether flight documentation and/or briefing or',
             'consultation; and',
             'f) time(s) at which briefing, consultation and/or flight',
             'documentation are required.',
             'However, in accordance with Nig. CAR Part 14.6, flight',
             'documentation for flights of two hours’ duration or less, after a short',
             'stop or turnaround would be given meteorological information limited',
             'to the information operationally needed, also on request.',
         )),
    dict(num='3.5.6', title='Aircraft reports', pdf_page=104,
         lines=(
             'Pursuant to Nig. CAR Part 14.6, the making and transmission of',
             'aircraft reports (AIREP) is required at specific reporting points along',
             'air routes.',
             '3.5.6.1 ATS/MET reporting points designated in respect to',
             'routes crossing FIR are indicated in the section ENR 2.',
             '3.5.6.2 Applicable ICAO documents',
             'ICAO Standards and Recommended Practices contained in the',
             'following documents are applied:',
             '– Annex 3 Meteorological Service for International Air Navigation,',
             '– Doc 7030 Regional Supplementary Procedures (MET',
             'Procedure for the AFI Region),',
             '– Doc 8896 Manual of Aeronautical Meteorological Practice,',
             '– Doc 9328 Manual of Runway Visual Range observing and',
             'Reporting practices.',
         )),
    dict(num='3.5.7', title='VOLMET service', pdf_page=104,
         lines=(
             'TO BE DEVELOPED.',
         )),
    dict(num='3.5.8', title='SIGMET service', pdf_page=104,
         lines=(
             'SIGMET service shall be provided by the Kano and Lagos',
             'Meteorological Watch Offices (MWO). It would cover the occurrence',
             'and/or expected occurrence of specified en-route weather',
             'phenomena which may affect the safety of aircraft operations, and',
             'of the development of those phenomena in time and space. The',
             'space shall refer to the land and airspace of the Nigerian territory',
             'including the adjacent international waters, comprising a single FIR',
             '(KANO FIR).',
             'The MWO in Kano and Lagos are responsible for the provision of',
             'this service for KANO and LAGOS Sector (ACC) respectively.',
         )),
    dict(num='3.5.9', title='Other automated meteorological services', pdf_page=104,
         lines=(
             'Automatic weather Observation Stations, lightening/thunderstorm',
             'detector are available at Lagos, Abuja, Kano, Port Harcourt and',
             'Enugu Airports.',
         )),
]

MET_STATIONS: List[dict] = [
    dict(name='ABUJA', code='DNAA', observation='Hourly and half-hourly observation/Special weather reports',
         reports='METAR, SPECI Trend RVR, Trend Landing Forecast,Takeoff data,WSW (wind shear warning), Aerodrome warning, AIRMET, SIGMET', hours='H24'),
    dict(name='AKURE', code='DNAK', observation='Hourly observation/ Special weather reports',
         reports=None, hours='H24'),
    dict(name='ANAMBRA', code='DNAN', observation='Hourly and half Hourly observation/Special weather reports',
         reports=None, hours='H12'),
    dict(name='ASABA', code='DNAS', observation='Hourly observation/ Special weather reports',
         reports=None, hours='H24'),
    dict(name='BENIN', code='DNBE', observation='Hourly observation/ Special weather reports',
         reports=None, hours='H24'),
    dict(name='CALABAR', code='DNCA', observation='Hourly observation/ Special weather reports',
         reports=None, hours='H24'),
    dict(name='EBONYI', code='DNEB', observation='Hourly observation/ Special weather reports',
         reports=None, hours='H12'),
    dict(name='ENUGU', code='DNEN', observation='Hourly observation/ Special weather reports',
         reports='Takeoff data,WSW(wind shear warning), Aerodrome warning, AIRMET, SIGMET', hours='H24'),
    dict(name='GOMBE', code='DNGO', observation='Hourly observation/ special Weather reports',
         reports=None, hours='H24'),
    dict(name='IBADAN', code='DNIB', observation='Hourly observation/ Special weather reports',
         reports=None, hours='H24'),
    dict(name='ILORIN', code='DNIL', observation='Hourly and half-hourly observation/Special weather reports',
         reports=None, hours='H24'),
    dict(name='JOS', code='DNJO', observation='Hourly observation/ Special weather reports',
         reports=None, hours='H24'),
    dict(name='KADUNA', code='DNKA', observation='Hourly and half-hourly observation/Special weather reports.',
         reports=None, hours='H24'),
    dict(name='KANO', code='DNKN', observation='Hourly and half-hourly observation/Special weather reports/Forecasts for landing and take-off',
         reports='Takeoff data,WSW(wind shear warning), Aerodrome warning, AIRMET, SIGMET', hours='H24'),
    dict(name='KATSINA', code='DNKT', observation='Hourly observation/ Special weather reports',
         reports=None, hours='H24'),
    dict(name='LAGOS (IKEJA)', code='DNMM', observation='Hourly and half-hourly observation/Special weather reports/Forecasts for landing and take-off',
         reports='Takeoff data,WSW(wind shear warning), Aerodrome warning, AIRMET, SIGMET', hours='H24'),
    dict(name='MAIDUGURI', code='DNMA', observation='Hourly and half-hourly observation/Special weather reports',
         reports=None, hours='H24'),
    dict(name='MAKURDI', code='DNMK', observation='Hourly observation/ Special weather reports',
         reports=None, hours='H24'),
    dict(name='MINNA', code='DNMN', observation='Hourly observation/ Special weather reports',
         reports=None, hours='H24'),
    dict(name='OSUBI', code='DNSU', observation='Hourly observation/ Special weather reports',
         reports=None, hours='H24'),
    dict(name='OWERRI', code='DNIM', observation='Hourly observation/ Special weather reports',
         reports=None, hours='H24'),
    dict(name='PORT HARCOURT', code='DNPO', observation='Hourly and Half Hourly observation/Special weather reports',
         reports='Takeoff data,WSW(wind shear warning), Aerodrome warning, AIRMET, SIGMET', hours='H24'),
    dict(name='SOKOTO', code='DNSO', observation='Hourly observation/ Special weather reports',
         reports=None, hours='H24'),
    dict(name='UYO', code='DNAI', observation='Hourly observation/ Special weather reports',
         reports=None, hours='H24'),
    dict(name='WARRI', code=None, observation='Hourly observation/ Special weather reports',
         reports=None, hours='H24'),
    dict(name='YOLA', code='DNYO', observation='Hourly observation/ Special weather reports',
         reports=None, hours='H24'),
    dict(name='ZARIA', code='DNZA', observation='Hourly observation/ Special weather reports',
         reports=None, hours='H24'),
]

_BY_NUM: Dict[str, dict] = {p["num"]: p for p in PARAGRAPHS}

# Another name the AIP prints for a 3.5.3 place, shown beside its row in the
# model's contents. Measured 4 Dec: "MET observation hours at Abakaliki" got
# no paragraph 2 runs in 3 — the table prints EBONYI, GEN 2.4 prints
# "ABAKALIKI/Ebonyi DNEB" (the same names resolver.PRINTED_NAMES matches).
ALSO_PRINTED_AS: Dict[str, str] = {"DNEB": "GEN 2.4: ABAKALIKI/Ebonyi"}

# A printed line that starts a new item keeps its own line in a reply;
# every other line continues the sentence before it.
_ITEM = re.compile(r"^(\d+(\.\d+)+\s|[a-z]\)\s|\d+\.\s|– |Postal address:|TEL:)")


_PREVIEW_WORDS = 9      # opening words of each printed item
_PREVIEW_ITEMS = 8      # items per paragraph


def _items(lines) -> List[str]:
    """The paragraph's printed items (sub-paragraphs, a), 1., -), as joined
    by _flow, each cut to its first words: what the paragraph holds, in the
    AIP's own words, for the model to choose by."""
    out = []
    for item in _flow(lines).split("\n")[:_PREVIEW_ITEMS]:
        w = item.split()
        out.append(" ".join(w[:_PREVIEW_WORDS]) + (" …" if len(w) > _PREVIEW_WORDS else ""))
    return out


def contents() -> List[str]:
    """What the model chooses from: each paragraph's number and title, with
    the opening words of its printed items. Measured 3 Dec: by titles alone
    the model sent 'Where are lightning detectors available?' to 3.5.4 and
    'Which ICAO documents apply…' to 3.5.1 — the answers sit under '3.5.9
    Other automated meteorological services' and the sub-heading '3.5.6.2
    Applicable ICAO documents', which the titles do not show."""
    sub = {"3.5": "Meteorological services"}
    out = []
    for p in PARAGRAPHS:
        head = f"{p['num']} {p['title']} ({sub[p['num'][:3]]})"
        if p["num"] in TABLES:
            rows = ", ".join(
                r["name"] + (f" ({r['code']}" + (f"; {ALSO_PRINTED_AS[r['code']]}"
                                                 if r["code"] in ALSO_PRINTED_AS else "")
                             + ")" if r["code"] else "")
                for r in MET_STATIONS)
            head += (" [a table, one row per aerodrome: its type and frequency of "
                     "observation, MET reports, and hours of operation. Rows: "
                     + rows + "]")
        elif p["lines"]:
            head += " [" + " | ".join(_items(p["lines"])) + "]"
        out.append(head)
    return out


def paragraph(num: str) -> Optional[dict]:
    return _BY_NUM.get((num or "").strip())


def _flow(lines) -> str:
    out: List[str] = []
    for l in lines:
        ends = bool(out) and out[-1].rstrip().endswith((".", ":"))
        if out and not _ITEM.match(l) and not (ends and l.strip()[:1].isupper()):
            out[-1] = f"{out[-1]} {l.strip()}"
        else:
            out.append(l.strip())
    return "\n".join(out)


def _source(pages) -> str:
    labels = sorted({PAGE_LABELS[n] for n in pages})
    return f"Source: AIP {', '.join(labels)} ({AIRAC})"


def reply(num: str, disclaimer: str = "") -> str:
    p = _BY_NUM[num]
    lines = [f"GEN {p['num']} {p['title']}, as printed:", "", _flow(p["lines"]),
             "", _source([p["pdf_page"]])]
    if disclaimer:
        lines += ["", disclaimer]
    return "\n".join(lines)


def met_rows(code: str = "", name: str = "") -> List[dict]:
    """3.5.3 rows for a place: by its printed indicator, else by its printed
    name (WARRI is printed without one)."""
    c, n = (code or "").upper(), " ".join((name or "").upper().split())
    return [r for r in MET_STATIONS
            if (c and r["code"] == c) or (n and r["name"] == n)]


def met_reply(rows: List[dict], place_label: str = "", disclaimer: str = "",
              note: str = "") -> str:
    head = (f"GEN 3.5.3 Meteorological observations and reports, {place_label}, as printed:"
            if place_label else
            "GEN 3.5.3 Meteorological observations and reports, as printed:")
    lines = [head, ""]
    for r in rows:
        lines.append(f"{r['name']}" + (f" ({r['code']})" if r["code"] else ""))
        lines.append(f"  Observations: {r['observation']}")
        if r["reports"]:
            lines.append(f"  MET reports and supplementary information: {r['reports']}")
        lines.append(f"  Hours of operation: {r['hours']}")
        lines.append("")
    if note:
        lines += [note, ""]
    pages = sorted({102 if MET_STATIONS.index(r) < 13 else 103 for r in rows}) or [102]
    lines.append(_source(pages))
    if disclaimer:
        lines += ["", disclaimer]
    return "\n".join(lines)


def met_none_reply(place_label: str, disclaimer: str = "") -> str:
    lines = [f"The GEN 3.5.3 table of meteorological observations and reports "
             f"has no row for {place_label}.", "",
             "An aerodrome's own MET office details, where published, are in its AD 2.11.",
             "", _source([102, 103])]
    if disclaimer:
        lines += ["", disclaimer]
    return "\n".join(lines)
