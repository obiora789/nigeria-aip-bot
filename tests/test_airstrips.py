"""Car 5 (1 Dec): an AD 2-DNXX-1 airstrip gets its printed row, not a refusal.

AD 2-DNXX-1 (PDF p1024) prints one row each for 13 airstrips and private
aerodromes. Vannie refused Old Bauchi, Bida, Gusau, Jalingo and Oshogbo as
having "no published aerodrome section" and did not know the other eight.
checks/check_airstrips.py compares every cell with the PDF; these tests need
no PDF and no network.
"""
import os

os.environ.setdefault("OPENAI_API_KEY", "test")
os.environ.setdefault("SUPABASE_URL", "https://test.supabase.co")
os.environ.setdefault("SUPABASE_KEY", "test")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test")

import pytest  # noqa: E402

import airstrips  # noqa: E402
import resolver  # noqa: E402
from schemas import AIPQueryExtraction  # noqa: E402


@pytest.fixture(autouse=True)
def _full_index(monkeypatch):
    resolver.load_index(force=True)      # other tests seed a small index
    # The exact ENR membership lookup needs the database; none of these
    # names is an ENR entity.
    monkeypatch.setattr(resolver, "_lookup_enr_scope", lambda name: None)
    yield
    resolver.load_index(force=True)


def _res(**kw):
    base = dict(intent="runway_data", filter_part="AD")
    base.update(kw)
    return resolver.resolve(AIPQueryExtraction(**base))


def test_the_table_has_the_thirteen_rows_the_aip_prints():
    assert len(airstrips.AIRSTRIPS) == 13
    assert airstrips.PAGE == "AD 2-DNXX-1" and airstrips.PDF_PAGE == 1024


@pytest.mark.parametrize("key", sorted(airstrips.AIRSTRIPS))
def test_every_airstrip_name_reaches_its_row(key):
    a = airstrips.AIRSTRIPS[key]
    for name in (a["names"][0].title(), f"{a['names'][0].title()}, {a['state']}",
                 f"{a['names'][0].title()} airstrip"):
        assert resolver.match_name(name) == set(), name
        r = _res(aerodrome_name=name)
        assert r.icao is None and r.unresolved and r.airstrip == key, (name, r)


@pytest.mark.parametrize("state,icao", [("Bauchi", "DNBC"), ("Gombe", "DNGO"),
                                        ("Lagos", "DNMM")])
def test_a_state_named_alone_is_still_the_published_aerodrome(state, icao):
    """'Azare/Bauchi', 'Ashaka/Gombe' and 'Lekki/Lagos' print a state that is
    also a published aerodrome. The state alone keeps its aerodrome."""
    assert _res(aerodrome_name=state).icao == icao


@pytest.mark.parametrize("code,key", [("DNBA", "old bauchi"), ("DNBI", "bida"),
                                      ("DNGU", "gusau"), ("DNOS", "oshogbo")])
def test_an_indicator_printed_in_the_row_reaches_the_row(code, key):
    r = _res(icao_code=code)
    assert r.icao is None and r.airstrip == key
    assert code in r.reason       # the reason still names it (check_places)


def test_the_reply_is_the_row_as_printed_and_says_what_it_is():
    out = airstrips.reply("old bauchi", "DISCLAIMER")
    for s in ("101732.2674N 094902.3271E", "Elevation (FT): 2003",
              "Runway: 05/23; 15/33", "Dimension (M): 1190 x 46; 1830 x 46",
              "Laterite bound with grass", "Abandoned Aerodrome",
              '"AD closed"', "no full aerodrome section",
              "Source: AIP AD 2-DNXX-1 (AIRAC AMDT 03/2026)", "DISCLAIMER"):
        assert s in out, s
    # A cell the AIP leaves blank is not shown, not invented.
    assert "Operator:" not in out
    assert "Remarks:" not in airstrips.reply("ashaka")


def test_jalingo_row_is_not_claimed_to_be_dnja():
    """AD 1.3's JALINGO/Danbaba Suntai (DNJA) refers to AD 2-DNJA, which is
    not printed; the DNXX row for Jalingo prints no indicator."""
    assert airstrips.AIRSTRIPS["jalingo"]["code"] is None
    out = airstrips.reply("jalingo")
    assert "DNJA" in out and "does not say that this airstrip row is DNJA" in out
    r = _res(icao_code="DNJA")
    assert r.airstrip == "" and '"AD 2-DNJA", but no such section is printed' in r.reason


def test_eket_refusal_quotes_ad13_closed():
    for kw in (dict(aerodrome_name="Eket"), dict(icao_code="DNEK")):
        r = _res(**kw)
        assert r.unresolved and not r.airstrip
        assert 'AD 1.3 marks EKET/Eket (DNEK) "AD Closed".' in r.reason


def test_places_with_no_row_are_still_refused():
    for name, code in (("Damaturu", "DNDM"), ("Port Harcourt NAF Base", "DNPM"),
                       ("Kaduna Military", "DNKM"), ("Qua Iboe", "DNQI")):
        r = _res(aerodrome_name=name)
        assert r.unresolved and not r.airstrip and code in r.reason, name


def test_main_shows_the_row_with_feedback_buttons_not_the_refusal():
    """The airstrip branch comes before the generic refusal and uses
    send_info (an informational answer carries 👍/👎)."""
    import inspect
    import main
    src = inspect.getsource(main.process)
    strip = src.index("if res.unresolved and res.airstrip:")
    assert strip < src.index('rec["path"] = "unresolved"')
    assert "send_info(airstrips.reply(res.airstrip" in src[strip:strip + 400]


def test_the_model_is_told_every_airstrip_is_nigerian_and_in_scope():
    """Gold G-DNXX-03 'Kontagora airstrip coordinates' was refused out_of_scope
    (1 Dec): the model had never heard of Kontagora. The prompt lists every
    airstrip by name, as data, and each name as written there reaches its row."""
    import agent
    roster = agent._SYSTEM.split("THE 40 AERODROMES THIS AIP PUBLISHES")[1].split("ICAO: only set")[0]
    line = roster.split("ALSO IN NIGERIA")[1].split("\n")[0]
    assert "AD 2-DNXX-1" in line and "never meets (c)" in line
    for key, a in airstrips.AIRSTRIPS.items():
        name = "Old Bauchi" if key == "old bauchi" else a["names"][0].title()
        assert name in roster, name
        assert _res(aerodrome_name=name).airstrip == key, name
    for code in ("DNBA", "DNBI", "DNGU", "DNOS"):
        assert code not in line          # names only, no code to copy


def test_the_model_is_told_the_state_alone_is_not_the_airstrip():
    """2 Dec: 'Azare Bauchi runway surface' came back name='Bauchi' (DNBC's
    runway for Azare's question). The airstrips whose printed state is also a
    published aerodrome are named with their state, from the data."""
    import agent
    line = agent._SYSTEM.split("ALSO IN NIGERIA")[1].split("\n")[0]
    assert "Ashaka (Gombe), Azare (Bauchi) and Lekki (Lagos) are each printed" in line
    assert "never the state alone" in line
    for name, state, icao in (("Azare", "Bauchi", "DNBC"), ("Ashaka", "Gombe", "DNGO"),
                              ("Lekki", "Lagos", "DNMM")):
        assert _res(aerodrome_name=f"{name} {state}").airstrip == name.lower()
        assert _res(aerodrome_name=state).icao == icao
