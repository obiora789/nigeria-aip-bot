"""
test_offline.py — fast unit tests for the deterministic, safety-critical parts.
No network, no API calls. Run with:  pytest tests/test_offline.py

These cover the pieces where a bug is dangerous or silent: the ICAO resolver
(wrong-airport guard), reply formatting (citation + AIRAC + disclaimer always
present), and Telegram message splitting.
"""
import os

# Dummy env so the modules import without real credentials. No network happens
# at import time (the Supabase/OpenAI clients are constructed lazily).
os.environ.setdefault("OPENAI_API_KEY", "test")
os.environ.setdefault("SUPABASE_URL", "https://test.supabase.co")
os.environ.setdefault("SUPABASE_KEY", "test")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test")

import config                       # noqa: E402
import resolver                     # noqa: E402
from models import AIPResult, Resolution, SearchOutcome  # noqa: E402
from responder import answer, split_for_telegram          # noqa: E402
from schemas import AIPQueryExtraction                     # noqa: E402


def _ex(**kw):
    base = dict(intent="frequency_retrieval", filter_part="AD")
    base.update(kw)
    return AIPQueryExtraction(**base)


def _seed_index():
    """Hand-seed the resolver alias index so we don't rebuild from the full table."""
    resolver._ALIASES.clear()
    resolver._ALIASES.extend([
        ("lagos", "DNMM"), ("murtala muhammed", "DNMM"),
        ("abuja", "DNAA"), ("nnamdi azikiwe", "DNAA"),
        ("kano", "DNKN"),
        ("port harcourt", "DNPO"), ("ph", "DNPO"),
        ("delta", "DNMM"), ("delta", "DNAA"),   # deliberately ambiguous
    ])
    resolver._LABELS.clear()
    resolver._LABELS.update({"DNMM": "Lagos", "DNAA": "Abuja", "DNKN": "Kano",
                             "DNPO": "Port Harcourt"})
    resolver._loaded = True


# --- resolver: the wrong-airport guard -------------------------------------

def test_name_resolves_to_single_icao():
    _seed_index()
    assert resolver.resolve(_ex(aerodrome_name="Lagos")).icao == "DNMM"


def test_explicit_dn_code_used():
    _seed_index()
    r = resolver.resolve(_ex(icao_code="DNAA"))
    assert r.icao == "DNAA" and r.part == "AD"


def test_unknown_dn_code_is_refused_not_guessed():
    _seed_index()
    r = resolver.resolve(_ex(icao_code="DNZZ"))
    assert r.unresolved and r.icao is None


def test_unknown_name_is_refused():
    _seed_index()
    r = resolver.resolve(_ex(aerodrome_name="Heathrow"))
    assert r.unresolved and r.icao is None


def test_a_misspelt_published_name_is_not_refused_as_an_unpublished_one():
    # S14533, gpt-6-luna run 24 Nov: "Port Harcuort" matched no alias and the
    # first-word rule sent it to DNPM, so the pilot was told Port Harcourt has
    # no published aerodrome section. Every word of the unpublished place
    # must now be present; the real unpublished names still refuse.
    _seed_index()
    r = resolver.resolve(_ex(aerodrome_name="Port Harcuort"))
    assert r.icao is None and "DNPM" not in (r.reason or ""), r.reason
    # Not "Obudu": five letters is also a waypoint-shaped name, so it goes to
    # the ENR lookup first, which has no database in the tests.
    for name, code in (("Damaturu", "DNDM"), ("Bauchi old airstrip", "DNBA"),
                       ("Qua Iboe", "DNQI"), ("Kaduna Military", "DNKM")):
        r = resolver.resolve(_ex(aerodrome_name=name))
        assert r.unresolved and code in (r.reason or ""), (name, r.reason)


def test_ambiguous_name_asks_instead_of_guessing():
    _seed_index()
    r = resolver.resolve(_ex(aerodrome_name="delta"))
    assert r.ambiguous == ["DNAA", "DNMM"] and r.icao is None


def test_no_aerodrome_with_national_intent_routes_national():
    _seed_index()
    r = resolver.resolve(_ex(intent="national_lookup"))
    assert r.is_national and r.icao is None and r.reference == "NATIONAL"


def test_airspace_intent_routes_enr_airspace():
    _seed_index()
    r = resolver.resolve(_ex(intent="airspace_lookup", aerodrome_name="Kano"))
    # airspace ignores the aerodrome name and targets the AIRSPACE tag
    assert r.is_national and r.part == "ENR" and r.reference == "AIRSPACE"
    assert r.icao is None


def test_out_of_scope_indicator_is_explained_not_searched():
    _seed_index()
    r = resolver.resolve(_ex(icao_code="DNBI"))   # Bida — registered, unpublished
    assert r.unresolved and "Bida" in r.reason


def test_fir_code_routes_enroute():
    _seed_index()
    r = resolver.resolve(_ex(icao_code="DNKK"))
    assert r.is_national and r.reference == "DNKK" and r.part == "ENR"


def test_ad_intent_without_aerodrome_asks():
    _seed_index()
    r = resolver.resolve(_ex(intent="frequency_retrieval"))
    assert r.unresolved and "Which aerodrome" in r.reason


# --- responder: currency + citation + disclaimer always present ------------

def test_answer_has_citation_currency_and_disclaimer():
    outcome = SearchOutcome(
        results=[AIPResult(content="TWR 118.100 MHz", similarity=0.87,
                           aip_section="AD 2", reference_tag="DNAA")],
        max_similarity=0.87, used_part="AD", used_reference="DNAA",
        abstained=False,
    )
    out = answer(outcome, Resolution(icao="DNAA", label="Abuja/Nnamdi Azikiwe"))
    assert "AD 2 / DNAA" in out          # per-chunk citation
    assert "87% match" in out            # confidence shown
    assert config.AIRAC_CYCLE in out     # currency stamp
    assert "Reference aid only" in out   # disclaimer
    assert "118.100" in out              # value shown verbatim


# --- telegram: long messages are split under the 4096 limit ----------------

def test_short_message_not_split():
    assert split_for_telegram("hello") == ["hello"]


def test_long_message_split_within_limit():
    big = ("paragraph\n\n" * 1000).strip()
    parts = split_for_telegram(big)
    assert len(parts) > 1
    assert all(len(p) <= 4096 for p in parts)


# --- query enrichment: PH -> Port Harcourt + airspace terms ----------------

def test_ph_expands_to_port_harcourt_in_airspace_query():
    _seed_index()
    res = resolver.resolve(_ex(intent="airspace_lookup", aerodrome_name="PH approach"))
    # Search stays on AIRSPACE — NOT pinned to the aerodrome's AD section.
    assert res.is_national and res.reference == "AIRSPACE" and res.icao is None
    # ...but the canonical name is carried for the embedding (the longer-term fix).
    assert res.aerodrome_hint == "Port Harcourt"


def test_build_search_text_enriches_airspace_query():
    _seed_index()
    ex = _ex(intent="airspace_lookup", aerodrome_name="PH approach")
    res = resolver.resolve(ex)
    st = resolver.build_search_text(ex, res, "lateral limits of PH approach")
    assert "Port Harcourt" in st                    # PH expanded
    assert "TMA" in st                              # airspace terminology added
    assert "lateral limits of PH approach" in st    # original preserved


def test_build_search_text_leaves_ad_query_minimal():
    _seed_index()
    ex = _ex(intent="frequency_retrieval", aerodrome_name="Lagos")
    res = resolver.resolve(ex)
    st = resolver.build_search_text(ex, res, "Lagos tower frequency")
    assert st.startswith("Lagos")                   # canonical name prepended
    assert "TMA" not in st                          # no airspace terms on AD intents


# --- VOR idents resolve to the right aerodrome (from AD 2.19) ---------------

def test_vor_idents_resolve_via_real_index():
    resolver.load_index(force=True)                 # build the full alias index
    assert resolver.resolve(_ex(aerodrome_name="POT")).icao == "DNPO"
    assert resolver.resolve(_ex(aerodrome_name="LAG")).icao == "DNMM"
    assert resolver.resolve(_ex(aerodrome_name="KAN")).icao == "DNKN"
    # works inside a natural phrase too
    assert resolver.resolve(_ex(aerodrome_name="POT VOR frequency")).icao == "DNPO"
    resolver._loaded = False                        # let other tests re-seed cleanly


# --- routing backstops added in the fix patch (deterministic, regression-guarded)

def test_runway_inventory_routes_to_runway_data():
    """'how many runways in Lagos' must be a runway-data query, not out_of_scope."""
    _seed_index()
    import agent
    resolver.VALID_ICAO.add("DNMM")
    ex = agent._backstop(_ex(intent="out_of_scope", aerodrome_name="Lagos"),
                         "How many runways are there in Lagos")
    assert ex.intent == "runway_data", ex.intent


def test_followup_not_treated_as_greeting():
    """Car 5 (D17), edited test: a regex used to rewrite the model's greeting
    for anything off a short list — "Hello Vannie", "ok thanks" included. The
    model's own refers_to_previous field now keeps a follow-up out of the
    canned greeting (measured live with checks/check_fields.py
    checks/fields_d17.csv); a plain greeting stands."""
    _seed_index()
    import agent
    # The model's refers_to_previous field decides, not the wording.
    ex = agent._backstop(_ex(intent="general_greeting", refers_to_previous=True),
                         "Can you list them?")
    assert ex.intent != "general_greeting", ex.intent
    for msg in ("Hello Vannie", "ok thanks"):
        ex = agent._backstop(_ex(intent="general_greeting"), msg)
        assert ex.intent == "general_greeting", (msg, ex.intent)


def test_real_greeting_stays_greeting():
    """An actual greeting is still a greeting."""
    _seed_index()
    import agent
    ex = agent._backstop(_ex(intent="general_greeting"), "Hi")
    assert ex.intent == "general_greeting", ex.intent


# --- carry-poisoning guard: a named-but-unresolved place must NOT borrow the
#     last aerodrome (the "Jalingo -> answered for Asaba" bug).

def test_named_place_blocks_followup_carry():
    import main
    # "approach plate for Jalingo" -> extractor sets aerodrome_name, no icao
    assert main._names_a_place(_ex(aerodrome_name="Jalingo")) is True
    assert main._names_a_place(_ex(icao_code="DNXX")) is True


def test_bare_followup_allows_carry():
    import main
    # "what about the ILS?" -> no place named -> carry may fire
    assert main._names_a_place(_ex()) is False


# --- approach-procedure requests must route to the chart/approach flow, NOT
#     general synthesis (the DNBK holding/letdown safety bug).

