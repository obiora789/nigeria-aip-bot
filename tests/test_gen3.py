"""Car 5 (3 Dec): GEN 3 Services as printed, chosen by the model's gen3_para.

GEN 3.5 Meteorological services is the first subsection: every numbered
paragraph word for word, and the 3.5.3 table one row per aerodrome.
checks/check_gen3.py compares the data with the PDF.
"""
import os

os.environ.setdefault("OPENAI_API_KEY", "test")
os.environ.setdefault("SUPABASE_URL", "https://test.supabase.co")
os.environ.setdefault("SUPABASE_KEY", "test")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test")

import pytest  # noqa: E402

import gen3  # noqa: E402
import resolver  # noqa: E402
from schemas import AIPQueryExtraction  # noqa: E402


@pytest.fixture(autouse=True)
def _full_index(monkeypatch):
    resolver.load_index(force=True)
    monkeypatch.setattr(resolver, "_lookup_enr_scope", lambda name: None)
    yield
    resolver.load_index(force=True)


def _ask(**kw):
    import main
    base = dict(intent="aerodrome_fact", filter_part="AD")
    base.update(kw)
    ex = AIPQueryExtraction(**base)
    return main._gen3_reply(resolver.resolve(ex), ex)


def test_the_model_chooses_from_the_aips_own_contents():
    import agent
    desc = AIPQueryExtraction.model_fields["gen3_para"].description
    for entry in gen3.contents():
        assert entry in desc
    assert "AD 2.11" in desc and "Null for current weather" in desc
    assert "gen3_para" in agent._REQUIRED_FIELDS


@pytest.mark.parametrize("num", [p["num"] for p in gen3.PARAGRAPHS
                                 if p["num"] not in gen3.TABLES])
def test_a_paragraph_reply_keeps_every_printed_word(num):
    p = gen3.paragraph(num)
    out = gen3.reply(num)
    body = out.split("\n\n", 1)[1].rsplit("\n\nSource:", 1)[0]
    assert body.split() == [w for l in p["lines"] for w in l.split()]
    assert f"GEN {num} {p['title']}" in out and "Source: AIP GEN 3.5-" in out


def test_volmet_is_answered_as_printed():
    out = _ask(intent="national_lookup", filter_part="GEN", gen3_para="3.5.7")
    assert "TO BE DEVELOPED." in out and "GEN 3.5-3" in out


@pytest.mark.parametrize("name", ["Ebonyi", "Abakaliki"])
def test_ebonyi_gets_its_met_row_by_either_printed_name(name):
    out = _ask(gen3_para="3.5.3", aerodrome_name=name)
    assert "EBONYI (DNEB)" in out and "Hours of operation: H12" in out


def test_warri_row_is_matched_by_name_and_never_given_a_code():
    out = _ask(gen3_para="3.5.3", aerodrome_name="Warri")
    assert "\nWARRI\n" in out and "DNWI" not in out
    assert "does not say which aerodrome it is" in out
    assert "OSUBI (DNSU)" in _ask(gen3_para="3.5.3", aerodrome_name="Osubi")


def test_a_place_with_no_row_says_so():
    out = _ask(gen3_para="3.5.3", aerodrome_name="Bebi")
    assert "has no row for" in out and "Hours of operation" not in out


def test_an_aerodromes_own_ad2_answer_wins():
    assert _ask(gen3_para="3.5.3", aerodrome_name="Kano", ad2_subsection="2.11") is None


def test_unknown_places_and_paragraphs_are_left_to_the_normal_flow():
    assert _ask(gen3_para="3.5.3", aerodrome_name="Heathrow") is None
    assert _ask(gen3_para="9.9.9") is None


def test_no_place_named_shows_the_whole_table():
    out = _ask(intent="national_lookup", filter_part="GEN", gen3_para="3.5.3")
    assert out.count("Hours of operation:") == len(gen3.MET_STATIONS) == 27


def test_main_answers_gen3_after_contacts_and_before_any_ad_route():
    import inspect
    import main
    src = inspect.getsource(main.process)
    ats = src.index('if getattr(ex, "ats_contact", False):')
    g3 = src.index('if getattr(ex, "gen3_para", None):')
    assert ats < g3 < src.index("An aerodrome's OWN airspace")
    assert g3 < src.index('rec["path"] = "unresolved"')
    assert "send_info(gen3_text)" in src[g3:g3 + 300]


def test_the_contents_show_each_paragraphs_printed_items():
    """3 Dec: by titles alone the model sent lightning detectors to 3.5.4 and
    the ICAO documents to 3.5.1. The contents now carry the opening words of
    each printed item, so the model chooses by what the paragraph holds."""
    c = {e.split()[0]: e for e in gen3.contents()}
    assert "Automatic weather Observation Stations, lightening/thunderstorm detector" in c["3.5.9"]
    assert "3.5.6.2 Applicable ICAO documents" in c["3.5.6"]
    assert "d) Flight originating from non-forecast office aerodromes must" in c["3.5.4"]
    assert "one row per aerodrome" in c["3.5.3"]


def test_the_table_entry_names_its_rows_with_ebonyis_other_printed_name():
    """4 Dec: 'MET observation hours at Abakaliki' got no paragraph 2 runs in 3."""
    c = {e.split()[0]: e for e in gen3.contents()}["3.5.3"]
    assert "EBONYI (DNEB; GEN 2.4: ABAKALIKI/Ebonyi)" in c
    for r in gen3.MET_STATIONS:
        assert r["name"] in c
    assert "WARRI, YOLA" in c            # printed without an indicator, so none shown
