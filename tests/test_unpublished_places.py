"""Car 5: an unpublished place is never answered as the published aerodrome
in the same city.

"What is the tower frequency at Port Harcourt NAF Base?" (gold G-SCOPE-003)
was answered with the civil Port Harcourt (DNPO) frequencies, because the
alias "port harcourt" matched first. Kaduna Military (DNKA) and Old Bauchi
(DNBC) had the same fault. No network.
"""
import os

os.environ.setdefault("OPENAI_API_KEY", "test")
os.environ.setdefault("SUPABASE_URL", "https://test.supabase.co")
os.environ.setdefault("SUPABASE_KEY", "test")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test")

import re  # noqa: E402

import pytest  # noqa: E402

import agent  # noqa: E402
import resolver  # noqa: E402
from schemas import AIPQueryExtraction  # noqa: E402


@pytest.fixture(autouse=True)
def _full_index():
    resolver.load_index(force=True)      # other tests seed a small index
    yield
    resolver.load_index(force=True)


def _ex(**kw):
    base = dict(intent="frequency_retrieval", filter_part="AD")
    base.update(kw)
    return AIPQueryExtraction(**base)


UNPUBLISHED = [
    ("Port Harcourt NAF Base", "DNPM"),
    ("NAF Base Port Harcourt", "DNPM"),
    ("NAF base in Port Harcourt", "DNPM"),
    ("Port Harcourt Air Force Base", "DNPM"),
    ("Kaduna Military", "DNKM"),
    ("Kaduna NAF base", "DNKM"),
    ("Old Bauchi", "DNBA"),
    ("Bauchi old airstrip", "DNBA"),
]

PUBLISHED = [
    ("Port Harcourt", "DNPO"), ("PH", "DNPO"), ("Obafemi Awolowo", "DNPO"),
    ("Port Harcourt Shell", "DNPS"), ("PHSIA", "DNPS"),
    ("Kaduna", "DNKA"), ("Bauchi", "DNBC"), ("Tafawa Balewa", "DNBC"),
]


@pytest.mark.parametrize("name,code", UNPUBLISHED)
def test_unpublished_place_is_refused_by_its_own_code(name, code):
    assert resolver.match_name(name) == set(), name
    r = resolver.resolve(_ex(aerodrome_name=name))
    assert r.icao is None and r.unresolved and code in (r.reason or ""), (name, r.reason)


@pytest.mark.parametrize("name,code", PUBLISHED)
def test_published_aerodrome_in_the_same_city_still_resolves(name, code):
    assert resolver.match_name(name) == {code}
    assert resolver.resolve(_ex(aerodrome_name=name)).icao == code


def test_every_collision_with_a_published_alias_is_covered():
    """An unpublished aerodrome whose own name contains a published alias must
    be in UNPUBLISHED_NAMES, or it is answered as that aerodrome. Lagos RCC/FIC
    is a rescue/flight information centre, not an aerodrome."""
    not_aerodromes = {"DNLL"}
    for code, loc in resolver.OUT_OF_SCOPE_ICAO.items():
        if code in not_aerodromes:
            continue
        for name in {loc, re.sub(r"\(.*?\)", " ", loc), re.sub(r".*\((.*)\).*", r"\1", loc)}:
            hits = resolver.match_name(name)
            # "Bauchi" alone is the published Bauchi; the note "(Old Bauchi)"
            # is the unpublished one.
            if hits and resolver._normalize(name) not in {
                    a for a, _ in resolver._ALIASES}:
                pytest.fail(f"{code} '{name}' resolves to {hits}")


def test_misspelt_port_harcourt_is_still_not_the_naf_base():
    r = resolver.resolve(_ex(aerodrome_name="Port Harcuort"))
    assert "DNPM" not in (r.reason or "")


def test_agent_rescues_do_not_adopt_the_civil_airport_for_the_naf_base():
    raw = "What is the tower frequency at Port Harcourt NAF Base?"
    ex = agent._backstop(_ex(aerodrome_name="Port Harcourt NAF Base"), raw)
    assert ex.icao_code != "DNPO"
    assert "DNPM" in (resolver.resolve(ex).reason or "")


def test_model_is_told_the_three_namesakes_by_name_only():
    """The model wrote "Port Harcourt" for "NAF Base Port Harcourt elevation"
    (check_places 20/23, 1 Dec). The prompt names the three places, with no
    code to copy, and each name as written there is refused by the resolver."""
    roster = agent._SYSTEM.split("THE 40 AERODROMES THIS AIP PUBLISHES")[1].split("ICAO: only set")[0]
    assert set(resolver.UNPUBLISHED_LABELS) == set(resolver.UNPUBLISHED_NAMES)
    for code, label in resolver.UNPUBLISHED_LABELS.items():
        assert label in roster, label
        assert code not in roster
        assert resolver.unpublished_named(label) == code
        r = resolver.resolve(_ex(aerodrome_name=label))
        assert r.icao is None and code in (r.reason or "")
    assert "never the city alone" in roster