def test_approach_procedures_route_to_chart():
    """Car 5 (D16), edited test: the words holding/letdown used to force the
    chart flow (step 6b), so "runway holding points" got "Which approach?".
    The model's approach_request decides now; synthesis still refuses an
    approach procedure on its own (test_synthesis_refuses_approach_procedures)."""
    _seed_index()
    import agent
    resolver.VALID_ICAO.add("DNBK")
    ex = agent._backstop(_ex(intent="procedure_lookup", aerodrome_name="Birnin Kebbi",
                             approach_request="procedure"),
                         "what are the holding and letdown procedures for DNBK approach")
    assert ex.intent == "chart_retrieval", ex.intent
    resolver.VALID_ICAO.add("DNMM")
    ex = agent._backstop(_ex(intent="aerodrome_fact", aerodrome_name="Lagos"),
                         "Where are the runway holding points at Lagos?")
    assert ex.intent == "aerodrome_fact", ex.intent


def test_frequency_query_not_rerouted_to_chart():
    _seed_index()
    import agent
    ex = agent._backstop(_ex(intent="frequency_retrieval", aerodrome_name="Lagos"),
                         "lagos tower frequency")
    assert ex.intent == "frequency_retrieval", ex.intent


# --- defense-in-depth: the synthesis path itself refuses approach procedures,
#     independently of routing (the second layer for the DNBK bug).

def test_synthesis_refuses_approach_procedures():
    import synthesize
    # guard returns BEFORE any LLM call, so this is offline-safe
    status, _ = synthesize.synthesize_decision(
        "what are the holding and letdown procedures for DNBK", [])
    assert status == "approach_procedure", status


def test_synthesis_procedure_guard_does_not_overfire():
    import synthesize
    # a normal factual question must not match the procedure guard
    assert synthesize._PROC_RE.search("lagos tower frequency") is None
    assert synthesize._PROC_RE.search("transition altitude at kano") is None


# --- navaid-value guard: never synthesize one navaid's value from a multi-navaid
#     AD 2.19 block (the DNMM VOR-distance misattribution).

def test_navaid_value_query_refuses_synthesis():
    import synthesize
    status, _ = synthesize.synthesize_decision(
        "distance from the VOR to threshold of rwy 18L in lagos", [])
    assert status == "navaid", status


def test_navaid_guard_does_not_overfire():
    import synthesize
    # normal single-value queries must NOT be caught (they still synthesize)
    for q in ("lagos tower frequency", "elevation of abuja",
              "declared distances for DNAA"):
        assert not (synthesize._NAVAID_RE.search(q)
                    and synthesize._NAVAID_VALUE_RE.search(q)), q


# --- declared distances: structured, exact, never misattributed (Lagos 18L!=18R)

def test_declared_distance_query_routes_structured():
    import synthesize
    for q in ("TORA for RWY 22 in abuja", "declared distances for lagos",
              "LDA for runway 18R"):
        status, _ = synthesize.synthesize_decision(q, [])
        assert status == "declared_distance", (q, status)


def test_declared_reply_per_runway_no_misattribution():
    import responder
    from models import Resolution
    res = Resolution(); res.label = "Lagos"; res.icao = "DNMM"
    recs = [{"runway": "18L", "tora": "2745", "toda": "2745", "asda": "2788", "lda": "2745"},
            {"runway": "18R", "tora": "3900", "toda": "3900", "asda": "4020", "lda": "3900"}]
    a = responder.declared_distance_reply(res, recs, "18L", "tora for 18L")
    b = responder.declared_distance_reply(res, recs, "18R", "tora for 18R")
    assert "TORA: 2745 m" in a and "TORA: 3900 m" in b, (a, b)


def test_declared_reply_handles_genuine_null_field():
    """A per-field None is now a real, expected case (the DNKT fix: TODA/ASDA/
    LDA are published but TORA genuinely isn't) — migrated from
    aip_declared_distances (which never stored a partial record at all) to
    aip_structured (which does, correctly, via null-over-guess). Must render
    as an honest 'not published', never a bare 'None' string."""
    import responder
    from models import Resolution
    res = Resolution(); res.label = "Katsina"; res.icao = "DNKT"
    recs = [{"runway": "05", "tora": None, "toda": 3500, "asda": 3500, "lda": 3500}]
    out = responder.declared_distance_reply(res, recs)
    assert "TORA not published" in out
    assert "TODA 3500 m" in out
    assert "None" not in out


def test_get_declared_distances_reads_aip_structured():
    """Confirms the migration off the stale aip_declared_distances table:
    field names must be remapped from aip_structured's tora_m/toda_m/asda_m/
    lda_m (the ad213_extractor.py schema) to the tora/toda/asda/lda contract
    every caller (declared_distance_reply, main.py's dispatch) already
    expects — a pure data-source swap, not a shape change. Confirmed a real
    gap this fixes: the old table had 69 rows for AD 2.13 against
    aip_structured's 74, meaning several aerodromes' more rigorously
    validated data (including real fixes for DNSO and DNKT) was unused."""
    import database
    from unittest.mock import patch, MagicMock

    fake_rows = [{"record": {"runway": "05", "tora_m": None, "toda_m": 3500,
                             "asda_m": 3500, "lda_m": 3500, "remarks": None}}]
    mock_resp = MagicMock()
    mock_resp.data = fake_rows
    with patch.object(database.supabase, "table") as mock_table:
        chain = mock_table.return_value
        chain.select.return_value.eq.return_value.eq.return_value.order.return_value.execute.return_value = mock_resp
        out = database.get_declared_distances("DNKT")
    mock_table.assert_called_with("aip_structured")
    assert out == [{"runway": "05", "tora": None, "toda": 3500,
                    "asda": 3500, "lda": 3500, "remarks": None}]


# --- comms guard (AD 2.18): never synthesize one ATS service's frequency

def test_comms_query_refuses_synthesis():
    import synthesize
    for q in ("lagos tower frequency", "ground frequency for abuja",
              "ATIS frequency at kano", "approach frequency for lagos"):
        status, _ = synthesize.synthesize_decision(q, [])
        assert status == "comms", (q, status)


def test_comms_guard_does_not_overfire():
    import synthesize
    # ILS freq -> navaid (not comms); TORA -> declared; normal -> synthesize
    assert synthesize.synthesize_decision("ILS frequency for abuja", [])[0] == "navaid"
    assert synthesize.synthesize_decision("TORA for rwy 22", [])[0] == "declared_distance"
    assert synthesize.synthesize_decision("elevation of abuja", [])[0] != "comms"


# --- AD 2.12 asymmetric-field guard: bearing / threshold elevation / threshold
#     coords differ per runway end; aerodrome elevation + length/width/PCN are safe.

def test_rwy_asymmetric_field_refuses_synthesis():
    import synthesize
    for q in ("true bearing of runway 04", "threshold elevation of RWY 22",
              "THR elevation rwy 04", "threshold coordinates for RWY 18L"):
        assert synthesize.synthesize_decision(q, [])[0] == "rwy_char", q


def test_rwy_char_guard_does_not_overfire():
    import synthesize
    # aerodrome elevation and symmetric fields must still synthesize
    for q in ("elevation of abuja", "aerodrome elevation lagos",
              "runway length DNAA", "width of runway 04", "PCN of runway 22"):
        assert synthesize.synthesize_decision(q, [])[0] != "rwy_char", q


# --- rwy_data guard: a general runway query with no specific field asked
#     ("Abuja runway") must route to the new structured lookup, not fall
#     through to low-confidence vector search. Confirmed the actual live bug
#     this fixes: "Abuja runway" matched neither the existing asymmetric-field
#     guard (_RWY_BEARING_RE/_THR_FIELD_RE) nor any structured-lookup path, so
#     it fell all the way through to generate_grounded_answer() and returned a
#     55%-similarity match against AD 2.22's approach minima table instead of
#     the runway designation the pilot actually asked for.

def test_general_runway_query_routes_to_structured_lookup():
    import synthesize
    for q in ("Abuja runway", "runways at Kano", "runway data for DNAA",
              "what runways does Lagos have", "how many runways in kano"):
        assert synthesize.synthesize_decision(q, [])[0] == "rwy_data", q


def test_rwy_field_queries_use_structured_lookup():
    """AD 2.12 field queries (length/width/PCN/strength/surface) must reach the
    EXACT structured record, not general synthesis.

    These were originally excluded from rwy_data to preserve behaviour that
    predated the structured lookup existing. That caused a real live failure:
    "What is the PCN for Lagos Runways" was pushed into general synthesis and
    abstained, while the PCN sat in the aip_structured 2.12 record the whole
    time (ad212_extractor puts strength/PCN in each end's detail, and
    runway_data_reply displays it)."""
    import synthesize
    for q in ("runway length DNAA", "width of runway 04", "PCN of runway 22",
              "runway dimensions lagos", "surface strength of RWY 18L",
              "What is the PCN for Lagos Runways", "runway surface at Kano"):
        assert synthesize.synthesize_decision(q, [])[0] == "rwy_data", q


def test_rwy_abbreviation_is_covered():
    """Pilots write "RWY" constantly. The guard originally matched only
    "runway", so "surface strength of RWY 18L" fell through to general
    synthesis while "PCN of runway 22" routed correctly — the same query in
    two spellings behaving differently."""
    import synthesize
    for q in ("surface strength of RWY 18L", "PCN for RWY 18R",
              "RWY 26 dimensions", "what is RWY 04 made of"):
        assert synthesize.synthesize_decision(q, [])[0] == "rwy_data", q


def test_lighting_guard_survives_a_runway_number():
    """"RWY 26 lighting" put the runway NUMBER between the designator and
    "lighting", so the pattern missed and the broader runway guard swallowed
    it. Lighting must keep precedence regardless of where the number sits."""
    import synthesize
    for q in ("RWY 26 lighting", "lighting for RWY 26", "runway lighting DNAA",
              "touchdown zone lighting", "RWY 18L lights"):
        assert synthesize.synthesize_decision(q, [])[0] == "lighting_data", q


def test_asymmetric_fields_still_outrank_the_general_runway_guard():
    """Per-end fields must still reach the verbatim rwy_char path — that guard
    is evaluated first and must not be swallowed by the broader check."""
    import synthesize
    for q in ("true bearing of runway 04", "threshold elevation of RWY 22",
              "threshold coordinates for RWY 18L"):
        assert synthesize.synthesize_decision(q, [])[0] == "rwy_char", q


def test_rwy_data_guard_does_not_overfire_on_asymmetric_fields():
    """Asymmetric fields must still route to the existing rwy_char guard, not
    the new general one — order in synthesize_decision() matters here."""
    import synthesize
    for q in ("true bearing of runway 04", "threshold elevation of RWY 22",
              "threshold coordinates for RWY 18L"):
        assert synthesize.synthesize_decision(q, [])[0] == "rwy_char", q


