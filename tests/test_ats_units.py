"""Car 5 (2 Dec): ATS unit contacts come from GEN 3.3.6, never from AD 2.2.

AD 2.2 prints the AIRPORT OPERATOR's contact (Kano: FAAN +234 816 739 7896);
GEN 3.3.6 prints each ATS unit's (Kano TWR +234 815 090 5205). Kaduna
Military TWR and Port Harcourt Military TWR have no AD section at all.
checks/check_ats_units.py compares the data with the PDF word for word.
"""
import os

os.environ.setdefault("OPENAI_API_KEY", "test")
os.environ.setdefault("SUPABASE_URL", "https://test.supabase.co")
os.environ.setdefault("SUPABASE_KEY", "test")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test")

import pytest  # noqa: E402

import ats_units  # noqa: E402
import resolver  # noqa: E402
from schemas import AIPQueryExtraction  # noqa: E402

FAAN_KANO = "+234 816 739 7896"


@pytest.fixture(autouse=True)
def _full_index(monkeypatch):
    resolver.load_index(force=True)
    monkeypatch.setattr(resolver, "_lookup_enr_scope", lambda name: None)
    yield
    resolver.load_index(force=True)


def _ask(**kw):
    import main
    base = dict(intent="aerodrome_fact", filter_part="AD", ats_contact=True)
    base.update(kw)
    ex = AIPQueryExtraction(**base)
    return main._ats_contact_reply(resolver.resolve(ex), ex)


def test_the_directory_has_every_printed_unit_at_a_known_place():
    assert len(ats_units.UNITS) == 52
    known = set(resolver.VALID_ICAO) | set(resolver.OUT_OF_SCOPE_ICAO)
    for u in ats_units.UNITS:
        assert u["icao"] in known, u["unit"]
        if u["afs"]:
            assert u["afs"][:4] == u["icao"], u["unit"]      # its own AFS address


def test_kano_tower_phone_is_the_tower_not_faan():
    out = _ask(aerodrome_name="Kano")
    assert "Kano TWR\n  Telephone: +234 815 090 5205" in out
    assert FAAN_KANO not in out
    assert "Source: AIP GEN 3.3-3 (AIRAC AMDT 03/2026)" in out
    for unit in ("Kano ACC", "Kano APP", "Kano RCC"):
        assert unit in out                     # each number under its own unit


@pytest.mark.parametrize("name,unit,phone,absent", [
    ("Kaduna Military", "Kaduna Military TWR", "+234 806 902 0189", "Kaduna TWR"),
    ("Port Harcourt NAF Base", "Port Harcourt Military TWR", "+234 818 364 8790",
     "Port Harcourt TWR"),
])
def test_military_towers_answer_under_their_own_place(name, unit, phone, absent):
    out = _ask(aerodrome_name=name)
    assert f"{unit}\n  Telephone: {phone}" in out
    assert f"\n{absent}\n" not in out


@pytest.mark.parametrize("name,military", [("Kaduna", "Kaduna Military TWR"),
                                           ("Port Harcourt", "Port Harcourt Military TWR")])
def test_the_civil_aerodrome_does_not_get_the_military_tower(name, military):
    out = _ask(aerodrome_name=name)
    assert military not in out and f"{name} TWR" in out


def test_jalingo_gets_its_tower_through_the_airstrip_name():
    out = _ask(aerodrome_name="Jalingo")
    assert "Jalingo TWR" in out and "jalingotower@nama.gov.ng" in out


@pytest.mark.parametrize("name", ["Bida", "Bebi", "Eket"])
def test_a_place_with_no_unit_says_so_and_borrows_nothing(name):
    out = _ask(aerodrome_name=name)
    assert "lists no ATS unit at" in out and "+234" not in out


@pytest.mark.parametrize("kw", [dict(intent="national_lookup", filter_part="GEN"),
                                dict(intent="aerodrome_fact", filter_part="AD")])
def test_no_place_named_gets_the_responsible_service(kw):
    """3 Dec: 'Director of Air Traffic Services phone number' came back
    aerodrome_fact with no name, and got no reply."""
    out = _ask(**kw)
    assert "Director of Air Traffic Services" in out
    assert "TEL: +234 802 331 8315, +234 703 922 4842" in out


def test_a_contact_filed_as_national_or_enroute_keeps_its_place():
    assert "Lagos TWR" in _ask(intent="national_lookup", filter_part="GEN",
                               aerodrome_name="Lagos")
    assert "Kano ACC" in _ask(intent="airspace_lookup", filter_part="ENR",
                              aerodrome_name="Kano ACC")


def test_a_place_that_cannot_be_found_is_left_to_the_normal_flow():
    assert _ask(aerodrome_name="Heathrow") is None


def test_as_printed_address_is_kept_and_explained():
    out = _ask(aerodrome_name="Kano")
    assert "Postal address: As ACC (the same as Kano ACC)" in out


def test_the_model_field_exists_and_is_required():
    import agent
    assert "ats_contact" in AIPQueryExtraction.model_fields
    assert "ats_contact" in agent._REQUIRED_FIELDS
    desc = AIPQueryExtraction.model_fields["ats_contact"].description
    assert "'Kano tower frequency' is false" in desc and "AD 2.2" in desc


def test_main_answers_a_contact_before_any_ad_route():
    import inspect
    import main
    src = inspect.getsource(main.process)
    i = src.index('if getattr(ex, "ats_contact", False):')
    assert i < src.index("An aerodrome's OWN airspace")
    assert i < src.index('rec["path"] = "unresolved"')
    assert "send_info(ats_text)" in src[i:i + 300]


def test_the_printed_unit_name_port_harcourt_military_is_dnpm():
    """GEN 3.3.6 prints 'Port Harcourt Military TWR'; that name must reach
    DNPM, not civil DNPO (whose units have no military tower)."""
    r = resolver.resolve(AIPQueryExtraction(intent="aerodrome_fact", filter_part="AD",
                                            aerodrome_name="Port Harcourt Military"))
    assert r.icao is None and r.unpublished == "DNPM"
    assert "Port Harcourt Military TWR" in _ask(aerodrome_name="Port Harcourt Military")
