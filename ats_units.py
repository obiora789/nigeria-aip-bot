"""
ats_units.py — GEN 3.3 Air Traffic Services: the ATS units address list
(3.3.6.1, GEN 3.3-1 to GEN 3.3-5, PDF pages 92-96, AIRAC AMDT 03/2026) and the
responsible-service contact (3.3.1).

Why (car 5, 2 Dec): Vannie had nothing that reads GEN 3.3. AD 2.2 prints the
AIRPORT OPERATOR's number (FAAN), not the tower's: Kano AD 2.2 gives FAAN
+234 816 739 7896, GEN 3.3 gives Kano TWR +234 815 090 5205. A pilot asking
for the tower's phone must get the tower's row. Kaduna Military TWR and
Port Harcourt Military TWR, which have no AD section at all, are here too.

DATA, copied exactly as printed and checked by checks/check_ats_units.py
against the PDF. The Telefax NR column is empty on every page, so it is not
kept. `address` "As TWR" / "As ACC" is printed as such: the unit shares the
postal address of the TWR / ACC at the same place.

`icao` is where the unit is: the location indicator in its own AFS address
(DNKNZTZX -> DNKN); a unit without one takes it from the unit of the same
place that has one (Kano ACC/APP/RCC -> DNKN). Two are named, not coded:
  Kaduna Military TWR -> DNKM (AD 1.3: KADUNA/Kaduna Military DNKM)
  Port Harcourt Military TWR -> DNPM (AD 1.3: PORT HARCOURT/NAF Base (MIL)
    DNPM; AD 3-DNPS 2.18 calls the same unit "NAF Tower (DNPM)").

Printed as the AIP prints them, including two that look like AIP errors,
for AIS: Kano ACC "+234 815 090 789" (one digit short of a Nigerian
number), and Benin TWR and Ilorin TWR both "+234 915 509 0767".
"""
from typing import Dict, List, Optional, Tuple

SECTION = "GEN 3.3"
AIRAC = "AIRAC AMDT 03/2026"
PAGES = {92: "GEN 3.3-1", 93: "GEN 3.3-2", 94: "GEN 3.3-3", 95: "GEN 3.3-4", 96: "GEN 3.3-5"}


def _u(unit, icao, p, address, phones, emails, afs):
    return dict(unit=unit, icao=icao, page=p, address=address,
                phones=phones, emails=emails, afs=afs)