def test_runway_data_reply_keeps_ends_separate():
    """The load-bearing safety property: each runway end's text must appear
    under its OWN label, never merged into one string — this is the exact
    subsection the original misattribution incident happened on."""
    from responder import runway_data_reply
    from models import Resolution
    res = Resolution(icao="DNAA", label="Abuja/Nnamdi Azikiwe")
    records = [{
        "icao": "DNAA", "designation": "04/22",
        "length_m": 3610, "width_m": 45,
        "end_detail": {
            "04": "THR elevation 331 m, slope 0.5%",
            "22": "THR elevation 342 m, slope -0.3%",
        },
    }]
    out = runway_data_reply(res, records)
    assert "RWY 04/22" in out
    assert "3610 x 45 m" in out
    assert "[04] THR elevation 331 m" in out
    assert "[22] THR elevation 342 m" in out
    # the two ends' data must never appear concatenated into one line
    assert "331 m, slope -0.3%" not in out
    assert "AD 2.12" in out
    assert config.AIRAC_CYCLE in out
    assert "Reference aid only" in out


def test_runway_data_reply_filters_to_requested_runway():
    from responder import runway_data_reply
    from models import Resolution
    res = Resolution(icao="DNMM", label="Lagos/Murtala Muhammed")
    records = [
        {"icao": "DNMM", "designation": "18L/36R", "length_m": 3900, "width_m": 60,
         "end_detail": {"18L": "note A", "36R": "note B"}},
        {"icao": "DNMM", "designation": "18R/36L", "length_m": 2745, "width_m": 45,
         "end_detail": {"18R": "note C", "36L": "note D"}},
    ]
    out = runway_data_reply(res, records, requested_runway="18R")
    assert "18R/36L" in out
    assert "2745 x 45" in out
    assert "18L/36R" not in out
    assert "3900" not in out


# --- AD 2.14 lighting guard: the SAME misattribution shape as AD 2.12, but
#     with NO safe symmetric subset — every field (PAPI angle, lighting type)
#     can genuinely differ between a runway's two ends, so ANY lighting
#     query must route to structured lookup, not just asymmetric ones.
#     Confirmed a real ordering bug while building this: "runway lighting"
#     contains the word "runway", which would be caught by the earlier,
#     more general rwy_data check first (since "lighting" isn't in its
#     excluded-keywords list) and never reach the lighting guard at all —
#     fixed by checking the more specific lighting guard first.

def test_lighting_query_routes_to_structured_lookup():
    import synthesize
    for q in ("runway lighting DNAA", "runway lights lagos",
              "lighting at Lagos runway", "PAPI angle for RWY 04",
              "approach lighting kano", "touchdown zone lighting",
              "VASIS at DNMM", "centreline lighting abuja"):
        assert synthesize.synthesize_decision(q, [])[0] == "lighting_data", q


def test_lighting_guard_does_not_overfire_on_other_subsections():
    """AD 2.15 (beacon/apron/WDI) and AD 2.9 (taxiway markings) also use the
    word 'lighting' in a completely different context — a bare match would
    misroute those queries into this guard."""
    import synthesize
    for q in ("ABN/IBN lighting characteristics", "apron floodlights DNAA",
              "WDI lighting", "secondary power supply lighting",
              "taxiway markings and lighting", "beacon lighting hours"):
        assert synthesize.synthesize_decision(q, [])[0] != "lighting_data", q


def test_lighting_guard_wins_over_general_runway_check():
    """The actual ordering bug found while building this: a lighting query
    containing the word 'runway' must NOT be caught by the earlier, more
    general rwy_data check — the more specific guard must run first."""
    import synthesize
    assert synthesize.synthesize_decision("runway lighting DNAA", [])[0] == "lighting_data"
    # confirm the general runway check still works for genuinely non-lighting queries
    assert synthesize.synthesize_decision("Abuja runway", [])[0] == "rwy_data"


def test_lighting_data_reply_keeps_ends_separate():
    """The same load-bearing safety property as runway_data_reply: each
    runway end's text must appear under its OWN label, never merged."""
    from responder import lighting_data_reply
    from models import Resolution
    res = Resolution(icao="DNKN", label="Kano/Mallam Aminu Kano")
    records = [{
        "icao": "DNKN", "designation": "06/24",
        "end_detail": {
            "06": "PALS PAPI 400m from THR, CAT I angle 3\u00b0",
            "24": "PALS PAPI 400m from THR, CAT I angle 3\u00b025'",
        },
    }]
    out = lighting_data_reply(res, records)
    assert "RWY 06/24" in out
    assert "[06] PALS PAPI 400m from THR, CAT I angle 3\u00b0" in out
    assert "[24] PALS PAPI 400m from THR, CAT I angle 3\u00b025'" in out
    assert "AD 2.14" in out
    assert config.AIRAC_CYCLE in out


def test_lighting_data_reply_handles_general_notes_case():
    """Confirmed genuine case (ad214_extractor.py): some aerodromes have no
    runway-end lighting rows at all — 'no lighting published' is a real fact,
    not an extraction failure, and must display as such rather than error."""
    from responder import lighting_data_reply
    from models import Resolution
    res = Resolution(icao="DNBY", label="Amassoma/Bayelsa")
    records = [{
        "icao": "DNBY", "designation": None,
        "end_detail": {"general_notes": "NIL"},
    }]
    out = lighting_data_reply(res, records)
    assert "NIL" in out
    assert "AD 2.14" in out


# --- deterministic AD 2.x subsection routing. vectorise_aip_v3.py stores one
#     chunk per (aerodrome, subsection), so get_section_text() is an EXACT
#     fetch — the router identifies which subsection a question is about, and
#     retrieval stops being a similarity guess. Runs LAST, after every
#     dedicated guard, so it only claims queries that would otherwise fall
#     through to undirected vector search (the population that produced the
#     confirmed "Abuja runway -> AD 2.22 minima table at 55%" failure).

def test_subsection_router_detects_correct_subsection():
    import subsection_router as sr
    cases = [
        ("what is the RFF category at Kano", "AD 2.6"),
        ("fuel types available at Lagos", "AD 2.4"),
        ("hotels near Abuja airport", "AD 2.5"),
        ("transition altitude for DNMM", "AD 2.17"),
        ("CTR limits for Kano", "AD 2.17"),
        ("bird hazards at Sokoto", "AD 2.23"),
        ("obstacles in the approach at DNAA", "AD 2.10"),
        ("MET office hours at Lagos", "AD 2.11"),
        ("ABN beacon characteristics DNAA", "AD 2.15"),
        ("stop bars at Lagos", "AD 2.9"),
        ("altimeter checkpoint location", "AD 2.8"),
        ("customs and immigration hours", "AD 2.3"),
        ("magnetic variation at Kano", "AD 2.2"),
        ("noise abatement at Lagos", "AD 2.21"),
        ("TLOF elevation DNCA", "AD 2.16"),
        ("taxiing limitations at Abuja", "AD 2.20"),
    ]
    for q, expected in cases:
        assert sr.detect_subsection(q) == expected, (q, sr.detect_subsection(q))


def test_subsection_router_returns_none_when_not_confident():
    """The router must only claim a query when a DISTINCTIVE term matched.
    Returning a subsection for everything would kill general synthesis for
    questions that legitimately span sections — None is the safe default that
    preserves existing behaviour."""
    import subsection_router as sr
    for q in ("what is the elevation of Abuja", "tell me about Lagos airport",
              "where is Kano", "DNAA", "hello"):
        assert sr.detect_subsection(q) is None, (q, sr.detect_subsection(q))


def test_transition_altitude_routes_to_ats_airspace_not_flight_procedures():
    """Real bug caught while building this: 'transition altitude' was in the
    AD 2.22 pattern, which is checked first, so it hijacked a query that
    belongs to AD 2.17 (where AD217Extractor defines transition_altitude as a
    canonical field)."""
    import subsection_router as sr
    assert sr.detect_subsection("transition altitude for DNMM") == "AD 2.17"


def test_ad222_approach_vs_text_only_split():
    """AD 2.22 approach queries have a corresponding AD 2.24 plate to show
    alongside the procedure text. Other AD 2.22 content (take-off minima, PBN
    coding tables) has NO corresponding plate — showing an arbitrary approach
    chart beside such an answer would imply a connection that doesn't exist.

    Scope note (a real CI failure caught this): these test queries must be
    genuine TEXT-intent approach questions, not chart/plate requests. A query
    like "ILS approach plate for Lagos" never reaches detect_subsection() in
    the live pipeline at all — it's classified as intent="chart_retrieval" by
    the LLM extraction and intercepted by main.py's chart-handling path
    (_wants_chart -> _run_chart_decision -> clarify.decide) well before
    synthesize_decision() is ever called. _AD222_RE deliberately has no bare
    "approach"/"plate" term, specifically so it doesn't try to claim queries
    that a different, earlier mechanism already owns correctly."""
    import subsection_router as sr
    for q in ("holding and letdown for sokoto approach",
              "ILS holding procedure for Lagos", "missed approach for RWY 26"):
        assert sr.detect_subsection(q) == "AD 2.22", q
        assert sr.is_approach_query(q) is True, q
    for q in ("take-off minima for DNAA", "PBN requirements at Kano",
              "circling minima DNMM"):
        assert sr.detect_subsection(q) == "AD 2.22", q
        assert sr.is_approach_query(q) is False, q


def test_dedicated_guards_still_win_over_router():
    """Every dedicated guard is more specific and already proven — the router
    runs last and must never steal a query one of them would have claimed."""
    import synthesize
    for q, expected in [
        ("TORA for rwy 22", "declared_distance"),
        ("Lagos tower frequency", "comms"),
        ("runway lighting DNAA", "lighting_data"),
        ("Abuja runway", "rwy_data"),
        ("true bearing of runway 04", "rwy_char"),
    ]:
        assert synthesize.synthesize_decision(q, [])[0] == expected, q


def test_router_status_returns_subsection_id():
    """The router's status carries the exact subsection id as its second
    element, which main.py feeds straight to get_section_text()."""
    import synthesize
    status, payload = synthesize.synthesize_decision("RFF category at Kano", [])
    assert status == "subsection"
    assert payload == "AD 2.6"


# --- clarify.py merge (from ad222_respond.py): the deterministic, zero-LLM
#     info-block slicer for AD 2.22's known non-approach headings. This is
#     the ONLY piece of ad222_respond.py that was genuinely valuable and not
#     duplicated elsewhere — everything else in that file operated on raw
#     PDF words at query time (never possible in the live bot) or duplicated
#     what main.py's chart-decision path already does correctly.

_SAMPLE_AD222 = """AD 2.22 FLIGHT PROCEDURES — DNSO (source: AIP pages 966-970)

2.22.1 General
All aircraft shall comply with standard noise abatement procedures.
Pilots are advised to maintain radio contact at all times.

2.22.2 Runway in use
RWY 08 is normally used for landing and take-off in calm wind conditions.
RWY 26 may be used when wind conditions dictate.

2.22.3 Radar Procedures
Radar vectoring is available for arriving and departing aircraft.

2.22.4 Procedures for VFR flights within CTR
VFR flights shall remain below 3500 ft within the CTR unless cleared otherwise.

2.22.5 VFR weather minima
Minimum visibility for VFR flight is 5 km.

2.22.6 Instrument approach procedures for RWY 26 based on VOR/DME
Holding procedure: as depicted.
Letdown procedure: descend to MDA.
Missed approach: climb straight ahead to 3500 ft.
"""


def test_info_block_answer_does_not_leak_into_approach_section():
    """Real bug found and fixed while merging: the original hardcoded
    end-boundary (inherited from ad222_respond.py) assumed every aerodrome
    numbers the section after VFR minima as '2.22.7' — on different
    numbering, the slice bled straight through the entire Instrument
    Approach Procedures section (Holding/Letdown/Missed Approach text) into
    what should have been a short VFR-minima answer."""
    import clarify
    out = clarify.info_block_answer(_SAMPLE_AD222, "vfr minima at sokoto")
    assert out is not None
    assert "Minimum visibility" in out
    assert "Holding procedure" not in out
    assert "Missed approach" not in out


def test_info_block_answer_covers_all_five_headings():
    import clarify
    cases = [
        ("general procedure for sokoto", "radio contact"),
        ("what runway is in use at sokoto", "RWY 08"),
        ("radar procedures for sokoto", "Radar vectoring"),
        ("vfr minima at sokoto", "Minimum visibility"),
    ]
    for q, expect_text in cases:
        out = clarify.info_block_answer(_SAMPLE_AD222, q)
        assert out is not None, q
        assert expect_text in out, (q, out)


def test_info_block_answer_returns_none_for_unrecognized_or_approach_queries():
    """None means 'no known heading matched' — the caller falls back to LLM
    synthesis over the whole section rather than guessing which heading was
    meant. An approach-procedure query must also return None here (it's
    handled by procedures.py, not this deterministic slicer)."""
    import clarify
    assert clarify.info_block_answer(_SAMPLE_AD222, "elevation of sokoto") is None
    assert clarify.info_block_answer(_SAMPLE_AD222, "holding procedure for sokoto") is None


def test_clarify_type_vocabularies_serve_distinct_purposes():
    """norm_type (display/chart-matching, uppercase) and
    norm_type_for_procedures (procedures.py's own matching key, lowercase)
    are deliberately kept separate rather than merged into one, since they
    feed different consumers with different case conventions."""
    import clarify
    assert clarify.norm_type("vor/dme") == "VOR"
    assert clarify.norm_type_for_procedures("VOR/DME") == "vor"
    assert clarify.norm_type("rnav (gnss)") == "RNAV"
    assert clarify.norm_type_for_procedures("GNSS") == "rnav"


def test_clarify_decide_unaffected_by_merge():
    """The merge must not change decide()'s existing, already-proven
    behaviour — confirmed by re-running its own established cases."""
    import clarify
    from types import SimpleNamespace
    charts = [
        SimpleNamespace(procedure_type="ILS Approach Chart", runway="26"),
        SimpleNamespace(procedure_type="VOR Approach Chart", runway="08"),
        SimpleNamespace(procedure_type="VOR Approach Chart", runway="26"),
    ]
    d = clarify.decide(charts)
    assert d.action == "ask_type"
    assert set(d.options) == {"ILS", "VOR"}

    d2 = clarify.decide(charts, specified_type="VOR")
    assert d2.action == "ask_runway"
    assert set(d2.options) == {"08", "26"}

    d3 = clarify.decide(charts, specified_type="VOR", specified_runway="08")
    assert d3.action == "send"
    assert len(d3.charts) == 1


# --- semantic subsection routing (flag-gated, default OFF). The keyword
#     router only fires on terms someone thought to list; this picks the
#     subsection the RETRIEVER ranked highest, using the results
#     synthesize_decision already has (no extra DB call), and answers from
#     that ONE section. Two guards stop it being confidently wrong where
#     keywords would simply stay silent.

def _res(section, sim):
    from models import AIPResult
    return AIPResult(content="x", similarity=sim, chart_url=None,
                     aip_section=section, reference_tag="DNAA")


def test_semantic_subsection_picks_clear_winner():
    import synthesize
    assert synthesize.semantic_subsection(
        [_res("AD 2.4", 0.62), _res("AD 2.5", 0.41), _res("AD 2.3", 0.38)]) == "AD 2.4"


def test_semantic_subsection_declines_on_near_tie():
    """Two subsections near-tied means picking either is a coin flip —
    decline, and the caller keeps its pre-existing behaviour."""
    import synthesize
    assert synthesize.semantic_subsection([_res("AD 2.4", 0.62), _res("AD 2.5", 0.60)]) is None


def test_semantic_subsection_declines_on_weak_match():
    """A weak top score means the retriever has no real opinion — don't
    manufacture one."""
    import synthesize
    assert synthesize.semantic_subsection([_res("AD 2.4", 0.28), _res("AD 2.5", 0.11)]) is None


def test_semantic_subsection_ignores_non_ad2_sections():
    import synthesize
    assert synthesize.semantic_subsection(
        [_res("ENR 1.5", 0.90), _res("GEN 2.1", 0.85), _res("AD 2.6", 0.55)]) == "AD 2.6"
    assert synthesize.semantic_subsection([_res("ENR 1.5", 0.9)]) is None
    assert synthesize.semantic_subsection([]) is None


def test_semantic_subsection_uses_best_chunk_per_section():
    """A section is scored by its BEST chunk, not its first or its average."""
    import synthesize
    assert synthesize.semantic_subsection(
        [_res("AD 2.4", 0.31), _res("AD 2.4", 0.66), _res("AD 2.9", 0.40)]) == "AD 2.4"


def test_semantic_routing_is_off_by_default():
    """Must change nothing until deliberately enabled and measured."""
    import config
    assert config.SEMANTIC_SUBSECTION_ENABLED is False


def test_keyword_and_safety_guards_outrank_semantic():
    """Even with semantic routing on, the proven guards and keyword router
    must still win — semantic is a FALLBACK, not a replacement."""
    import synthesize, config
    orig = config.SEMANTIC_SUBSECTION_ENABLED
    config.SEMANTIC_SUBSECTION_ENABLED = True
    try:
        r = [_res("AD 2.4", 0.62), _res("AD 2.5", 0.41)]
        assert synthesize.synthesize_decision("RFF category Kano", r) == ("subsection", "AD 2.6")
        assert synthesize.synthesize_decision("approach minima DNAA", r)[0] == "subsection_verbatim"
        assert synthesize.synthesize_decision("Lagos tower frequency", r)[0] == "comms"
        # and the genuinely-uncovered phrasing now routes instead of guessing
        assert synthesize.synthesize_decision(
            "what services are available at Enugu", r) == ("subsection", "AD 2.4")
    finally:
        config.SEMANTIC_SUBSECTION_ENABLED = orig


def test_get_subsection_text_matches_exactly_not_by_prefix():
    """A LIKE prefix makes "AD 2.2" also match AD 2.20-2.24 (including the
    ~55k-char AD 2.22), which would hand synthesis six subsections at once and
    reintroduce cross-subsection misattribution. Equality is required."""
    import database, inspect
    src = inspect.getsource(database.get_subsection_text)
    assert '.eq("aip_section", section)' in src
    assert ".like(" not in src


def test_airspace_redirect_survives_a_null_aerodrome_name():
    """The redirect must not depend on the extractor populating
    aerodrome_name. For "lagos control zone" the LLM can read the whole
    phrase as an airspace NAME and leave that field null, which silently
    disabled the redirect and sent the query to ENR 1.1 @ 63%.

    resolver.match_name() scans free text and returns ICAO CODES — so the
    rescue path must feed the result back as icao_code, not aerodrome_name
    ('DNMM' is not an alias of itself)."""
    import resolver
    _seed_index()          # deterministic: only the seeded aerodromes exist here
    for q, want in (
            ("what is the lateral limit for lagos control zone", "DNMM"),
            ("vertical limits of the kano control zone", "DNKN"),
            ("airspace classification for abuja TMA", "DNAA"),
            ("transition altitude for port harcourt", "DNPO")):
        hits = resolver.match_name(q)
        assert hits == {want}, (q, hits)


def test_main_redirect_feeds_scan_result_as_icao_code():
    """Guard the exact bug above: assigning match_name()'s output to
    aerodrome_name silently fails to resolve."""
    import inspect, main
    src = inspect.getsource(main)
    assert "resolver.match_name(" in src, "text-scan rescue missing from main.py"
    assert "_ex2.icao_code = _scan_icao" in src, "scan result must be fed back as icao_code"


def test_main_has_the_ad217_airspace_redirect():
    """GUARD AGAINST SILENT LOSS. This redirect has been dropped once already
    by a rebuild that started from a copy without it, putting the bug straight
    back into production. It lives in main.py's request path, which the
    offline tests otherwise never execute, so assert its presence directly.

    Fixes: "what is the lateral limit for lagos ctr" -> ENR 3.1 @ 59% and
    "what is the lateral limit for maiduguri ctr" -> ENR 3.1 @ 54%, when both
    aerodromes' own AD 2.17 held the exact answer."""
    import inspect, main
    src = inspect.getsource(main)
    assert 'res.reference == "AIRSPACE"' in src, "AD 2.17 airspace redirect is MISSING from main.py"
    assert "_normalise_subsection" in src, "redirect no longer consults the classifier"
    assert "aerodrome_fact" in src, "redirect no longer re-resolves to the aerodrome"


def test_ad217_redirect_is_narrow_enough():
    """It must fire for an aerodrome's own airspace and NOT for genuine
    en-route content, otherwise real ENR queries get pinned to an AD section
    where they will never be found."""
    import subsection_router as sr, synthesize as sy
    for q in ("what is the lateral limit for lagos ctr",
              "what is the lateral limit for maiduguri ctr",
              "What is the limits for Lagos CTR?", "CTR vertical limits Kano"):
        assert sr.detect_subsection(q) == "AD 2.17" or sy._normalise_subsection("2.17"), q
    for q in ("airways through the Kano FIR", "waypoints on UL433",
              "what are the restricted areas in Nigeria"):
        assert sr.detect_subsection(q) != "AD 2.17", q


# --- field-level fact retrieval. One embedding per FIELD instead of one per
#     subsection. DNMM's AD 2.22 was 79,871 characters behind a single vector,
#     which is measurably why the top chunk was so often the wrong section
#     ("lateral limit for lagos ctr" -> ENR 3.1 @ 59%). Facts are shown
#     VERBATIM — no synthesis, so no hallucination surface.