UNITS: List[dict] = [
    _u('Abuja APP', 'DNAA', p=92,
       address='As TWR',
       phones=('+234 905 437 4156', '+234 915 509 0747'), emails=(), afs=None),
    _u('Abuja RSC', 'DNAA', p=92,
       address='As TWR',
       phones=('+234 805 609 8921', '+234 915 509 0735'), emails=(), afs=None),
    _u('Abuja TWR', 'DNAA', p=92,
       address='Air Traffic Services NAMA, Nnamdi Azikiwe International Airport PMB 182 - Garki, Abuja, Nigeria',
       phones=('+234 809 015 6638',), emails=('dnaaztz@nama.gov.ng',), afs='DNAAZTZX'),
    _u('Akure TWR', 'DNAK', p=92,
       address='Air Traffic Services NAMA, Akure Airport PMB 743, Akure Nigeria',
       phones=('+234 911 839 3277', '+234 815 090 0958'), emails=('akuretower@nama.gov.ng',), afs='DNAKZTZX'),
    _u('Anambra TWR', 'DNAN', p=92,
       address='Air Traffic Services NAMA, Chinua Achebe Airport, Umueri, Nigeria',
       phones=('+234 811 805 8821', '+234 916 609 0781'), emails=(), afs='DNANZTZX'),
    _u('Asaba TWR', 'DNAS', p=93,
       address='Air Traffic Services NAMA, Asaba Airport Asaba, Delta, Nigeria',
       phones=('+234 805 145 7808', '+234 915 509 0763'), emails=('asabatower@nama.gov.ng',), afs='DNASZTZX'),
    _u('Bauchi TWR', 'DNBC', p=93,
       address='Air Traffic Services NAMA, Sir Abubakar Tafawa Balewa Airport BauchI, Nigeria',
       phones=('+234 705 745 2464', '+234 906 573 8593'), emails=('bauchitower@nama.gov.ng',), afs='DNBCZTZX'),
    _u('Bayelsa TWR', 'DNBY', p=93,
       address='Air Traffic Services NAMA, Bayelsa Airport Amassoma, Nigeria',
       phones=('+234 803 733 5355', '+234 905 185 5010', '+234 915 509 0780'), emails=('bayelsatower@nama.gov.ng',), afs='DNBYZTZX'),
    _u('Benin TWR', 'DNBE', p=93,
       address='Air Traffic Services NAMA, Benin Airport PMB 1153, Benin Nigeria',
       phones=('+234 807 879 2879', '+234 915 509 0767'), emails=('benintower@nama.gov.ng',), afs='DNBEZTZX'),
    _u('Calabar TWR', 'DNCA', p=93,
       address='Air Traffic Services NAMA, Margaret Ekpo Intl. Airport PMB 1040, Calabar Nigeria',
       phones=('+234 818 008 4574', '+234 915 509 0766'), emails=('calabartower@nama.gov.ng',), afs='DNCAZTZX'),
    _u('Dutse TWR', 'DNDS', p=93,
       address='Air Traffic Services NAMA, Dutse Airport Dutse - Jigawa Nigeria',
       phones=('+234 818 683 4415', '+234 915 509 0769'), emails=('dutsetower@nama.gov.ng',), afs='DNDSZTZX'),
    _u('Ekiti TWR', 'DNET', p=93,
       address='Air Traffic Services NAMA, Ado Ekiti Airport Ekiti Nigeria.',
       phones=('+234 803 329 1741',), emails=(), afs='DNETZTZX'),
    _u('Enugu RSC', 'DNEN', p=93,
       address='As TWR',
       phones=('+234 811 115 7522', '+234 915 509 0734'), emails=(), afs=None),
    _u('Enugu TWR', 'DNEN', p=93,
       address='Air Traffic Services NAMA, Akanu Ibiam International Airport PMB 2005, Enugu Nigeria',
       phones=('+234 705 561 6034', '+234 915 509 0750'), emails=('enugutower@nama.gov.ng',), afs='DNENZTZX'),
    _u('Escravos TWR', 'DNES', p=93,
       address='Air Traffic Services NAMA, Escravos Airport, Escravos, Delta State, Nigeria',
       phones=('+234 812 606 6055',), emails=('escravostower@nama.gov.ng',), afs='DNESZTZX'),
    _u('Finima TWR', 'DNFB', p=93,
       address='Air Traffic Services NAMA, Finima Airstrip, Finima Bonny Island, Liaison road, Bonny Island, Rivers State, Nigeria',
       phones=('+234 803 905 0000', '+234 803 905 1511', '+234 803 905 1512'), emails=('finimatower@nama.gov.ng',), afs='DNFBZTZX'),
    _u('Forcados TWR', 'DNFD', p=93,
       address='Air Traffic Services NAMA, Forcados Terminal Shell Petroleum Development Company Ltd, P. O. Box 263, Port Harcourt, Rivers State, Nigeria',
       phones=('+234 807 031 4604',), emails=('forcadostower@nama.gov.ng',), afs='DNFDZTZX'),
    _u('Gombe TWR', 'DNGO', p=93,
       address='Air Traffic Services NAMA, Gombe Airport, Gombe Nigeria',
       phones=('+234 903 429 7219',), emails=('gombetower@nama.gov.ng',), afs='DNGOZTZX'),
    _u('Ibadan TWR', 'DNIB', p=94,
       address='Air Traffic Services NAMA, Ibadan Airport PMB 5135, Ibadan, Oyo State Nigeria',
       phones=('+234 815 863 5597', '+234 915 509 0760'), emails=('ibadantower@nama.gov.ng',), afs='DNIBZTZX'),
    _u('Ilorin RSC', 'DNIL', p=94,
       address='As TWR',
       phones=('+234 915 509 0733',), emails=(), afs=None),
    _u('Ilorin TWR', 'DNIL', p=94,
       address='Air Traffic Services NAMA, Ilorin Airport PMB 1448, Ilorin Nigeria',
       phones=('+234 808 985 3882', '+234 915 509 0767'), emails=('ilorintower@nama.gov.ng',), afs='DNILZTZX'),
    _u('Jalingo TWR', 'DNJA', p=94,
       address='Air Traffic Services NAMA, Jalingo Airport, Jalingo Nigeria',
       phones=('+234 816 633 4088',), emails=('jalingotower@nama.gov.ng',), afs='DNJAZTZX'),
    _u('Jos TWR', 'DNJO', p=94,
       address='Air Traffic Services NAMA, Yakubu Gowon Airport PMB 2039, Jos Nigeria',
       phones=('+234 903 129 1467', '+234 915 509 0770'), emails=('jostower@nama.gov.ng',), afs='DNJOZTZX'),
    _u('Kano ACC', 'DNKN', p=94,
       address='Air Traffic Services NAMA, Mallam Aminu Kano International Airport PMB 3010, Kano, Nigeria',
       phones=('+234 815 090 789',), emails=('kanoacc@nama.gov.ng',), afs=None),
    _u('Kaduna TWR', 'DNKA', p=94,
       address='Air Traffic Services NAMA, Kaduna Airport PMB 2102, Kaduna Nigeria',
       phones=('+234 805 447 7428', '+234 809 484 0646', '+234 915 509 0771'), emails=('kadunatower@nama.gov.ng',), afs='DNKAZTZX'),
    _u('Kaduna Military TWR', 'DNKM', p=94,
       address=None,
       phones=('+234 806 902 0189',), emails=(), afs=None),
    _u('Kano APP', 'DNKN', p=94,
       address='As ACC',
       phones=(), emails=('appkano@nama.gov.ng',), afs=None),
    _u('Kano RCC', 'DNKN', p=94,
       address='As ACC',
       phones=('+234 811 115 7584', '+234 915 509 0739'), emails=(), afs=None),
    _u('Kano TWR', 'DNKN', p=94,
       address='As ACC',
       phones=('+234 815 090 5205',), emails=('dnknztz@nama.gov.ng',), afs='DNKNZTZX'),
    _u('Kashimbila TWR', 'DNKS', p=94,
       address='Air Traffic Services NAMA, Kashimbila Airport Taraba Nigeria',
       phones=(), emails=(), afs='DNKSZTZX'),
    _u('Katsina TWR', 'DNKT', p=94,
       address='Air Traffic Services NAMA, Umaru Musa Yaradua Airport PMB 2102, Katsina Nigeria',
       phones=('+234 807 348 2095',), emails=('katsinatower@nama.gov.ng',), afs='DNKTZTZX'),
    _u('Kebbi TWR', 'DNBK', p=94,
       address='Air Traffic Services NAMA, Sir Ahmadu Bello Airport, Birnin Kebbi, Nigeria',
       phones=('+234 708 612 9009',), emails=('kebbitower@nama.gov.ng',), afs='DNBKZTZX'),
    _u('Lagos ACC', 'DNMM', p=94,
       address='Air Traffic Services NAMA, Murtala Muhammed Int’l Airport PMB 21084, Ikeja, Lagos, Nigeria',
       phones=('+234 818 431 1010',), emails=('lagacc@nama.gov.ng',), afs=None),
    _u('Lagos APP', 'DNMM', p=95,
       address='As ACC',
       phones=('+234 818 431 1010',), emails=('mmiaapproach@nama.gov.ng',), afs=None),
    _u('Lagos RCC', 'DNMM', p=95,
       address='As ACC',
       phones=('+234 811 115 7583', '+234 915 509 0731'), emails=(), afs=None),
    _u('Lagos TWR', 'DNMM', p=95,
       address='As ACC',
       phones=('+234 809 396 3605', '+234 905 477 4278'), emails=('dnmmztz@nama.gov.ng', 'mmia.tower@nama.gov.ng'), afs='DNMMZTZX'),
    _u('Maiduguri TWR', 'DNMA', p=95,
       address='Air Traffic Services NAMA, Maiduguri Airport, PMB 1002, Maiduguri, Nigeria',
       phones=('+234 706 850 1595', '+234 915 509 0756'), emails=('maiduguritower@nama.gov.ng',), afs='DNMAZTZX'),
    _u('Maiduguri RSC', 'DNMA', p=95,
       address='As TWR',
       phones=('+234 915 509 0737',), emails=(), afs=None),
    _u('Makurdi TWR', 'DNMK', p=95,
       address='Air Traffic Services NAMA, Makurdi Airport, off Gboko Road, 970101 Makurdi, Nigeria',
       phones=('+234 815 189 9615', '+234 915 509 0788'), emails=(), afs='DNMKZTZX'),
    _u('Minna TWR', 'DNMN', p=95,
       address='Air Traffic Services NAMA, Minna Airport PMB 59, Minna Nigeria',
       phones=('+234 806 919 4677', '+234 915 509 0776'), emails=('minnatower@nama.gov.ng',), afs='DNMNZTZX'),
    _u('Ogun TWR', 'DNOG', p=95,
       address='Air Traffic Services NAMA, Gateway Airport Iperu, Ogun State, Nigeria',
       phones=('+234 708 924 8136',), emails=(), afs='DNOGZTZX'),
    _u('Osubi TWR', 'DNSU', p=95,
       address='Air Traffic Services NAMA, Osubi Airport Osubi, Nigeria',
       phones=('+234 809 345 0640', '+234 906 965 6459', '+234 915 509 0762'), emails=('Osubitower@nama.gov.ng',), afs='DNSUZTZX'),
    _u('Owerri TWR', 'DNIM', p=95,
       address='Air Traffic Services NAMA, Sam Mbakwe Airport, PMB 1016, Owerri, Imo State Nigeria',
       phones=('+234 811 928 4005', '+234 915 509 0764'), emails=('Owerritower@nama.gov.ng',), afs='DNIMZTZX'),
    _u('Port Harcourt APP', 'DNPO', p=95,
       address='As TWR',
       phones=('+234 815 057 4445', '+234 915 509 0741'), emails=('appphc@nama.gov.ng',), afs=None),
    _u('Port Harcourt Military TWR', 'DNPM', p=95,
       address=None,
       phones=('+234 818 364 8790',), emails=(), afs=None),
    _u('Port Harcourt RSC', 'DNPO', p=95,
       address='As TWR',
       phones=('+234 811 115 7524', '+234 915 509 0782'), emails=(), afs=None),
    _u('Port Harcourt TWR', 'DNPO', p=95,
       address='Air Traffic Services NAMA, Obafemi Jeremiah Awolowo International Airport PMB 6077, Port Harcourt, Rivers State Nigeria',
       phones=('+234 815 057 5937',), emails=('dnpoztz@nama.gov.ng',), afs='DNPOZTZX'),
    _u('Sokoto RSC', 'DNSO', p=95,
       address='As TWR',
       phones=('+234 915 509 0736',), emails=(), afs=None),
    _u('Sokoto TWR', 'DNSO', p=95,
       address='Air Traffic Services NAMA, Saddiq Abubakar III Airport PMB 2167, Sokoto Nigeria',
       phones=('+234 805 926 5529', '+234 809 495 1456', '+234 915 509 0736'), emails=('sokototower@nama.gov.ng',), afs='DNSOZTZX'),
    _u('Uyo TWR', 'DNAI', p=96,
       address='Air Traffic Services NAMA, Victor Attah Airport, Uyo, Nigeria',
       phones=('+234 902 873 4845', '+234 802 564 7202'), emails=('uyotower@nama.gov.ng',), afs='DNAIZTZX'),
    _u('Yola TWR', 'DNYO', p=96,
       address='Air Traffic Services NAMA, Yola Airport PMB 2003, Yola, Nigeria',
       phones=('+234 816 349 2120',), emails=('yolatower@nama.gov.ng',), afs='DNYOZTZX'),
    _u('Zaria TWR', 'DNZA', p=96,
       address='Air Traffic Services NAMA, Zaria Aerodrome, Zaria Nigeria',
       phones=('+234 807 723 4787', '+234 903 899 5014', '+234 904 048 0709'), emails=('zariatower@nama.gov.ng',), afs='DNZAZTZX'),
]