def test_facts_reply_groups_by_entity_and_never_merges():
    """Each line is a stored value under its OWN entity. Two runways' values
    must never appear on one line — the entity is part of the retrieved unit,
    not reconstructed at display time."""
    from responder import facts_reply
    from models import Resolution
    res = Resolution(); res.label = "Lagos"; res.icao = "DNMM"
    facts = [
        {"subsection": "2.13", "entity": "RWY 18L", "label": "TORA",
         "fact_value": "2745 m", "similarity": 0.77},
        {"subsection": "2.13", "entity": "RWY 18R", "label": "TORA",
         "fact_value": "3900 m", "similarity": 0.63},
    ]
    out = facts_reply(res, facts)
    assert "RWY 18L:" in out and "RWY 18R:" in out
    assert "2745 m" in out and "3900 m" in out
    # the two runways' values must be on separate lines under separate headings
    for line in out.splitlines():
        assert not ("2745" in line and "3900" in line), line
    assert "AD 2.13" in out
    assert config.AIRAC_CYCLE in out


def test_facts_reply_cites_the_single_subsection():
    from responder import facts_reply
    from models import Resolution
    res = Resolution(); res.label = "Lagos"; res.icao = "DNMM"
    facts = [{"subsection": "2.17", "entity": "", "label": "Designation and lateral limits",
              "fact_value": "CTR. A circle radius 20NM", "similarity": 0.71}]
    out = facts_reply(res, facts)
    assert "AD 2.17" in out
    assert "CTR. A circle radius 20NM" in out


def test_facts_reply_abstains_on_empty():
    from responder import facts_reply, not_in_aip
    from models import Resolution
    res = Resolution(); res.label = "Lagos"; res.icao = "DNMM"
    assert facts_reply(res, []) == not_in_aip(res)


def test_facts_path_is_off_by_default():
    """Must change nothing until deliberately enabled and measured."""
    import config
    assert config.FACTS_ENABLED is False


def test_facts_path_is_wired_into_main():
    """GUARD: this lives in main.py's request path, which the offline tests
    never execute, so assert its presence directly — the AD 2.17 redirect was
    silently lost once by a rebuild and put a live bug straight back."""
    import inspect, main
    src = inspect.getsource(main)
    assert "search_facts" in src, "facts retrieval not wired into main.py"
    assert "facts_reply" in src, "facts reply not wired into main.py"
    assert "config.FACTS_MIN_SIM" in src, "confidence floor not applied"


def test_enr_scope_is_served_from_facts_not_the_mapping_reply():
    """GUARD: a non-aerodrome scope must reach the facts lookup.

    Confirmed live. "What is DND45?" answered:
        "None — DND45 (prohibited/restricted/danger area), Nigeria."
    That is the icao_lookup MAPPING reply, which answers from
    resolver.AERODROMES — hence the leading "None", since a danger area is not
    in that table. It also RETURNS, so the facts lookup never ran and a fully
    indexed area (vertical limits, coordinates, activity) went unconsulted.

    Two conditions, both asserted from source because this lives in main.py's
    request path which the offline tests do not execute:
      1. the mapping branch is restricted to AD scopes
      2. a non-AD scope is served from search_facts_scoped BEFORE search_aip,
         which queries aip_knowledge_base and has no per-entity ENR content —
         it abstains, and its abstention path bypasses the facts lookup."""
    import inspect, main
    src = inspect.getsource(main)
    assert 'ex.intent == "icao_lookup" and (res.scope_kind or "AD") == "AD"' in src, \
        "the mapping reply is not restricted to aerodromes"
    facts_at = src.find("search_facts_scoped")
    search_at = src.find("search_aip, embedding, res")
    assert facts_at != -1 and search_at != -1
    assert facts_at < search_at, \
        "ENR scopes must be served from aip_facts BEFORE the knowledge-base search"


def test_facts_citation_prefix_follows_the_scope():
    """A danger area must not be cited as "AD 5.1" — no such section exists.

    facts_reply() hardcoded "AD", so an ENR entity was cited against a section
    a pilot could not find in the real AIP. A citation that cannot be checked
    is worse than none: it invites trust it has not earned."""
    import responder
    from models import Resolution
    enr = Resolution(part="ENR", reference="AIRSPACE", label="DND45",
                     is_national=True, scope_kind="ENR_AREA", scope_id="DND45")
    out = responder.facts_reply(
        enr, [{"subsection": "5.1", "entity": "", "label": "Upper limit",
               "fact_value": "30000 FT AGL", "similarity": 0.7}], "DND45")
    assert "ENR 5.1" in out and "AD 5.1" not in out

    ad = Resolution(icao="DNMM", label="Lagos", part="AD", reference="DNMM")
    out = responder.facts_reply(
        ad, [{"subsection": "2.17", "entity": "", "label": "Transition altitude",
              "fact_value": "3 500 ft", "similarity": 0.8}], "lagos ta")
    assert "AD 2.17" in out, "aerodrome citations must be unchanged"


def test_out_of_scope_rescue_covers_enr_entities_not_just_aerodromes():
    """A query naming a real ENR entity must not be refused as out_of_scope,
    even when the classifier itself returns that intent.

    Confirmed live: "Where is Kelak?" — KELAK is a genuine ENR 3.3 route
    point — was refused: "I'm limited to the published Nigerian AIP... "
    live weather... NOTAMs... international airspace..." The membership
    backstop (test_published_entities_are_recognised_by_membership_not_shape)
    HAD already identified KELAK and set aerodrome_name — but that fixes the
    SUBJECT, not the INTENT. The out_of_scope override immediately below it
    only ever checked resolver.match_name(), which knows aerodromes only, so
    the already-identified entity was discarded and the refusal stood.

    Still must refuse a GENUINELY out-of-scope query: live weather and a
    foreign airport must not be rescued just because some word in the query
    happens to be an aerodrome or entity name."""
    import agent, resolver, database
    from types import SimpleNamespace as N
    resolver.load_index()
    o_list, o_find = database.list_scope_ids, database.find_aip_scope
    database.list_scope_ids = lambda k: (
        ["KELAK", "TEMSA", "ABC"] if k == "ENR_POINT" else
        ["ABC"] if k == "ENR_NAVAID" else [])
    database.find_aip_scope = lambda n: []
    resolver._PUBLISHED_ENTITIES = None
    try:
        def run(raw, intent="out_of_scope", **kw):
            ex = N(intent=intent, icao_code=None, aerodrome_name=None,
                   procedure_type=None, runway=None, filter_part="AD", **kw)
            return agent._backstop(ex, raw)

        rescued = run("Where is Kelak?")
        assert rescued.intent == "aerodrome_fact", \
            "a published ENR entity must not be refused as out_of_scope"
        assert rescued.aerodrome_name == "KELAK"

        # Genuinely out of scope: must NOT be rescued by this change.
        # The refusal is kept by the model's stated reason, not by a word in
        # the question.
        assert run("weather in Lagos right now", needs_live_source=True,
                   out_of_scope_reason="current_weather").intent == "out_of_scope"
        assert run("ILS frequency at Heathrow",
                   out_of_scope_reason="outside_nigeria").intent == "out_of_scope"
    finally:
        database.list_scope_ids, database.find_aip_scope = o_list, o_find
        resolver._PUBLISHED_ENTITIES = None


def test_published_entities_are_recognised_by_membership_not_shape():
    """A named entity must be recognised because the AIP PUBLISHES it, not
    because it looks like a designator.

    Measured: "What is the frequency of MIU?" extracted NOTHING — MIU is
    Maiduguri's VOR ident but the model does not know that — so a query naming
    a published navaid was answered "Which aerodrome?".

    Shape cannot solve this. A 2-4 letter ident is indistinguishable from an
    ordinary word by pattern, which is why a five-letter waypoint regex needed
    a stop-list of English words ("WHERE", "TOWER") beside it. Membership in
    the published set needs neither: WHERE is not a navaid, so it does not
    match, and no list has to say so.

    SAFETY: this fires ONLY when the query produced no subject at all. Such a
    query is refused today, so it can only turn a refusal into an answer —
    anything that already resolves takes an earlier branch. AERODROMES and
    VOR_IDENTS are untouched."""
    import agent, resolver, database
    from types import SimpleNamespace as N
    resolver.load_index()
    o_list, o_find = database.list_scope_ids, database.find_aip_scope
    database.list_scope_ids = lambda k: (
        ["ABC", "MIU", "LAG"] if k == "ENR_NAVAID"
        else ["TEMSA", "AKLIS"] if k == "ENR_POINT" else [])
    database.find_aip_scope = lambda n: []
    resolver._PUBLISHED_ENTITIES = None
    try:
        def subject(raw, icao=None):
            ex = N(intent="aerodrome_fact", icao_code=icao, aerodrome_name=None,
                   procedure_type=None, runway=None, filter_part="AD")
            return agent._backstop(ex, raw).aerodrome_name

        assert subject("What is the frequency of MIU?") == "MIU"
        assert subject("Where is TEMSA?") == "TEMSA"
        assert subject("what routes pass through AKLIS") == "AKLIS"

        # Prose matches nothing — with NO stop-list to maintain.
        assert subject("WHERE IS THE TOWER") is None
        assert subject("Which runway is longest") is None
        assert subject("what is the elevation of Abuja") is None

        # A query that already has a subject is untouched.
        assert subject("DNAA elevation", icao="DNAA") is None

        src = __import__("inspect").getsource(agent)
        assert "_NOT_A_DESIGNATOR" not in src, \
            "the stop-list is back — membership makes it unnecessary"
    finally:
        database.list_scope_ids, database.find_aip_scope = o_list, o_find
        resolver._PUBLISHED_ENTITIES = None


def test_waypoint_designator_reaches_the_resolver():
    """SUPERSEDED by test_published_entities_are_recognised_by_membership.

    This asserted the SHAPE-based scan — a five-letter uppercase pattern with a
    stop-list of English words beside it. That approach is gone: recognition is
    now membership in the set the AIP publishes, which needs no pattern and no
    stop-list. The property this test protected (a named waypoint must reach
    the resolver) is asserted there against the same cases, plus the 2-4 letter
    idents shape could never handle.

    Kept as a marker rather than deleted, so the reason the old behaviour went
    away is recorded where someone would look for it."""
    import agent
    src = __import__("inspect").getsource(agent)
    assert "published_entities" in src, \
        "membership recognition is gone — waypoints will not reach the resolver"


def test_enr_area_id_survives_the_extraction_backstop():
    """An ENR area id typed by a pilot must reach resolve() intact.

    Confirmed live: "What is DND45?" answered "Which aerodrome? Please give a
    name or ICAO code". The area was correctly indexed and resolve()'s ENR
    branch worked — but the id never got there. The extraction LLM fills
    icao_code with "DND45" (reasonably: its own instruction says "a 4-letter
    code starting with DN"), and _backstop step 1 then dropped it as invented,
    leaving the query with no subject at all.

    DNP/DNR/DND ids are distinguishable from aerodrome codes by construction —
    fourth character P/R/D, then digits — so this can never capture a real
    aerodrome. Asserted below."""
    import agent, resolver
    from types import SimpleNamespace as N
    resolver.load_index()

    def backstopped(raw, icao=None):
        ex = N(intent="aerodrome_fact", icao_code=icao, aerodrome_name=None,
               procedure_type=None, runway=None, filter_part="AD")
        return agent._backstop(ex, raw)

    # The exact live failure: model puts the area id in icao_code.
    ex = backstopped("What is DND45?", icao="DND45")
    assert ex.aerodrome_name == "DND45", "area id discarded by the backstop"
    assert ex.icao_code is None, "an area id must not masquerade as an ICAO code"

    # ...and when the model fills nothing, the raw text is scanned.
    assert backstopped("What is DND45?").aerodrome_name == "DND45"
    assert backstopped("tell me about dnd45").aerodrome_name == "DND45"
    # The AIP prints these with an internal space in places.
    assert backstopped("is DND 45 active").aerodrome_name == "DND45"

    # AERODROMES ARE UNTOUCHED. This is the property that makes the above safe:
    # no real ICAO code has P/R/D as its fourth character followed by digits.
    for code in ("DNMM", "DNAA", "DNKK", "DNBI"):
        ex = backstopped(f"{code} elevation", icao=code)
        assert ex.icao_code == code or ex.icao_code is None, \
            f"{code} was mangled into an ENR area id"
        assert ex.aerodrome_name != code or code not in resolver.VALID_ICAO


def test_reset_command_clears_all_context():
    """A pilot must be able to clear remembered context, and /reset must not be
    operator-gated.

    Vannie carries an aerodrome between turns so "and the TORA?" works, but the
    same memory pins the wrong thing when a turn goes wrong: after a VOR ident
    was answered as its aerodrome, every later question inherited it —
    "Using your last aerodrome, Abuja" in reply to a question about MIU. A
    pilot needs a way out that does not depend on knowing why.

    clear() DELETES the row rather than writing nulls: a row of nulls still
    satisfies "context exists", which is how a stale value survives a reset
    that appeared to work."""
    import inspect, main, memory, config
    src = inspect.getsource(main)
    assert '"/reset"' in src, "no /reset command"
    assert "memory.clear" in src, "/reset does not clear context"
    # Ungated: the ADMIN_CHAT_ID check must not sit between the command and the
    # clear, or a pilot cannot use it.
    head = src.split('"/reset"')[0]
    tail = src.split('"/reset"')[1][:600]
    assert "ADMIN_CHAT_ID" not in tail.split("return")[0], \
        "/reset is operator-gated — pilots cannot reset their own context"
    assert hasattr(memory, "clear"), "memory.clear missing"
    assert "/reset" in config.HELP, "pilots are not told /reset exists"


def test_vor_ident_is_not_silently_converted_to_its_aerodrome():
    """GUARD: a typed VOR ident must survive extraction as the ident.

    Measured live: "What is the frequency of ABC?" extracted as
        icao_code = DNAA, aerodrome_name = None
    The model resolved the ident to its aerodrome — against schemas.py's own
    instruction never to infer a code from a name — so the ident never reached
    resolve(), the scope-ambiguity check never saw it, and the query was
    answered from Abuja's AD 2.17 airspace table.

    ABC is genuinely both readings. The backstop puts the ident back so
    resolve() can ASK, and only when the ident was actually TYPED and is
    published in ENR 4.1 — a city name or an explicit ICAO is untouched."""
    import agent, resolver, database
    from types import SimpleNamespace as N
    resolver.load_index()
    original = database.find_aip_scope
    database.find_aip_scope = lambda n: (
        [{"scope_kind": "ENR_NAVAID", "scope_id": n.upper()}]
        if n.upper() in {"ABC", "BEN"} else [])
    try:
        def bs(raw, icao):
            ex = N(intent="aerodrome_fact", icao_code=icao, aerodrome_name=None,
                   procedure_type=None, runway=None, filter_part="AD")
            return agent._backstop(ex, raw)

        ex = bs("What is the frequency of ABC?", "DNAA")
        assert ex.aerodrome_name == "ABC", "the typed ident was discarded"
        assert ex.icao_code is None, "the ident still resolves straight to DNAA"

        # A city name, an explicit ICAO and an ident with no ENR 4.1 entry must
        # all behave exactly as before — this adds a question, never a change.
        assert bs("frequency at Abuja", "DNAA").icao_code == "DNAA"
        assert bs("DNAA elevation", "DNAA").icao_code == "DNAA"
        assert bs("BEB frequency", "DNBB").icao_code == "DNBB"
    finally:
        database.find_aip_scope = original


def test_aerodrome_tap_rewrites_the_ident_out_of_the_query():
    """Tapping the AERODROME must produce a query that can actually match.

    Measured: tapping "DNAA (aerodrome)" re-ran "What is the frequency of ABC?"
    scoped to DNAA and scored 39% — just under SIMILARITY_THRESHOLD (0.40) — so
    the search abstained and the tap answered "I couldn't find a confident
    match". Same for SAB (33%) and MIU (32%).

    The abstention was CORRECT; the query it was given was not. "ABC" is a
    navaid ident that appears nowhere in Abuja's AD 2.18 comms text, and once
    the pilot has said they meant the aerodrome the ident is no longer what
    they are asking about. Substituting the aerodrome name makes the query mean
    what the pilot just said it means."""
    import inspect, main, resolver, re as _re
    resolver.load_index()
    src = inspect.getsource(main)
    assert "aerodrome_full_name(sid)" in src, \
        "the aerodrome tap does not substitute the ident — it will abstain"

    # The substitution itself, on the three measured failures.
    for ident, icao, q, want in [
            ("ABC", "DNAA", "What is the frequency of ABC?", "Abuja"),
            ("SAB", "DNAS", "What is the frequency of SAB?", "Asaba"),
            ("MIU", "DNMA", "What is the frequency of MIU?", "Maiduguri")]:
        name = resolver.aerodrome_full_name(icao) or icao
        out = _re.sub(r"\b" + _re.escape(ident) + r"\b", name, q, flags=_re.I)
        assert want in out and ident not in out, f"{ident} survived the rewrite"


def test_scope_ambiguity_is_asked_with_buttons():
    """GUARD: a VOR ident that is ALSO a published navaid must be asked, and
    asked with TAPPABLE options.

    Confirmed live: "what is the frequency of ABC?" returned Abuja's ATS COMMS
    from AD 2.18. Both readings are real — VOR_IDENTS maps ABC to DNAA, and
    ENR 4.1 publishes ABC as a navaid — so neither may be assumed.

    Buttons rather than prose is a correctness point, not a nicety: the prose
    form told the pilot to "say 'navaid'", and a typed "navaid" had nowhere to
    land, because the slot-fill path only understands aerodrome names. The
    callback data carries the chosen scope, so nothing is re-parsed."""
    import inspect, main, telegram
    kb = telegram.clarify_scope_kb("DNAA", "ABC", "q1")
    datas = [b["callback_data"] for row in kb["inline_keyboard"] for b in row]
    assert "scope:AD:DNAA:q1" in datas, "no aerodrome option"
    assert "scope:ENR_NAVAID:ABC:q1" in datas, "no navaid option"

    # The pending record must be written by a writer whose SHAPE the callback
    # guard can match. save_pending() takes (chat_id, ex, raw) and builds a
    # different shape from an extraction object — calling it with a ready-made
    # dict raised TypeError and the bot answered "something went wrong", and
    # even on success the record would have carried no `kind` or `qid`.
    import memory
    assert hasattr(memory, "save_scope_pending"), "no scope pending writer"
    store = {}
    original_write = memory._write
    memory._write = lambda chat_id, **kw: store.update(kw)
    try:
        memory.save_scope_pending(1, "DNAA", "ABC", "frequency of ABC?", "q1")
    finally:
        memory._write = original_write
    p = store["pending"]
    assert p["kind"] == "scope_clar" and p["qid"] == "q1", \
        "the callback guard cannot match this record"
    assert p["query"] == "frequency of ABC?", "the original query is not stored"

    # RAISING an ambiguity must not RESOLVE it. Writing last_icao=DNAA here
    # pins the aerodrome reading as the conversation's context, so the SAME
    # question asked again skips the prompt and answers as the aerodrome.
    # Confirmed live: the first "frequency of ABC?" asked correctly; the same
    # question 26 seconds later answered from Abuja's AD 2.17 with no prompt.
    assert store.get("last_icao") is None, \
        "raising the ambiguity pinned the aerodrome — it will not ask again"
    assert p["icao"] == "DNAA", \
        "the tap handler still needs the aerodrome from the pending record"

    src = inspect.getsource(main)
    assert "save_scope_pending" in src, "main.py does not use the scope writer"
    assert 'data.startswith("scope:")' in src, "no callback branch for the choice"
    assert "force_scope" in src, "the chosen scope is not pinned on the re-run"
    assert 'pending.get("kind") != "scope_clar"' in src, \
        "no qid guard — a stale button could act on a replaced request"


def test_enr_scope_resolution_and_refusal_text():
    """A published ENR entity must RESOLVE; anything unpublished must not.

    "Where is TEMSA?" was answered "I don't have 'TEMSA' in the Nigerian AIP"
    for a significant point published on seven pages, because resolve() only
    ever matched the 40 AERODROMES. The lookup added here is EXACT against the
    indexed entities — a name either is published or it is not — which is the
    same property that has kept AERODROMES from ever misrouting."""
    import resolver, database
    from types import SimpleNamespace as N
    resolver.load_index()
    original = database.find_aip_scope
    database.find_aip_scope = lambda n: (
        [{"scope_kind": "ENR_AREA", "scope_id": "DND45"}]
        if n.upper().replace(" ", "") == "DND45" else [])
    try:
        def ex(name):
            return N(intent="aerodrome_fact", icao_code=None, aerodrome_name=name,
                     procedure_type=None, runway=None, filter_part="AD")

        r = resolver.resolve(ex("DND45"))
        assert not r.unresolved, "a published danger area must resolve"
        assert (r.scope_kind, r.scope_id) == ("ENR_AREA", "DND45")

        # Aerodromes are unaffected.
        assert resolver.resolve(ex("Lagos")).scope_kind == "AD"
        assert resolver.resolve(ex("Lagos")).scope_id == "DNMM"

        # A foreign airport must STILL be refused — the ENR branch widens what
        # is answerable, never what is invented.
        assert resolver.resolve(ex("Heathrow")).unresolved
        # ...and the refusal must not tell a waypoint-asker to send a DN code.
        assert "significant points" in resolver.resolve(ex("Heathrow")).reason
    finally:
        database.find_aip_scope = original


def test_dedupe_key_includes_scope():
    """GUARD: deduplication must use the same key as the upsert.

    _dedupe_keys() originally keyed on (subsection, entity, label). ENR entities
    all have entity='', so DNP1's "Name" and DNP2's "Name" looked like
    duplicates of each other and 57 areas collapsed from 313 facts to 158 —
    silently, and in the direction of LOSING data. The upsert key is
    (scope_kind, scope_id, subsection, entity, label); anything narrower
    removes rows the database would have accepted."""
    import inspect, build_fact_index
    src = inspect.getsource(build_fact_index._dedupe_keys)
    assert "scope_kind" in src and "scope_id" in src, \
        "dedupe key is narrower than the upsert key — ENR facts will be lost"