# 3.3.1 Responsible services (GEN 3.3-1), as printed.
RESPONSIBLE = dict(
    page=92,
    text=("The authority responsible for the overall administration of air "
          "traffic services provided for international civil aviation is the "
          "Managing Director NAMA. However the authority is delegated to the "
          "Director of Air Traffic Services."),
    address=("Director of Air Traffic Services", "Nigerian Airspace Management Agency",
             "Private Mail Bag 21084", "Ikeja", "Nigeria"),
    phones=("+234 802 331 8315", "+234 703 922 4842"),
    emails=("tayojohn2023@gmail.com", "jtayo@nama.gov.ng"),
)


def units_at(icao: str) -> List[dict]:
    """Every GEN 3.3 unit at this place, in the AIP's order."""
    c = (icao or "").upper()
    return [u for u in UNITS if u["icao"] == c]


def units_named(place: str) -> List[dict]:
    """Units whose printed place name is exactly `place` ('Jalingo')."""
    p = " ".join((place or "").lower().split())
    return [u for u in UNITS if u["unit"].rsplit(" ", 1)[0].lower() == p]


def _row(u: dict) -> List[str]:
    out = [f"{u['unit']}"]
    if u["phones"]:
        out.append("  Telephone: " + ", ".join(u["phones"]))
    if u["emails"]:
        out.append("  Email: " + ", ".join(u["emails"]))
    if u["afs"]:
        out.append(f"  AFS: {u['afs']}")
    if u["address"]:
        a = u["address"]
        if a in ("As TWR", "As ACC"):
            a = f"{a} (the same as {u['unit'].rsplit(' ', 1)[0]} {a.split()[1]})"
        out.append(f"  Postal address: {a}")
    if not (u["phones"] or u["emails"] or u["afs"]):
        out.append("  (no telephone, e-mail or AFS address printed)")
    return out


def reply(units: List[dict], place_label: str, disclaimer: str = "") -> str:
    pages = sorted({PAGES[u["page"]] for u in units})
    lines = [f"ATS units at {place_label}, from the ATS units address list "
             f"(GEN 3.3.6), as printed:", ""]
    for u in units:
        lines += _row(u) + [""]
    lines.append("These are the ATS units' own contacts. An airport operator's "
                 "contact, where an aerodrome publishes one, is a different entry, "
                 "in its AD 2.2.")
    lines += ["", f"Source: AIP {', '.join(pages)} ({AIRAC})"]
    if disclaimer:
        lines += ["", disclaimer]
    return "\n".join(lines)


def none_reply(place_label: str, disclaimer: str = "") -> str:
    lines = [f"The ATS units address list (GEN 3.3.6, GEN 3.3-1 to 3.3-5) lists "
             f"no ATS unit at {place_label}.",
             "",
             "The airport operator's contact, where published, is in that "
             "aerodrome's AD 2.2.",
             "", f"Source: AIP GEN 3.3 ({AIRAC})"]
    if disclaimer:
        lines += ["", disclaimer]
    return "\n".join(lines)


def responsible_reply(disclaimer: str = "") -> str:
    r = RESPONSIBLE
    lines = ["Air traffic services: responsible service (GEN 3.3.1), as printed:", "",
             r["text"], "", "Postal address: " + ", ".join(r["address"]),
             "TEL: " + ", ".join(r["phones"]), "e-mail: " + ", ".join(r["emails"]),
             "", "Each ATS unit's own contacts are in the ATS units address list "
             "(GEN 3.3.6): ask for a unit, e.g. 'Kano tower phone number'.",
             "", f"Source: AIP GEN 3.3-1 ({AIRAC})"]
    if disclaimer:
        lines += ["", disclaimer]
    return "\n".join(lines)