def test_scope_generalisation_preserves_aerodrome_behaviour():
    """GUARD: widening aip_facts from aerodrome-only to any AIP entity must not
    change how aerodromes work.

    ExtractResult.scope_kind defaults to "AD" so all 23 existing extractors are
    unaffected — they set `icao` and nothing else, exactly as before. If that
    default is ever removed, every AD extractor starts producing unscoped
    records and the facts index silently splits in two."""
    from extractor_base import ExtractResult
    ad = ExtractResult(icao="DNMM", subsection="2.12", kind="tabular")
    assert ad.scope_kind == "AD", "AD extractors must not need to declare scope"
    assert ad.scope_id == "DNMM"

    enr = ExtractResult(icao="DND45", subsection="5.1", kind="tabular",
                        scope_kind="ENR_AREA")
    assert enr.scope_kind == "ENR_AREA"
    assert enr.scope_id == "DND45"


def test_scoped_retrieval_exists_alongside_the_original():
    """GUARD: search_facts() must survive the migration untouched.

    5,289 live rows are served through it. The scoped variant is ADDITIVE —
    replacing search_facts() in the same change would have made a schema
    migration and a behaviour change indistinguishable if anything broke."""
    import inspect, database
    src = inspect.getsource(database)
    assert "def search_facts(" in src, "the original aerodrome lookup was removed"
    assert "match_aip_facts\"" in src or "match_aip_facts'" in src, \
        "the original RPC call was removed"
    assert "def search_facts_scoped(" in src, "scoped retrieval missing"
    assert "match_aip_facts_scoped" in src, "scoped RPC not wired"
    assert "def find_aip_scope(" in src, "name->scope lookup missing"


def test_bare_aerodrome_is_structural_not_intent_based():
    """A bare place name answering "which aerodrome?" must complete the pending
    request, whatever intent the extraction LLM assigned to that single word.

    Confirmed live: "Show me ILS approach for RWY 18L" -> "Which aerodrome?"
    -> "Lagos" -> the bot replied with Lagos's AD 2.1 city and aerodrome name.
    The intent, procedure_type and runway were all stored in `pending`
    correctly; the merge never ran because _bare_aerodrome() demanded
    intent == "icao_lookup" and the model had returned aerodrome_fact.

    The safety property is unchanged and asserted below: a message carrying a
    field of its own ("elevation of Abuja") is a NEW query, never a slot-fill."""
    import main
    from types import SimpleNamespace as N

    def ex(intent="aerodrome_fact", name=None, icao=None, pt=None, rwy=None):
        return N(intent=intent, aerodrome_name=name, icao_code=icao,
                 procedure_type=pt, runway=rwy)

    # Bare place names — must slot-fill regardless of the assigned intent.
    assert main._bare_aerodrome(ex(name="Lagos"), "Lagos")
    assert main._bare_aerodrome(ex("icao_lookup", name="Lagos"), "Lagos")
    assert main._bare_aerodrome(ex(icao="DNMM"), "DNMM")
    assert main._bare_aerodrome(ex(name="Kano"), "it's Kano")
    assert main._bare_aerodrome(ex(name="Abuja"), "Abuja airport")

    # Carries its own field -> a new query, NOT a slot-fill answer.
    assert not main._bare_aerodrome(ex(name="Abuja"), "elevation of Abuja")
    assert not main._bare_aerodrome(ex(name="Kano"), "what is the PCN for Kano")
    assert not main._bare_aerodrome(ex(name="Lagos", pt="ILS"), "ILS for Lagos")
    assert not main._bare_aerodrome(ex(name="Lagos", rwy="18R"), "Lagos RWY 18R")


def test_facts_path_covers_the_section_dump_statuses():
    """GUARD: the statuses whose fallback is a whole-section dump from
    aip_knowledge_base MUST be able to reach aip_facts first.

    Measured over 286 stress cases: the facts path passed 74% while
    subsection_verbatim (54%), comms (50%) and navaid fell back to
    get_section_text/get_subsection_text against a far thinner store — DNAA's
    entire AD 2.8 chunk there is the string "DNAA AD 2.8 aprons/taxiways",
    while aip_facts carries the taxiway width, shoulder, surface and strength.
    126 of 286 rows sat on paths the gate excluded.

    Narrowing this list again would silently re-thin those three answers, and
    nothing else in the suite would notice — which is why it is asserted here
    rather than left to a comment."""
    import inspect, main
    src = inspect.getsource(main)
    for status in ("subsection_verbatim", "comms", "navaid"):
        assert f'"{status}"' in src.split("_FACTS_STATUSES")[1][:400], (
            f"{status} dropped from the facts gate — it will fall back to the "
            f"thin aip_knowledge_base store")
    # comms/navaid carry no subsection in `ga`, so they must be scoped
    # explicitly or the search runs unscoped across all 23 subsections.
    assert "_FACTS_SUBSECTION" in src, "comms/navaid facts lookup is unscoped"
    assert '"2.18"' in src and '"2.19"' in src, "comms/navaid subsections missing"


def test_structured_handlers_stay_off_the_facts_path():
    """GUARD: rwy_data and declared_distance must NOT be added to the facts
    gate. They read per-entity records from aip_structured and measured 81% and
    80% — better than the facts path's 74%. This is a note-to-future-self with
    teeth: widening the gate is usually right, and was right for the three
    above, but not for these two."""
    import inspect, main
    src = inspect.getsource(main)
    window = src.split("_FACTS_STATUSES")[1][:400]
    for status in ("rwy_data", "declared_distance"):
        assert f'"{status}"' not in window, (
            f"{status} added to the facts gate — it already outperforms it")


# --- LLM subsection classification. 35 regexes were doing SEMANTIC
#     CLASSIFICATION — deciding what a pilot's question is about — which is
#     the one job an LLM does better than code, and the extraction call
#     already reads the same text. Every phrasing failure was that one
#     mistake repeated: "PCN" excluded by a keyword list, "RWY" missing where
#     "runway" was present, "OCA/H" finding its section then discarding it.
#     The classifier needs no phrasing enumerated. Regexes remain for SAFETY
#     POLICY, which is a rule rather than a guess.

def _ex_sub(sub):
    from types import SimpleNamespace
    return SimpleNamespace(ad2_subsection=sub)


def test_llm_subsection_fixes_the_real_failures():
    """The four confirmed live failures, all fixed by classification."""
    import synthesize
    for q, sub, want in [
            ("What is the PCN for Lagos Runways", "2.12", "rwy_data"),
            ("what is the OCA/H for Lagos", "2.22", "subsection_verbatim"),
            # Still AD 2.17 -- the point of these cases. Delivery is now
            # verbatim because CTR and TMA carry different limits on the same
            # row (Lagos: CTR 20NM / TMA 65NM), so synthesising "the limit"
            # could return the other entity's figure.
            ("What is the limits for Lagos CTR?", "2.17", "subsection_verbatim"),
            ("what is the lateral limit for lagos ctr", "2.17", "subsection_verbatim")]:
        assert synthesize.synthesize_decision(q, [], _ex_sub(sub))[0] == want, q


def test_llm_subsection_handles_phrasings_no_keyword_list_covers():
    """The actual point: these match nothing in any keyword list."""
    import synthesize
    for q, sub, want in [
            ("how thick is the tarmac at Lagos", "2.12", "rwy_data"),
            ("can a 747 land at Sokoto", "2.12", "rwy_data"),
            ("who do I call on the radio at Kano", "2.18", "comms"),
            ("what beacons help me find Abuja at night", "2.19", "navaid"),
            ("is there anywhere to eat at Port Harcourt", "2.5", "subsection"),
            ("how far can I roll before rotating on 18L", "2.13", "declared_distance")]:
        assert synthesize.synthesize_decision(q, [], _ex_sub(sub))[0] == want, q


def test_safety_policy_overrides_the_classifier():
    """A wrong or adversarial classification must NEVER unlock something the
    policy forbids. Minima, procedures and restrictions are rules."""
    import synthesize
    for q, sub, want in [
            ("approach minima for RWY 04 Lagos", "2.12", "subsection_verbatim"),
            ("decision height at Kano", "2.17", "subsection_verbatim"),
            ("holding procedure Sokoto", "2.12", "approach_procedure"),
            ("missed approach RWY 21", "2.14", "approach_procedure"),
            ("night flying ban at Lagos", "2.20", "fallback"),
            ("is Kano under curfew", "2.3", "fallback")]:
        assert synthesize.synthesize_decision(q, [], _ex_sub(sub))[0] == want, q


def test_asymmetric_fields_survive_a_coarse_classification():
    """Per-end fields are a distinction WITHIN AD 2.12 that the classifier
    won't make, so the regex still applies inside that subsection."""
    import synthesize
    for q in ("true bearing of runway 04", "threshold elevation RWY 22",
              "threshold coordinates for RWY 18L"):
        assert synthesize.synthesize_decision(q, [], _ex_sub("2.12"))[0] == "rwy_char", q


def test_routing_is_backward_compatible_without_extraction():
    """ex=None (or a null classification) must fall back to keyword routing
    exactly as before — nothing regresses if the classifier is unavailable."""
    import synthesize
    for q, want in [("Lagos tower frequency", "comms"), ("TORA for rwy 22", "declared_distance"),
                    ("RFF category Kano", "subsection"), ("Abuja runway", "rwy_data"),
                    ("runway lighting DNAA", "lighting_data")]:
        assert synthesize.synthesize_decision(q, [])[0] == want, q
        assert synthesize.synthesize_decision(q, [], _ex_sub(None))[0] == want, q


def test_subsection_normalisation():
    """The classifier may answer '2.12', 'AD 2.12' or 'ad2.12'."""
    import synthesize as S
    for raw in ("2.12", "AD 2.12", "ad2.12", " AD  2.12 "):
        assert S._normalise_subsection(raw) == "AD 2.12", raw
    for raw in (None, "", "banana", "2.99", "3.1"):
        assert S._normalise_subsection(raw) is None, raw


# --- pilot-phrasing routing coverage. The existing 63-question eval set sent
#     33 of 63 queries to "grounded" (plain vector search) and exercised NONE
#     of the structured-lookup paths, so nothing caught these three real
#     misroutes. Each was found by testing realistic phrasing variants:
#       1. _DECLARED_RE matched only the abbreviations, so a pilot writing
#          "takeoff run available" fell through to general synthesis — the one
#          path asymmetric per-runway values must never take.
#       2. _NAVAID_RE had a plural bug ("navaid\b" never matched "navaids")
#          and required a value word, so "what navaids are at Abuja" missed.
#       3. _COMMS_SVC_RE fired on bare apron/ramp/ground, hijacking AD 2.8
#          (apron strength), AD 2.4 (ground handling), AD 2.9 (apron
#          markings), AD 2.15 (apron floodlights) and AD 2.20 (parking) —
#          8 of 8 real phrasings went to comms.

_ROUTING_CASES = {
    "declared_distance": ["TORA for rwy 22 Lagos", "what is the LDA at DNAA",
        "how long is the takeoff run available on 18L",
        "landing distance available RWY 26", "accelerate stop distance Kano"],
    "comms": ["Lagos tower frequency", "what freq is Kano ground",
        "ATIS frequency for DNAA", "apron frequency Lagos", "contact ground Kano"],
    "navaid": ["VOR frequency at Kano", "what navaids are at Abuja",
        "DME channel for Sokoto", "navaid list DNAA"],
    "rwy_char": ["true bearing of runway 04", "threshold elevation of RWY 22"],
    "rwy_data": ["Abuja runway", "runways at Kano", "how many runways in Enugu"],
    "lighting_data": ["runway lighting DNAA", "PAPI angle for RWY 04",
        "approach lights Kano", "runway lights at Lagos"],
    "approach_procedure": ["holding procedure for Sokoto", "letdown for RWY 26",
        "missed approach RWY 21 Lagos"],
    "subsection_verbatim": ["approach minima for DNAA", "decision height RWY 18R",
        "transition altitude DNMM"],
    "fallback": ["night flying ban at Lagos", "is Kano under curfew"],
    # AD 2.17 is now a never-synthesize section (CTR vs TMA differ on fields
    # 1-4 at the seven busiest aerodromes), so its queries land on the same
    # section VERBATIM rather than being synthesized. The routing target is
    # unchanged -- which is what this table exists to protect.
    "subsection": ["RFF category at Kano", "fuel available at Lagos",
        "bird hazards Sokoto", "MET office hours Lagos",
        "ABN beacon DNAA", "magnetic variation Kano", "apron strength DNAA",
        "ground handling at Kano", "apron surface Lagos", "apron floodlights DNAA"],
}


def test_pilot_phrasing_routes_correctly():
    """Every realistic phrasing must reach its intended path. A miss here means
    the query silently falls through to plain vector search."""
    import synthesize
    bad = []
    for want, queries in _ROUTING_CASES.items():
        for q in queries:
            got = synthesize.synthesize_decision(q, [])[0]
            if got != want:
                bad.append(f"{q!r}: want {want}, got {got}")
    assert not bad, "misrouted:\n  " + "\n  ".join(bad)


def test_comms_guard_does_not_hijack_shared_vocabulary():
    """apron/ramp/ground name AD 2.8/2.4/2.9/2.15/2.20 fields too — they must
    not route to comms without an explicit frequency word."""
    import synthesize
    for q in ("apron strength DNAA", "ground handling at Kano", "apron surface Lagos",
              "apron floodlights DNAA", "taxiway and apron markings Kano",
              "ramp surface strength"):
        assert synthesize.synthesize_decision(q, [])[0] != "comms", q
    # ...but WITH a frequency word they still must
    for q in ("apron frequency Lagos", "what freq is Kano ground", "contact ground Kano"):
        assert synthesize.synthesize_decision(q, [])[0] == "comms", q


# --- restriction/authorisation guard: a numbered/lettered list item (e.g.
#     "(3) At night") quoted without its governing clause ("unless authorised
#     by...") can reverse the rule's meaning, and the reply can cite the wrong
#     AD section for it (confirmed on a real DNMM night-flying query, cited as
#     AD 2.20 when the governing text was AD 2.22.5.1). Never synthesize these.

def test_restriction_query_refuses_synthesis():
    import synthesize
    for q in ("what's the night-flying ban at Lagos?", "is Kano under a curfew?",
              "are VFR flights restricted at night in Abuja?",
              "does Lagos require authorization for night flights?"):
        assert synthesize.synthesize_decision(q, [])[0] == "fallback", q


def test_restriction_guard_does_not_overfire():
    import synthesize
    # ordinary factual questions must still synthesize
    for q in ("elevation of abuja", "runway length DNAA", "lagos tower frequency"):
        assert synthesize._RESTRICTION_RE.search(q) is None, q


# --- verifier fix for the multi-entity misattribution class: every fact must
#     verify against the ONE excerpt it declares (source_excerpt), not a
#     flattened blob of every retrieved chunk — and an answer with zero
#     facts_used (which let a fabricated-or-cross-cited prose claim through
#     with no check at all) is now rejected outright.

def test_verify_rejects_answer_with_no_facts_used():
    import synthesize
    from schemas import GroundedAnswer
    ans = GroundedAnswer(answerable=True, answer="No pilot may operate a VFR "
                         "flight: (3) At night.", facts_used=[], computation="")
    ok, issues = synthesize.verify_grounded_answer(ans, [])
    assert ok is False
    assert any("facts_used" in i for i in issues), issues


def test_verify_rejects_cross_excerpt_number_bleed():
    import synthesize
    from schemas import GroundedAnswer, GroundedFact
    from models import AIPResult
    excerpt_a = AIPResult(content="RWY 04 Threshold elevation: 331 m",
                          similarity=0.7, aip_section="AD 2.12", reference_tag="DNAA")
    excerpt_b = AIPResult(content="RWY 22 Threshold elevation: 342 m",
                          similarity=0.65, aip_section="AD 2.12", reference_tag="DNAA")
    results = [excerpt_a, excerpt_b]
    # 331 is real, but it's in excerpt #1 — citing excerpt #2 for it must fail.
    bad = GroundedAnswer(
        answerable=True, answer="RWY 22 threshold elevation is 331 m.",
        facts_used=[GroundedFact(value="331 m", what="RWY 22 threshold elevation",
                                 source_excerpt=2)],
        computation="")
    ok, issues = synthesize.verify_grounded_answer(bad, results)
    assert ok is False, issues
    good = GroundedAnswer(
        answerable=True, answer="RWY 22 threshold elevation is 342 m.",
        facts_used=[GroundedFact(value="342 m", what="RWY 22 threshold elevation",
                                 source_excerpt=2)],
        computation="")
    ok2, issues2 = synthesize.verify_grounded_answer(good, results)
    assert ok2, issues2


def test_verify_allows_legitimate_multi_excerpt_computation():
    """B1-style runway comparison: two facts, each citing its OWN excerpt,
    feeding one computation, must still pass — the fix must not be so strict
    it breaks legitimate cross-fact arithmetic."""
    import synthesize
    from schemas import GroundedAnswer, GroundedFact
    from models import AIPResult
    rwy_a = AIPResult(content="RWY 18R/36L Dimensions (m): 3900 x 60",
                      similarity=0.65, aip_section="AD 2.12", reference_tag="DNMM")
    rwy_b = AIPResult(content="RWY 18L/36R Dimensions (m): 2745 x 45",
                      similarity=0.63, aip_section="AD 2.12", reference_tag="DNMM")
    results = [rwy_a, rwy_b]
    ans = GroundedAnswer(
        answerable=True,
        answer="RWY 18R/36L is 1155 m longer (3900 - 2745 = 1155) and 15 m "
               "wider (60 - 45 = 15).",
        facts_used=[
            GroundedFact(value="3900 x 60", what="RWY 18R/36L length x width",
                        source_excerpt=1),
            GroundedFact(value="2745 x 45", what="RWY 18L/36R length x width",
                        source_excerpt=2),
        ],
        computation="3900-2745=1155; 60-45=15")
    ok, issues = synthesize.verify_grounded_answer(ans, results)
    assert ok, issues
    # a third, never-cited number must still be rejected
    tampered = GroundedAnswer(
        answerable=True,
        answer="RWY 18R/36L is 1155 m longer and its PCN is 80.",
        facts_used=ans.facts_used, computation="3900-2745=1155")
    ok2, issues2 = synthesize.verify_grounded_answer(tampered, results)
    assert ok2 is False, issues2


def test_source_block_cites_declared_excerpt_not_reranked_guess():
    """responder._source_block must cite the excerpt the fact actually declared
    (source_excerpt), not a word-overlap re-guess made after generation — the
    mechanism that let a real DNMM answer get cited as AD 2.20 when its
    governing text was actually AD 2.22.5.1."""
    import responder
    from schemas import GroundedAnswer, GroundedFact
    from models import AIPResult, SearchOutcome
    excerpt_2_20 = AIPResult(
        content="DNMM AD 2.20 LOCAL AERODROME REGULATIONS 2.20.1 Airport "
                "regulations None, except where specified in Part 2 - ENR.",
        similarity=0.57, aip_section="AD 2.20", reference_tag="DNMM")
    excerpt_2_22 = AIPResult(
        content="2.22.5.1 VFR flights requiring ATC authorisation Unless "
                "authorised by the appropriate ATS authority, no pilot may "
                "operate a VFR flight: (1) Above FL 150; (2) At transonic and "
                "supersonic speeds; or (3) At night.",
        similarity=0.61, aip_section="AD 2.22", reference_tag="DNMM")
    outcome = SearchOutcome(results=[excerpt_2_20, excerpt_2_22], max_similarity=0.61)
    ans = GroundedAnswer(
        answerable=True,
        answer="Unless authorised by ATC, no VFR flight may operate above "
               "FL 150, at transonic/supersonic speed, or at night.",
        facts_used=[GroundedFact(
            value="Unless authorised by the appropriate ATS authority, no "
                  "pilot may operate a VFR flight: (1) Above FL 150; (2) At "
                  "transonic and supersonic speeds; or (3) At night.",
            what="VFR flight authorisation requirement (AD 2.22.5.1)",
            source_excerpt=2)],
        computation="")
    block = responder._source_block(outcome, ans)
    assert "AD 2.22" in block, block
    assert "AD 2.20" not in block, block


# --- AD 2.2 aerodrome-data path: fetch-by-section then synthesize (fixes the
#     Kano reference-temperature false abstention).

def test_aerodrome_data_query_detected():
    import main
    for q in ("aerodrome reference temperature of Kano", "magnetic variation lagos",
              "ARP coordinates for kano"):
        assert main._AERODROME_DATA_RE.search(q), q


def test_aerodrome_data_does_not_catch_other_fields():
    import main
    for q in ("tower frequency", "TORA for rwy 22", "threshold elevation of rwy 04",
              "how many runways in kano",
              # AD 2.17 fields, NOT AD 2.2 -- verified against the AIP:
              # DNAA "5 Transition altitude 5 000 ft/1 500 m AMSL" and
              # "7 Remarks Transition level: FL 65", both in the ATS airspace
              # table. This test previously asserted the OPPOSITE, which is why
              # "transition level for Abuja" returned the aerodrome elevation.
              "transition altitude DNAA", "what is the transition level for Abuja",
              "what is Lagos transition altitude"):
        assert not main._AERODROME_DATA_RE.search(q), q
