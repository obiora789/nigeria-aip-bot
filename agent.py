"""
agent.py — the only place the LLM is used, and only as a parameter extractor.

Two calls per message, both cheap: one structured extraction (gpt-4o-mini) and
one embedding (text-embedding-3-small). The LLM never writes the answer.
"""
import logging
import re
from typing import Optional

from openai import OpenAI

from retry import retry_call

import config
import airstrips
import resolver
from schemas import AIPQueryExtraction

# FAIL LOUDLY IF schemas.py IS OLDER THAN THIS FILE. The backstop reads these
# fields with getattr(), so against an old schema it does not crash — it just
# quietly stops routing approach questions and offering choices. Confirmed
# 2026-10-21: a newer agent.py beside an older schemas.py did exactly that.
# Failing at import stops a deploy with mismatched files from going live;
# Render keeps the previous version running instead.
_REQUIRED_FIELDS = {"needs_live_source", "out_of_scope_reason", "gen4_charge",
                    "approach_request", "approach_type", "sid_request", "sid_name",
                    "aerodrome_overview", "ats_contact", "gen3_para"}
_have = set(getattr(AIPQueryExtraction, "model_fields", None) or {}) \
    or set(getattr(AIPQueryExtraction, "__annotations__", {}))
if _REQUIRED_FIELDS - _have:
    raise ImportError(
        "schemas.py is older than agent.py — missing field(s) "
        f"{sorted(_REQUIRED_FIELDS - _have)}. Copy the schemas.py delivered "
        "with this agent.py.")

log = logging.getLogger("vannie.agent")
client = OpenAI(api_key=config.OPENAI_API_KEY)

_DN_RE = re.compile(r"\bDN[A-Z]{2}\b")
# A prohibited/restricted/danger area id — DNP1, DNR9, DND45. Shares the "DN"
# prefix with ICAO codes but is NOT one: the fourth character is P/R/D and it
# ends in digits, which no aerodrome code does. That difference is what makes
# this safe to match — it can never capture a real aerodrome.
_ENR_AREA_RE = re.compile(r"\bDN[PRD]\s?\d{1,3}\b", re.I)
# A clear identity/mapping question — safe to rescue from a wrong out_of_scope.
_MAPPING_RE = re.compile(
    r"(icao code|what (?:city|airport|aerodrome)|what(?:'s| is)\s+dn[a-z]{2})", re.I)
# An unmistakable chart request: an explicit chart/plate noun, OR a display verb
# near a plate type. Catches 'Show the RNAV (GNSS) approach' that the model
# mislabels as a procedure lookup. Intents that are genuinely about VALUES
# (frequency/runway data) are left alone.
_CHART_NOUN_RE = re.compile(r"\b(chart|plate)\b", re.I)
_CHART_REQ_RE = re.compile(
    r"\b(show|display|pull|view|see|bring up)\b[^.?!]{0,40}?"
    r"\b(rnav|gnss|rnp|ils|vor|ndb|sid|star)\b", re.I)
_CHART_FORCEABLE = {"procedure_lookup", "aerodrome_fact", "airspace_lookup",
                    "icao_lookup", "general_query"}
# A per-aerodrome MET/comm/hours field — belongs to AD 2.11/2.18/2.3, not national.
_AD_FIELD_AT_RE = re.compile(
    r"\b(taf|metar|trend|atis|operational hours|hours of operation)\b", re.I)
# "how many / list / configuration" of runways -> a runway-data question, not
# out_of_scope or a greeting.
_RWY_INV_RE = re.compile(
    r"how many runways|list (the )?runways|runway configuration|which runways|"
    r"number of runways|how many rwy", re.I)
# Requests for approach PROCEDURES (holding/letdown/missed approach). These must
# go through the approach-chart flow (clarification + scoped-or-plate), NOT general
# synthesis over an unscoped AD 2.22 chunk — which can splice one approach's holding
# onto another's letdown and assert values that don't match the source.
def _aerodromes_named_in(raw):
    """Every aerodrome with a published name, alias, VOR ident or ICAO code
    present as a whole word in the user's text. Unlike resolver.match_name()
    this does NOT keep only the longest match, so "Lagos to Port Harcourt"
    names two aerodromes, not one. A name inside a longer matched name
    ("port harcourt" in "port harcourt shell") is not counted separately."""
    try:
        resolver.load_index()
        norm = f" {resolver._normalize(raw or '')} "
        hits = [(alias, icao) for alias, icao in resolver._ALIASES
                if f" {alias} " in norm]
        # "port harcourt shell" also contains "port harcourt": a name that is
        # only part of a longer matched name is not a separate mention.
        found = {icao for alias, icao in hits
                 if not any(other != alias and f" {alias} " in f" {other} "
                            for other, _ in hits)}
        found |= {c for c in _DN_RE.findall((raw or "").upper()) if c in resolver.VALID_ICAO}
        return found
    except Exception:  # noqa: BLE001 — never let a guard break extraction
        return set()





# --- out_of_scope backstop ---------------------------------------------------
# The prompt already said out_of_scope was ONLY for live/commercial/foreign, and
# the model ignored it: 16 of 198 published fields were refused, and adding
# in-scope examples fixed 0 of them. So the rescue steps in _apply_corrections
# override a refusal that names a published aerodrome or ENR entity.
#
# What VETOES a rescue is the model's own reasoned judgement, never a word in
# the question. An earlier version vetoed on a regex of time and weather words
# ("current", "today", "latest", "slot", "wind", "visibility", "runway in
# use"...). That is exactly the wrong test: the AIP holds information of
# lasting character, and "what is Lagos tower frequency now" asks for the same
# published frequency as the question without "now". A word list kept every
# such refusal in place. Removed.
#
# A refusal is kept when the model gave a reason that genuinely puts the answer
# outside the AIP: a live source is needed (asks_live below), the price is not
# one GEN 4 publishes, or the place is not Nigerian. A refusal with no reason,
# or "other", has no basis and the rescues may override it.
_REASONED_REFUSALS = frozenset({"charges", "outside_nigeria"})


def _refusal_has_basis(ex) -> bool:
    """True if the extraction gives a reason the AIP cannot answer this."""
    return (asks_live(ex)
            or getattr(ex, "out_of_scope_reason", None) in _REASONED_REFUSALS)


# --- the live-query rule ----------------------------------------------------
# The AIP publishes information of lasting character: what stays true until the
# next amendment. Only a state that changes from day to day — a closure, a
# serviceability state, an active NOTAM, a weather observation, a clearance for
# a particular flight, a slot — belongs to NOTAM, ATIS, METAR, ATC or flow
# management, and Vannie must not answer it from the AIP.
#
# Words do not decide this. "Current Lagos tower frequency", "Kano TA today"
# and "which runway is in use at Lagos now" are published facts (AD 2.18,
# AD 2.17, AD 2.22.2) whatever the wording, and are answered.
#
# The extraction LLM reports the judgement in two places, and either is
# enough: needs_live_source (asked of EVERY question, about the ANSWER rather
# than the wording) and out_of_scope_reason (set when it refuses).
#
# outside_nigeria and charges are refusals but NOT live, so they are not here:
# they do not need the live gate, and outside_nigeria is enforced separately
# below so a foreign charges question cannot be answered from GEN 4.
_LIVE_REASONS = frozenset({"transient_status", "current_weather",
                           "atc_clearance", "planning_or_flow"})


def asks_live(ex) -> bool:
    """True if the extraction says this question asks for live information.

    getattr with defaults throughout: extraction objects built before the
    needs_live_source field existed (old tests, a partial deploy) read as
    not-live, which is exactly the pre-change behaviour rather than a crash."""
    if ex is None:
        return False
    return (getattr(ex, "needs_live_source", None) is True
            or getattr(ex, "out_of_scope_reason", None) in _LIVE_REASONS)


def _known_dct(key: str) -> bool:
    """True if `key` is a published ENR_FRA_DCT alias.

    Exact membership against the built index — never a shape test. A collided
    pair (two published routings sharing endpoints, our "#N" suffix) is absent
    from the index by construction, so this returns False for it and the query
    falls through to the existing behaviour rather than picking one."""
    try:
        return resolver.published_entities().get(key) == "ENR_FRA_DCT"
    except Exception:                                  # noqa: BLE001
        return False


def _backstop(ex: AIPQueryExtraction, raw: str) -> AIPQueryExtraction:
    """Corrections first, then the scope rules — in that order, always.

    Every correction below can CHANGE an intent, and seven of them can turn an
    out_of_scope refusal into an in-scope answer (steps 2c-pre0, 3, 5, 6, 6b,
    6c and 7). That is their job: the model over-refuses published data. But
    it also means a correct refusal of a live question could be undone by any
    one of them, and patching each step separately leaves the next new step
    unguarded. Confirmed live: step 5 turned "current METAR for Kano" into an
    aerodrome_fact because it lacked the check step 6c has.

    So the live rule is enforced ONCE, AFTER all corrections, in
    _enforce_scope(). Nothing that runs earlier can undo it, and a correction
    added later is covered without anyone remembering to guard it. The
    corrections also return early in one place (a recognised direct routing),
    which is why this is a wrapper rather than a final step inside them."""
    ex = _apply_corrections(ex, raw)
    return _enforce_scope(ex)


def _enforce_scope(ex):
    """The scope rules the corrections may not override.

    1. LIVE -> out_of_scope. If the model judged the answer needs a live source, or
       gave a live refusal reason, it is refused whatever intent the
       corrections arrived at. The refusal reason is filled in when missing so
       the reply names the right authority rather than falling back to the
       generic string.
    2. A charges question about a FOREIGN airport is not a GEN 4 question.
       Without this, "landing fee at Heathrow" with gen4_charge set would be
       answered from Nigeria's schedule — a confident answer about the wrong
       State.
    3. A published GEN 4 charge is IN scope. If the model set gen4_charge but
       also refused, the refusal is overridden to national_lookup, so the
       measured intent matches what main.py will actually do with it."""
    if ex is None:
        return ex

    if asks_live(ex):
        ex.intent = "out_of_scope"
        # Fill the reason ONLY when the model gave none. A more fundamental
        # reason it did give must survive: "is Accra airport open?" is live AND
        # outside_nigeria, and overwriting that with transient_status would
        # send the pilot to Nigerian NOTAMs about a Ghanaian airport.
        if getattr(ex, "out_of_scope_reason", None) in (None, "other"):
            try:
                ex.out_of_scope_reason = "transient_status"
            except Exception:  # noqa: BLE001 — a frozen/legacy object must not
                pass           # turn a refusal into a crash
        if hasattr(ex, "gen4_charge"):
            ex.gen4_charge = None     # live wins over a charges reading
        return ex

    if getattr(ex, "out_of_scope_reason", None) == "outside_nigeria" \
            and getattr(ex, "gen4_charge", None):
        ex.gen4_charge = None
        return ex

    if getattr(ex, "gen4_charge", None) in ("aerodrome", "air_navigation"):
        ex.intent = "national_lookup"
        if hasattr(ex, "out_of_scope_reason"):
            ex.out_of_scope_reason = None
    return ex


def _apply_corrections(ex: AIPQueryExtraction, raw: str) -> AIPQueryExtraction:
    """Deterministic correction of LLM extraction failures a regex handles
    perfectly: (1) a fabricated/invalid ICAO code, (2) a real DN code or a clear
    mapping question wrongly sent to out_of_scope, (3) an obvious chart request
    mislabelled as a text/procedure lookup. Never converts a genuine out-of-scope
    query (live weather, foreign airport) into an answer."""
    resolver.load_index()
    # 0) A DN token that is NOT an aerodrome may still be a published ENR
    #    entity: DNP1/DNR9/DND45 are prohibited/restricted/danger areas. The
    #    model fills icao_code for them — correctly, by its own instruction
    #    ("a 4-letter code starting with DN") — and step 1 below then discarded
    #    it as invented, leaving nothing behind. resolve() reached its
    #    "AD-type intent but no aerodrome given" branch and asked
    #    "Which aerodrome?" for a danger area that IS in the index.
    #
    #    Moving it to aerodrome_name is what makes it reachable: that is the
    #    field resolve() inspects, and its ENR lookup is exact — a name either
    #    is a published entity or it is not, so this cannot invent one.
    if ex.icao_code and _ENR_AREA_RE.match(ex.icao_code or ""):
        ex.aerodrome_name = ex.aerodrome_name or ex.icao_code
        ex.icao_code = None

    # 0b) A VOR IDENT MUST NOT BE SILENTLY TURNED INTO ITS AERODROME.
    #     Measured: "What is the frequency of ABC?" extracts as
    #         icao_code = DNAA, aerodrome_name = None
    #     The model resolved the ident to its aerodrome — against schemas.py's
    #     own instruction never to infer a code from a name — so the ident
    #     never reached resolve(), the scope-ambiguity check never saw it, and
    #     the query was answered from Abuja's AD 2.17 airspace table.
    #
    #     ABC is genuinely both: Abuja's VOR ident AND a navaid published in
    #     ENR 4.1 with its own frequency. Putting the ident back into
    #     aerodrome_name lets resolve() see the collision and ASK, which is the
    #     only honest answer when two readings are equally correct.
    #
    #     The database is only consulted when the raw text actually contains a
    #     known VOR ident, so an ordinary query costs nothing.
    if ex.icao_code in resolver.VOR_IDENTS:
        _want = resolver.VOR_IDENTS[ex.icao_code]
        if re.search(rf"\b{re.escape(_want)}\b", raw or "", re.I):
            try:
                from database import find_aip_scope
                if any(r.get("scope_kind") == "ENR_NAVAID"
                       for r in (find_aip_scope(_want) or [])):
                    ex.aerodrome_name = _want
                    ex.icao_code = None
            except Exception:      # noqa: BLE001 — a lookup outage must not
                pass               # turn a working answer into a failure

    # 1) drop a code the model invented (e.g. 'DNLM' for 'Murtala Muhammed Lagos')
    if ex.icao_code and ex.icao_code not in resolver.VALID_ICAO \
            and ex.icao_code not in resolver.OUT_OF_SCOPE_ICAO:
        ex.icao_code = None
    # 2) adopt a real published code literally present in the message
    if not ex.icao_code:
        found = [c for c in _DN_RE.findall(raw.upper()) if c in resolver.VALID_ICAO]
        if found:
            ex.icao_code = found[0]
    # 2a) THE AERODROME MUST BE ONE THE USER ACTUALLY NAMED.
    #     Confirmed across all 40 aerodromes (check_approach_routing.py):
    #     "Soku VOR approach" was answered as SOKOTO. The model "corrected"
    #     Soku (DNSK) to the better-known Sokoto (DNSO) — a confident answer
    #     about the wrong aerodrome, the worst failure this bot can make.
    #
    #     Test: is any published name of the model's aerodrome present, as a
    #     whole word, in what the user typed (or its ICAO code)? If not, and the
    #     text names exactly one aerodrome, that one is used. Membership against
    #     the alias table, as everywhere else here; nothing is inferred.
    #     Untouched: the model's choice whenever its aerodrome IS named
    #     ("Sokoto", "DNSO", a VOR ident like ABC), and any text naming zero or
    #     several aerodromes (follow-ups, "Lagos to Port Harcourt").
    _named_here = _aerodromes_named_in(raw)
    if len(_named_here) == 1:
        _want = next(iter(_named_here))
        _got = ex.icao_code if ex.icao_code in resolver.VALID_ICAO else None
        if _got is None and ex.aerodrome_name:
            _hits = resolver.match_name(ex.aerodrome_name)
            _got = next(iter(_hits)) if len(_hits) == 1 else None
        if _got and _got != _want:
            log.info("model chose %s but the user named %s — using %s",
                     _got, _want, _want)
            ex.icao_code = _want
            ex.aerodrome_name = None
    # 2c) A PUBLISHED ENTITY NAMED IN THE QUERY, recognised by MEMBERSHIP.
    #
    #     Fires ONLY when the query produced no subject at all — both fields
    #     empty. Such a query is refused today ("Which aerodrome?"), so this can
    #     only turn a refusal into an answer; anything that already resolves
    #     took an earlier branch and never reaches here. AERODROMES and
    #     VOR_IDENTS are untouched.
    #
    #     Measured: "What is the frequency of MIU?" extracted NOTHING — MIU is
    #     Maiduguri's VOR ident, but the model does not know that — so a query
    #     naming a published navaid was answered "Which aerodrome?".
    #
    #     This REPLACES two shape-based scans: a five-letter waypoint pattern
    #     and a stop-list of English words that pattern wrongly matched
    #     ("WHERE", "TOWER"). Shape cannot separate a 2-4 letter ident from an
    #     ordinary word, so the test is membership in the set the AIP actually
    #     publishes — the same test AERODROMES applies, and the one part of
    #     this system that has never misrouted.
    # AIRSPACE PHRASES ("Abuja TMA", "Kano FIR", "Kano East Sector") ARE
    # CHECKED FIRST AND UNCONDITIONALLY — even when the model already set
    # icao_code/aerodrome_name/intent to something else. Confirmed live via
    # three DISTINCT failure modes on the exact same class of query:
    #
    #   "What is ABUJA TMA?"        -> aerodrome_name="ABUJA" (dropped "TMA")
    #   "KANO EAST SECTOR"          -> aerodrome_name=None (nothing extracted)
    #   "What is KANO EAST SECTOR?" -> intent=aerodrome_fact, icao_code=DNKN
    #                                  (misread as the KANO AERODROME)
    #
    # The third case is the dangerous one: it does not fail, it SUCCEEDS at
    # the wrong answer, because "Kano" also happens to name a real aerodrome.
    # A guard that only fires "if nothing was extracted" (the pattern every
    # other backstop check in this function uses) would never catch it —
    # something WAS extracted, just the wrong thing. So this checks the raw
    # text structurally and, when it finds an unambiguous airspace phrase,
    # OVERRIDES whatever the model produced rather than deferring to it.
    #
    # This is safe to do unconditionally because the phrase shape itself is
    # the evidence: "<PLACE> TMA/FIR/SECTOR" cannot mean anything else in
    # this AIP's vocabulary, so there is no query where overriding could turn
    # a correct classification into a wrong one.
    # The place-name capture is UNANCHORED backward, so a naive \bWORD+\b
    # scan swallowed the question's lead words too: "What is ABUJA TMA?"
    # captured group(1)="What is ABUJA" instead of "ABUJA", and the resulting
    # phrase "WHAT IS ABUJA TMA" was never a key in published_entities().
    # Confirmed live: this was the reason 4 of 7 diagnosed queries still
    # failed on the FIRST version of this check — every one of them used
    # "What is X?" or "Where is X?" phrasing, while bare "X" phrasing already
    # worked, which is the exact signature of an unanchored capture eating
    # the interrogative prefix.
    #
    # Fixed by stripping the interrogative lead first, then anchoring the
    # place-name capture to the START of what remains. This only handles
    # "What/Where is/are X" — a narrower net than ideal, but a MISS here
    # costs nothing (the query falls through to existing behaviour exactly as
    # it did before this check existed) so there is no safety cost to being
    # conservative about which lead phrasings are stripped.
    _stripped = re.sub(r"^(?:where|what)\s+(?:is|are)\s+", "", raw.strip(),
                       flags=re.I)
    _airspace_phrase = re.search(
        r"^([A-Za-z][A-Za-z ]{2,24}?)\s+"
        r"(TMA|FIR|CTR|UIR|(?:EAST|WEST|NORTH|SOUTH)\s+SECTOR|SECTOR)\b",
        _stripped, re.I)
    if _airspace_phrase:
        phrase = re.sub(r"\s+", " ",
                        f"{_airspace_phrase.group(1)} {_airspace_phrase.group(2)}"
                        ).strip().upper()
        known_now = resolver.published_entities()
        if phrase in known_now and known_now[phrase] == "ENR_AIRSPACE":
            ex.intent = "airspace_lookup"
            ex.aerodrome_name = phrase
            ex.icao_code = None

    # 2c-pre0) A PUBLISHED DIRECT ROUTING ("ABC to NANOS") IS A PAIR, AND MUST
    #     BE RECOGNISED BEFORE ANY SINGLE-TOKEN CHECK RUNS.
    #
    #     Both endpoints are themselves published entities, so every
    #     single-token scan in this function — including 2c-pre immediately
    #     below — matches the FIRST endpoint and stops, which is exactly the
    #     "ARDEX to EDUKO -> ENR_POINT/ARDEX" signature across the exhaustive
    #     Part B run. The model does the same thing for the same reason.
    #
    #     Overrides unconditionally, on the pattern the airspace-phrase check
    #     above already establishes: the pair shape IS the evidence, and the
    #     membership test is exact, so a phrase that is not a published
    #     routing simply does not match and nothing changes.
    _dct_hit = None
    for _m in re.finditer(
            r"\b([A-Za-z][A-Za-z0-9/]{1,7})\s*(?:-|\bto\b|\bdct\b|\bdirect\b)\s*"
            r"([A-Za-z][A-Za-z0-9/]{1,7})\b", raw or "", re.I):
        _key = resolver.dct_key(f"{_m.group(1)}-{_m.group(2)}")
        if _known_dct(_key):
            _dct_hit = _key
            break
    if _dct_hit:
        ex.aerodrome_name = _dct_hit
        ex.icao_code = None
        if ex.intent in ("out_of_scope", "general_greeting"):
            ex.intent = "airspace_lookup"

    # 2c-pre) A PUBLISHED ENR ENTITY NAMED VERBATIM IN THE RAW TEXT OVERRIDES
    #     WHATEVER THE MODEL PUT IN THE SUBJECT FIELDS.
    #
    #     Every other membership check in this function fires only when the
    #     model extracted NOTHING. That misses the dangerous case, exactly as
    #     the airspace-phrase check above already documents: the model does not
    #     fail, it SUCCEEDS at the wrong subject by mapping an ident or a
    #     waypoint onto a similar-sounding aerodrome it does know. Measured on
    #     the exhaustive Part B run:
    #
    #       "Where is ABC?"    -> AD/DNAA   (ident expanded to its aerodrome)
    #       "AKLIS"            -> AD/DNAA
    #       "POLTO"            -> AD/DNPO
    #       "GUSUS"            -> refused as Gusau (DNGU)
    #       "Where is JOS?"    -> AD/DNJO
    #
    #     Step 0b already guards the ident case, but only by inspecting
    #     ex.icao_code — when the model writes aerodrome_name="ABUJA" instead
    #     of icao_code="DNAA" the guard never fires, which is why AKW passed
    #     under two phrasings and failed under the third. Reading the RAW TEXT
    #     removes that dependency on which field the model happened to use.
    #
    #     SAFETY: fires only when the token is an exact published entity id
    #     AND is not itself an aerodrome alias. The one deliberate exception is
    #     a VOR ident (ABC, LAG, POT), which IS an aerodrome alias and IS a
    #     published navaid — routing it here is what lets resolve() see the
    #     collision and ASK, instead of silently answering as the aerodrome.
    #     Measured: none of the 214 indexed waypoints collides with an ICAO
    #     code or a city alias, so no aerodrome query can be captured here.
    _entity_hit = False
    _vor_idents = set(resolver.VOR_IDENTS.values())
    _known_raw = {} if _dct_hit else resolver.published_entities()
    # A SID is named after its end fix ("PISBA 1Q"), and that fix is a
    # published waypoint. When the model says the question is about an
    # aerodrome's SID, the SID's own words are not the subject: measured
    # 2026-11-21, "PISBA 1Q SID at Lagos" lost Lagos to waypoint PISBA here.
    _sid_words = (set(re.findall(r"[A-Z0-9]+", (getattr(ex, "sid_name", None) or "").upper()))
                  if getattr(ex, "sid_request", False) else set())
    for _tok in re.findall(r"\b[A-Za-z](?:[A-Za-z0-9]|/)*[A-Za-z0-9]\b", raw or ""):
        _up = _tok.upper()
        if _up in resolver.VALID_ICAO or _up not in _known_raw:
            continue
        if _up in _sid_words:
            continue
        if not _model_named(ex, _up):
            # A TWO-LETTER ident is also an English word ("be", "ok", "go",
            # "ma") — measured 2026-11-19: "What will the transition level be
            # at Kano?" became navaid BE with DNKN dropped. Take one only when
            # the model itself named it as the subject.
            continue
        if resolver.match_name(_up) and _up not in _vor_idents:
            continue          # an ordinary aerodrome alias — leave it alone
        if _up in _vor_idents and not resolver._ident_is_also_navaid(_up):
            # MEMBERSHIP IN published_entities() IS NOT EVIDENCE FOR A VOR IDENT.
            # That dict SEEDS every value of VOR_IDENTS as ENR_NAVAID up front
            # (resolver line 520) so an ident is recognised before the index
            # loads — it is an assumption, not a database read. Taking it as
            # proof claims idents that ENR 4.1 does not actually publish:
            # test_vor_ident_is_not_silently_converted_to_its_aerodrome caught
            # "BEB frequency"/DNBB being rewritten to aerodrome_name='BEB' with
            # the code dropped, turning a working aerodrome answer into a
            # refusal for a navaid that does not exist.
            #
            # _ident_is_also_navaid is the test that was already correct here:
            # it requires BOTH readings to be real — in VOR_IDENTS *and* an
            # indexed ENR_NAVAID — and fails closed on any lookup error. Only
            # a genuine collision gets taken away from the aerodrome.
            #
            # Tokens that are not VOR idents need no such check: their
            # membership came from list_scope_ids(), which is a real read.
            continue
        ex.aerodrome_name = _up
        ex.icao_code = None
        _entity_hit = True
        break

    if not ex.icao_code and not ex.aerodrome_name:
        known = resolver.published_entities()
        # ROUTE DESIGNATORS WITH A CATEGORY PREFIX ("A/UA604", "H/UH206",
        # "V/UV224") are checked FIRST, as a single combined token, and
        # separately from the bare-word scan below.
        #
        # The bare-word regex uses \b word boundaries, and "/" IS a word
        # boundary to \b — so it splits "A/UA604" into "A" and "UA604" as two
        # independent matches, never producing the combined string
        # "A/UA604" that is the ACTUAL database key. published_entities()
        # correctly contains "A/UA604" (after the matching resolver.py fix),
        # but nothing could ever produce that exact token to look it up with.
        #
        # Confirmed live: roughly a third of all ENR_ROUTE designators use
        # this prefixed form, and every one of them failed for this reason —
        # not because they were unrecognised, but because the token that
        # would have recognised them was never assembled from the raw text.
        prefixed = re.search(r"\b([A-Za-z])/(U?[A-Za-z]\d{1,3}[A-Za-z]?)\b",
                             raw or "")
        if prefixed:
            combined = f"{prefixed.group(1)}/{prefixed.group(2)}".upper()
            if combined in known:
                ex.aerodrome_name = combined
        if not ex.aerodrome_name:
            for tok in re.findall(r"\b[A-Za-z][A-Za-z0-9]{1,5}\b", raw or ""):
                up = tok.upper()
                if up in resolver.VALID_ICAO:
                    continue
                if not _model_named(ex, up):
                    continue      # "is it ok to land?" is not navaid OK
                if up in known:
                    ex.aerodrome_name = up
                    break

    # 2b) ...or an ENR area id literally present, if nothing else resolved.
    #     "What is DND45?" carries no aerodrome, so without this the query has
    #     no subject at all by the time it reaches resolve().
    if not ex.icao_code and not ex.aerodrome_name:
        # Search the raw text, NOT a space-stripped copy. Collapsing spaces
        # glues the id to the preceding word ("What is DND45?" ->
        # "WHATISDND45?") so the leading \b never matches and the scan finds
        # nothing. The pattern itself tolerates an internal space, which is the
        # case the strip was meant to cover.
        area = _ENR_AREA_RE.search(raw.upper())
        if area:
            ex.aerodrome_name = re.sub(r"\s+", "", area.group(0))
    # 3) explicit identity/mapping question -> ensure it resolves, never refuse
    if _MAPPING_RE.search(raw):
        if ex.intent == "out_of_scope":
            ex.intent = "icao_lookup"
        if not ex.icao_code and not ex.aerodrome_name:
            cands = resolver.match_name(raw)
            if len(cands) == 1:
                ex.icao_code = next(iter(cands))
    # 4) unmistakable chart request mislabelled as text -> force chart_retrieval
    if ex.intent in _CHART_FORCEABLE and (
            _CHART_NOUN_RE.search(raw) or _CHART_REQ_RE.search(raw)):
        ex.intent = "chart_retrieval"

    # A CLAIMED ENR ENTITY IS NOT AN UNDER-EXTRACTED AERODROME QUERY.
    # resolver.match_name() knows aerodromes only, and VOR_IDENTS is loaded
    # into its alias list, so match_name('ABC') -> {DNAA} and match_name('POT')
    # -> {DNPO}. Every step from here down uses that as evidence that a
    # subjectless query really meant one aerodrome, and writes ex.icao_code
    # from it. When 2c-pre has already claimed the subject as a published ENR
    # entity, that write is not a rescue — it is a demotion, and resolve()
    # branch 3 then answers as the aerodrome before the scope-ambiguity check
    # in branch 4 is ever reached.
    #
    # Measured on the exhaustive run: all 17 surviving ENR_NAVAID failures are
    # this, and every one of them is a VOR ident — ABC, JOS, POT, ILR, BEN,
    # ENG, GME, LAG, OSB. 2c-pre set aerodrome_name correctly; step 6c then
    # set icao_code from the same ident's aerodrome and won.
    #
    # The INTENT rescue in 6c still runs (is_known_entity already covers a
    # known entity); only the icao_code write is suppressed.
    _may_adopt_icao = not _entity_hit
    # 5) a per-aerodrome field (TAF/METAR/ATIS/hours) asked AT a named aerodrome is
    #    an aerodrome fact (AD 2.11/2.18), not a national MET/AIS policy question.
    # A RECOGNISED DIRECT ROUTING IS NOT AN AERODROME QUERY. Steps 5-6c below
    # all rescue an under-extracted query via resolver.match_name(raw), which
    # is a whole-word substring match — and a DCT pair CONTAINS an endpoint
    # that is also an aerodrome alias. Measured: match_name("Where is ABC to
    # NANOS?") -> {DNAA} and match_name("ILBAS to LAG") -> {DNMM}, so step 6c
    # would set ex.icao_code=DNAA on a pair that 2c-pre0 had already resolved
    # correctly, and resolve() branch 3 would then answer as the aerodrome
    # before branch 4 ever saw the pair. Every one of these steps exists to
    # give a SUBJECTLESS query a subject; a recognised routing already has
    # one, so they are skipped rather than allowed to overwrite it.
    if _dct_hit:
        return ex

    # STEP 5 MUST NOT RESCUE A LIVE QUESTION. This step exists for the static
    # AD 2.11 / AD 2.18 / AD 2.3 fields — "TAF validity at Lagos", "ATIS hours
    # at Kano" — which the model sometimes files as national or refuses. But
    # _AD_FIELD_AT_RE also matches "metar", so "current METAR for Kano" — a
    # live observation, correctly refused — was rewritten to aerodrome_fact and
    # answered. Confirmed in measure_intent.py.
    #
    # The veto is the model's reasoned refusal (_refusal_has_basis), not a word
    # list: "current ATIS frequency at Kano" is published AD 2.18 data and must
    # be rescued, while "current METAR for Kano" carries current_weather.
    # _enforce_scope() repeats the live check after every step regardless.
    if ex.intent in ("national_lookup", "out_of_scope") and _AD_FIELD_AT_RE.search(raw) \
            and not _refusal_has_basis(ex):
        cands = resolver.match_name(raw)
        if ex.icao_code in resolver.VALID_ICAO or len(cands) == 1:
            ex.intent = "aerodrome_fact"
            if not ex.icao_code and len(cands) == 1 and _may_adopt_icao:
                ex.icao_code = next(iter(cands))
    # 6) "how many/list runways" for a named aerodrome is runway data, never
    #    out_of_scope or a greeting.
    if _RWY_INV_RE.search(raw):
        cands = resolver.match_name(raw)
        if ex.icao_code in resolver.VALID_ICAO or ex.aerodrome_name or len(cands) == 1:
            if ex.intent in ("out_of_scope", "general_greeting", "national_lookup"):
                ex.intent = "runway_data"
            if not ex.icao_code and len(cands) == 1 and _may_adopt_icao:
                ex.icao_code = next(iter(cands))
    # 6b) (removed, car 5 D16) The words holding/letdown/missed approach sent a
    #     message to the approach-chart flow, so "Where are the runway holding
    #     points at Lagos?" got "Which approach? Tap one". The model's
    #     approach_request (6b2, below) already covers an approach's holding,
    #     letdown and missed approach, and its description now says holding on
    #     the ground is not an approach.
    # 6b2) AN APPROACH QUESTION GOES WHERE THE MODEL SAYS IT BELONGS.
    #     The word "approach" names three things in this AIP: the instrument
    #     approach (plate + AD 2.22 holding/letdown/missed), the Approach ATC
    #     unit (AD 2.18 frequency, AD 2.17 call sign) and approach minima. Only
    #     the meaning of the whole question tells them apart, so the model
    #     decides (schemas.approach_request) and this step acts on its answer.
    #     Nothing here reads the pilot's wording.
    #
    #     Confirmed live failures this replaces:
    #       "What is the ILS approach in Kano" -> AD 2.17 call sign block
    #       "Show me sokoto approach"          -> AD 2.18 tower frequency
    #     An approach procedure is never synthesised or looked up as text; its
    #     one safe destination is the plate flow, which asks type and runway.
    #
    #     approach_request is the model's dedicated answer to "which of the
    #     three?", so it wins over the general intent when they disagree —
    #     "Show me sokoto approach" came back as a frequency question. The
    #     opposite case (a real frequency question tagged 'procedure') is
    #     measured by check_approach_routing.py's controls at every aerodrome.
    #     Minima keep their own route (AD 2.22 verbatim).
    _ar = getattr(ex, "approach_request", None)
    if _ar == "procedure":
        cands = resolver.match_name(raw)
        if ex.icao_code in resolver.VALID_ICAO or ex.aerodrome_name or len(cands) == 1:
            ex.intent = "chart_retrieval"
            # The plate flow takes its type from procedure_type. The model's
            # approach_type is a fixed choice (ILS/VOR/RNAV/RNP/NDB) or null;
            # null makes clarify ASK which type rather than search for one.
            ex.procedure_type = getattr(ex, "approach_type", None)
            if not ex.icao_code and len(cands) == 1 and _may_adopt_icao:
                ex.icao_code = next(iter(cands))
    elif _ar == "unit" and ex.intent == "chart_retrieval":
        ex.intent = "frequency_retrieval"
    # 6b2-sid) A SID QUESTION GOES TO THE SID CHOICE, as an approach question
    #     goes to the approach choice. The model decides (schemas.sid_request);
    #     nothing here reads the pilot's wording. main.py asks the runway, then
    #     the SID, from the aerodrome's own AD 2.22 headings (sids.py).
    #     An approach answer wins if the model somehow set both.
    if getattr(ex, "sid_request", False) and _ar != "procedure":
        cands = resolver.match_name(raw)
        if ex.icao_code in resolver.VALID_ICAO or ex.aerodrome_name or len(cands) == 1:
            ex.intent = "chart_retrieval"
            ex.procedure_type = "SID"
            if not ex.icao_code and len(cands) == 1 and _may_adopt_icao:
                ex.icao_code = next(iter(cands))

    # 6b3) DECLARED DISTANCES ARE NEVER A CHART. Measured on the stress set
    #     (2026-10-20): 'lda at Uyo RWY 03' and 'toda at Zaria RWY 23' came
    #     back as chart_retrieval and were answered with a plate, where August
    #     answered them from the structured AD 2.13 record. Decided on the
    #     model's own subsection choice (AD 2.13), not on the wording: when the
    #     model says the answer is in AD 2.13 and no approach was asked about,
    #     a chart is the wrong destination.
    _sub = str(getattr(ex, "ad2_subsection", "") or "").upper().replace("AD", "").strip()
    if ex.intent == "chart_retrieval" and _sub == "2.13" and not _ar:
        ex.intent = "runway_data"
    # 6c) A REFUSAL needs positive evidence. If the model said out_of_scope but
    #     the query resolves to exactly one Nigerian aerodrome and the model
    #     gave no reason that puts the answer outside the AIP (live source,
    #     unpublished price, foreign place), the refusal has no basis and is
    #     overridden.
    #     Measured: 16 of 198 published fields were refused this way —
    #     "tourist office at Escravos", "Kashimbila health and sanitation",
    #     "direction distance from city at Makurdi" — every one of them static,
    #     Nigerian and published.
    #
    #     This cannot rescue a genuinely out-of-scope query: live, priced and
    #     foreign ones carry a reason (_refusal_has_basis), and a foreign
    #     airport never resolves to a DN aerodrome anyway.
    if ex.intent == "out_of_scope" and not _refusal_has_basis(ex):
        cands = resolver.match_name(raw)
        # A PUBLISHED ENR ENTITY rescues the query exactly like a matched
        # aerodrome does. Confirmed live: "Where is Kelak?" — KELAK is a real
        # ENR 3.3 route point — was refused as out_of_scope. Step 2c above had
        # ALREADY found it and set ex.aerodrome_name = "KELAK", but that fixes
        # the SUBJECT, not the INTENT: this override only ever checked
        # resolver.match_name(), which knows aerodromes only, so a query naming
        # a real waypoint, navaid, area or route point still fell through
        # refused, even though the entity had already been positively
        # identified two steps earlier in the same function.
        #
        # Still cannot rescue a genuinely out-of-scope query: live/priced
        # queries carry a reason (_refusal_has_basis), and an unpublished
        # name matches neither an aerodrome nor a known ENR entity.
        is_known_entity = (
            ex.aerodrome_name
            and ex.aerodrome_name.upper() in resolver.published_entities())
        if ex.icao_code in resolver.VALID_ICAO or len(cands) == 1 or is_known_entity:
            ex.intent = "aerodrome_fact"
            if not ex.icao_code and len(cands) == 1 and _may_adopt_icao:
                ex.icao_code = next(iter(cands))

    # 7) A follow-up the model tagged general_greeting flows on as a query, so
    #    conversation-context carry can resolve it. Decided by the model's own
    #    refers_to_previous field (car 5, D17): the regex this replaces
    #    overrode the model's greeting unless the whole message was on a short
    #    list, so "Hello Vannie", "ok thanks" and "bye" were sent down the
    #    aerodrome path.
    if ex.intent == "general_greeting" and getattr(ex, "refers_to_previous", False):
        ex.intent = "aerodrome_fact"
    return ex


_SYSTEM = (
    "You are a parameter-extraction engine for the 2026 Nigerian AIP. Extract the "
    "schema fields from the user's message. You do NOT answer questions and you do "
    "NOT use outside knowledge.\n\n"
    "GOLDEN RULE: if a specific Nigerian aerodrome is named (by city, airport name, "
    "or DN code), the question is almost certainly about that aerodrome's published "
    "data — choose an AERODROME intent and put the place in aerodrome_name (or "
    "icao_code if a DN code was typed). Do NOT route an aerodrome's own data to "
    "airspace_lookup or national_lookup.\n"
    "ONE EXCEPTION: charges and fees. GEN 4 publishes one national schedule "
    "(landing, parking, passenger service, cargo, en-route, terminal "
    "navigation), not a schedule per aerodrome — so a charges question is "
    "national_lookup with gen4_charge set, even when an aerodrome is named "
    "('landing fee at Kano').\n\n"
    "The AIP publishes STATIC aeronautical data. IN SCOPE intents:\n"
    "- frequency_retrieval: any radio frequency at an aerodrome — Tower, Ground, "
    "Approach/Radar, ATIS, Director, Emergency.\n"
    "- runway_data: runway length/width/surface, PCN/PCR, bearings, slope, declared "
    "distances (TORA/TODA/ASDA/LDA).\n"
    "- aerodrome_fact: ANY other aerodrome (AD 2.x) fact — aerodrome elevation, "
    "reference temperature, magnetic variation, taxiway widths, apron/stands, RFFS "
    "(fire) category, fuel/oil types, de-icing, repair/handling facilities, hangar, "
    "hours of operation, customs/immigration, removal of disabled aircraft, "
    "transition altitude, VOR/DME and ILS identifiers and frequencies, the runway "
    "in use (AD 2.22.2 publishes a runway-in-use statement for every aerodrome — "
    "set ad2_subsection 2.22).\n"
    "- procedure_lookup: STAR text, approach and take-off minima, and the "
    "AD 2.22 procedures that are NOT an instrument approach or a SID (radar, "
    "VFR, runway in use, noise abatement, emergency). An aerodrome's APPROACH "
    "PROCEDURE(S) — the instrument approach, its holding, letdown or missed "
    "approach — and its SIDs are NOT procedure_lookup: they are "
    "chart_retrieval (below).\n"
    "- chart_retrieval: the user wants to SEE a chart/plate. Covers ILS, RNAV, "
    "RNAV(GNSS), RNP, VOR, NDB, SID/departure, STAR/arrival, aerodrome, "
    "parking/docking/stand, obstacle, terrain, area, and en-route charts. Verbs like "
    "show/pull/display/'plate for'/'chart for' signal this, as does naming a plate "
    "type even without a verb ('the RNAV (GNSS) approach for Kano').\n"
    "  AN INSTRUMENT APPROACH at an aerodrome is chart_retrieval with "
    "approach_request='procedure': 'what is the approach in Kano', 'what is "
    "the ILS approach in Kano', 'approach plate for Sokoto', 'how do I fly the "
    "approach into Yola', 'approach procedures in Sokoto', 'what is Sokoto "
    "approach procedures', 'instrument approach procedure for Kano', "
    "'missed approach procedure at Ilorin', 'holding procedure for the Abuja "
    "ILS'. Each published approach has its own holding, letdown and missed "
    "approach, for one type and one runway, so these are never answered as "
    "one block of AD 2.22 text. Set approach_type to the type named, or null; "
    "Vannie then asks which type and runway and sends the plate with that "
    "approach's own procedures.\n"
    "  A message that ONLY names an aerodrome and asks nothing about it — "
    "'Kano', 'Lagos airport', 'DNMM', 'DNAA', 'tell me about Sokoto' — sets "
    "aerodrome_overview=true (intent aerodrome_fact, every other field "
    "null): Vannie sends the same summary card for every aerodrome. If "
    "anything at all is asked (a frequency, runways, a chart, the ICAO "
    "code, where it is), aerodrome_overview is false. A four-letter code "
    "typed on its own ('DNAA', 'DNKN?') asks nothing: it is "
    "aerodrome_overview=true, NOT icao_lookup — the card's first line gives "
    "the name and the code anyway.\n"
    "  A STANDARD INSTRUMENT DEPARTURE (SID) at an aerodrome is chart_retrieval "
    "with sid_request=true: 'SID Lagos', 'Lagos SIDs', 'what are the "
    "departures from Abuja', 'SID for runway 18R at Lagos', 'IBA 1Q "
    "departure'. Set sid_name only when one SID is named, and runway when a "
    "runway is named. Each SID is for one runway, so Vannie asks the runway, "
    "then the SID, and sends that one SID. Take-off minima, the departure "
    "frequency and STARs are not a SID request.\n"
    "  An approach TYPE before 'approach' always means the procedure: 'Abuja "
    "VOR approach', 'Kano ILS approach', 'RNP approach Gombe' are "
    "chart_retrieval, approach_request='procedure', with that approach_type — "
    "never the ATC unit, and never a choice.\n"
    "  A place name followed by 'approach' with no type ('Sokoto approach', "
    "'what is Sokoto approach', 'Show me Sokoto approach') is the Approach ATC "
    "UNIT, like 'Sokoto Tower': frequency_retrieval with "
    "approach_request='unit' (Vannie separately offers the pilot the plate as "
    "a choice). So is a question that asks for a frequency, call sign or how "
    "to contact it ('Sokoto approach frequency', 'frequency of Kano "
    "Approach', 'what frequency is Lagos Approach on'). But a plate or "
    "chart asked for anywhere in the message makes it the procedure, even "
    "straight after 'X approach': 'Sokoto approach plate', 'Kano approach "
    "chart', 'Port Harcourt approach plate' are chart_retrieval with "
    "approach_request='procedure', never the unit.\n"
    "  Approach or landing MINIMA are procedure_lookup with "
    "approach_request='minima'. Approach RADAR control and radar procedures "
    "are procedure_lookup with approach_request null — they are not an "
    "instrument approach.\n"
    "  DECLARED DISTANCES (TORA, TODA, ASDA, LDA) are runway data (AD 2.13), "
    "NEVER chart_retrieval, even when a runway is named: 'lda at Uyo RWY 03', "
    "'toda at Zaria RWY 23'.\n"
    "- icao_lookup: a pure name<->code mapping that the message ASKS for, e.g. "
    "'what city is DNAA?', 'what is DNBC?', 'ICAO code for Port Harcourt?'. "
    "Fill icao_code or aerodrome_name. A bare code with no question ('DNAA') is "
    "not icao_lookup; it is aerodrome_overview (above).\n"
    "- airspace_lookup (ENR): FIR/UIR/TMA/CTR limits, airways/routes, waypoints, "
    "prohibited/restricted/danger areas, en-route navaids, cruising levels. Use ONLY "
    "for airspace itself, not an aerodrome's own data. When the query NAMES a "
    "specific FIR/TMA/SECTOR (\"Abuja TMA\", \"Kano FIR\", \"Kano East Sector\"), put "
    "the FULL phrase — place name AND the airspace-type word (TMA/FIR/SECTOR) — "
    "in aerodrome_name VERBATIM. Do NOT drop \"TMA\"/\"FIR\"/\"SECTOR\" as if it were "
    "filler, and do NOT treat the city name alone as identifying the aerodrome — "
    "\"Kano East Sector\" is en-route airspace, never the Kano aerodrome, even "
    "though \"Kano\" also names an aerodrome elsewhere in this AIP.\n"
    "- national_lookup (GEN): nationwide policy — aerodrome and air navigation "
    "charges (GEN 4: also set gen4_charge), MET service policy/TAF validity, SAR "
    "organisation, AIS, the AIP's publishing authority, abbreviations.\n\n"
    "IMPORTANT — these only SOUND out-of-scope but are STATIC AIP data and are IN "
    "SCOPE: 'reference temperature' (AD 2.2, not live weather), 'TAF validity / trend "
    "issuance interval' (MET service policy), aerodrome 'elevation'/'how high', ATIS, "
    "de-icing and repair facilities, taxiway widths, hours of operation, the runway "
    "in use. Casual or "
    "terse phrasing ('abuja twr freq', 'how high is abuja', 'longest rwy lagos') is "
    "still IN SCOPE — classify it normally.\n\n"
    "OUT OF SCOPE is a POSITIVE classification, not a leftover bucket. Before you "
    "may answer out_of_scope, one of these four must be true. Check them "
    "explicitly:\n"
    "  (a) LIVE — the ANSWER is a state that changes from day to day and is "
    "promulgated by NOTAM, ATIS, METAR or a controller, so the AIP cannot hold "
    "it: whether a runway, taxiway, aerodrome, navaid or facility is open, "
    "closed, serviceable, usable or restricted at the moment; active NOTAMs; "
    "a weather observation (METAR, the wind, QNH right now); a clearance or "
    "instruction for a particular flight; a slot, delay or flight status.\n"
    "      WORDS DO NOT MAKE A QUESTION LIVE. The AIP holds information of "
    "lasting character, true until the next amendment. 'Now', 'current', "
    "'currently', 'today', 'tonight', 'at the moment', 'latest' or 'live' "
    "attached to a published fact still asks for the published fact: 'what is "
    "Lagos tower frequency now', 'current ATIS frequency at Kano', 'Abuja "
    "transition altitude today', 'Lagos tower hours today', 'the current "
    "landing fee', 'which AIRAC amendment is this AIP on' — all IN SCOPE. A "
    "question that only names a topic or published field ('fuel spillage at "
    "Yola', 'removal of disabled aircraft at Kano') asks for the AIP entry, "
    "not for an incident happening now — IN SCOPE. The runway in use is IN SCOPE, with or without such a "
    "word: every aerodrome's AD 2.22.2 publishes a runway-in-use statement, "
    "and that statement is the answer. Standing rules are IN SCOPE too: 'ATC "
    "clearance requirements for VFR flights at Lagos' (AD 2.22), flight plan "
    "filing procedures (ENR 1.10).\n"
    "  (b) MONEY — the user wants a price the AIP does NOT publish: the price "
    "of fuel, a handling agent's quote, a ticket. Aerodrome and air navigation "
    "CHARGES ARE published in GEN 4 — landing, parking, passenger service, "
    "en-route, terminal navigation — and are IN SCOPE (national_lookup, set "
    "gen4_charge).\n"
    "  (c) PLACE — the airport is OUTSIDE Nigeria.\n"
    "  (d) NOT AN AIP QUESTION — a request to DO something rather than look "
    "something up: book or change a flight, a flight's departure time, a "
    "ticket, a hotel booking (reason planning_or_flow).\n"
    "Any ONE of these being YES means out_of_scope, and (c) is decisive on its "
    "own: if the airport is not Nigerian, answer out_of_scope no matter how "
    "ordinary the question is — 'ILS frequency at Heathrow' and 'runway length "
    "at JFK' are both out_of_scope, because this AIP covers Nigeria only. "
    "Likewise (a): 'current METAR', 'the wind at Abuja' and 'weather now' are "
    "observations taken at this moment, which the AIP does not publish; 'is "
    "runway 18R open right now', 'can I use 18R at Lagos tonight' and 'is "
    "Lagos tower open now' ask the present state of a runway or unit, which "
    "is a NOTAM matter.\n"
    "If all three are NO, you MUST NOT answer out_of_scope, however "
    "un-aeronautical the topic sounds. The AIP publishes a great deal that does "
    "not sound like aviation, and all of it is IN SCOPE: bus and taxi "
    "transportation (AD 2.5), tourist offices, hotels, restaurants and banks "
    "(AD 2.5), health and sanitation (AD 2.3), direction and distance from the "
    "city (AD 2.2), snow/rain clearance priorities and seasonal availability "
    "(AD 2.7), landing-forecast type and issuance interval (AD 2.11), medical "
    "facilities (AD 2.5). Asking WHICH of these a Nigerian aerodrome publishes "
    "is always an aerodrome_fact.\n"
    "Note the difference LIVE makes: 'landing forecast for Zaria' is the "
    "published forecast TYPE (AD 2.11, in scope); 'current METAR for Zaria' is "
    "an observation happening now (out of scope). 'Clearance priorities for "
    "Minna' is AD 2.7 snow/rain clearance (in scope); 'clearance to land at "
    "Minna' is ATC (out of scope).\n\n"
    "needs_live_source: answer it for EVERY question, in scope or not. True "
    "exactly when (a) LIVE above is YES — the answer can only come from a NOTAM, "
    "ATIS, a weather report or a controller. False for every published fact, "
    "whatever words the question uses. Decide on what the answer is, not on a "
    "word in the question.\n\n"
    "When you answer out_of_scope, or set needs_live_source true, you MUST also set "
    "out_of_scope_reason. The "
    "test is PERMANENCE: the AIP publishes information of lasting character, "
    "what stays true until the next "
    "amendment; only a state that changes from day to day is somebody else's "
    "to publish. A runway's dimensions are AIP; whether that runway is open this "
    "afternoon is a NOTAM. Pick the reason the question actually turns on:\n"
    "  transient_status - whether a runway, taxiway, aerodrome, navaid or "
    "facility is open/closed/serviceable/usable/restricted at the moment, works "
    "in progress, active NOTAMs. NOT the runway in use (published, AD 2.22.2).\n"
    "  current_weather - an observed or forecast weather VALUE: a METAR, SPECI "
    "or TAF report, the wind, visibility, ceiling or QNH right now.\n"
    "  atc_clearance - a clearance or instruction for a particular flight, "
    "which only a controller can give.\n"
    "  planning_or_flow - a slot, delay, flight status or schedule for a "
    "particular flight.\n"
    "  charges - a price the AIP does NOT publish (fuel price, handling quotes).\n"
    "  outside_nigeria - an aerodrome or airspace outside Nigeria.\n"
    "  other - out of scope for none of the above reasons.\n"
    "This reports a reason for a decision you have ALREADY made. It does NOT "
    "widen out_of_scope: everything listed as IN SCOPE above stays in scope, "
    "with out_of_scope_reason null.\n\n"
    "ICAO: only set icao_code if the user literally typed a 4-letter 'DN' code; never "
    "infer a code from a name — put the name verbatim in aerodrome_name. For an "
    "airspace_lookup naming a specific FIR/TMA/SECTOR, aerodrome_name is the FULL "
    "airspace phrase (see above), not the aerodrome the place name might otherwise "
    "identify.\n\n"
    "filter_part is a coarse hint: AD for aerodrome data, ENR for airspace, GEN for "
    "national."
)


# THE PUBLISHED AERODROMES, given to the model as data (2026-11-22).
# gpt-6-luna refused "Bonny VOR approach" and "Approach procedures in Forcados"
# as out of scope (and on 19 Nov "RNAV approach for Escravos/Forcados"), and
# did not recognise "Bebi", "Soku", "PHSIA" or "Gbaran Ubie" as aerodromes at
# all: small Niger Delta and oil-industry fields it knows nothing about. The
# list comes from resolver.AERODROMES, the same table every lookup uses. It is
# not a wording rule — the model still decides what is asked; it is only told
# which places this AIP publishes. Placed just before the ICAO rule, which
# still applies (a name goes in aerodrome_name, never an inferred code).
#
# THE THREE UNPUBLISHED NAMESAKES (car 5, 1 Dec). The resolver refuses Port
# Harcourt NAF Base, Kaduna Military and Old Bauchi when aerodrome_name holds
# the full name, but the model wrote only the city for "NAF Base Port Harcourt
# elevation", "fuel at the NAF base in Port Harcourt" and "Old Bauchi airstrip
# elevation" (check_places 20/23), so they were answered as DNPO and DNBC. The
# model is told these places exist and to keep their full name: data, like
# the 40 names above; it decides which place was meant, not a word rule.
def _aerodrome_roster() -> str:
    names = "; ".join(resolver.aerodrome_full_name(c) or c
                      for c in sorted(resolver.AERODROMES))
    others = ", ".join(resolver.UNPUBLISHED_LABELS[c] for c in sorted(resolver.UNPUBLISHED_LABELS))
    # The AD 2-DNXX-1 airstrips (airstrips.py), as data like the 40 above.
    # Measured 1 Dec: gold G-DNXX-03 "Kontagora airstrip coordinates" was
    # refused out_of_scope — the model had never heard of Kontagora, and the
    # 6c rescue only knows the 40 published aerodromes. Old Bauchi is named
    # in the line above already.
    strips = ", ".join(a["names"][0].title() for k, a in sorted(airstrips.AIRSTRIPS.items())
                       if k not in {resolver.UNPUBLISHED_LABELS[c].lower()
                                    for c in resolver.UNPUBLISHED_LABELS})
    # An airstrip whose printed state is also a published aerodrome name.
    # Measured 2 Dec: 'Azare Bauchi runway surface' came back name='Bauchi'
    # (DNBC's runway for Azare's question) once in 36 after the line above.
    named_here = {resolver.UNPUBLISHED_LABELS[c].lower() for c in resolver.UNPUBLISHED_LABELS}
    pairs = [f"{a['names'][0].title()} ({a['state']})"
             for k, a in sorted(airstrips.AIRSTRIPS.items())
             if k not in named_here
             and any(a["state"].lower() in names for names in resolver.AERODROMES.values())]
    clash = (", ".join(pairs[:-1]) + " and " + pairs[-1] + " are") if len(pairs) > 1 \
        else (pairs[0] + " is" if pairs else "")
    return ("THE 40 AERODROMES THIS AIP PUBLISHES. Every one is in Nigeria and IN "
            "SCOPE, however small or unfamiliar — oil-industry fields, airstrips "
            "and heliports included: " + names + ". A message naming one of these "
            "never meets (c). A message that is ONLY one of these names "
            "('Bebi', 'Soku', 'PHSIA') is aerodrome_overview=true.\n"
            "NOT IN THAT LIST: " + others + ". Each is a DIFFERENT aerodrome from "
            "the published one in the same city. When a message names one of them, "
            "in any wording or word order, put its name exactly as written here in "
            "aerodrome_name — never the city alone.\n"
            "ALSO IN NIGERIA, printed in this AIP only as one row each in its list "
            "of airstrips and private aerodromes (AD 2-DNXX-1): " + strips + ". "
            "Each is IN SCOPE and never meets (c), however unfamiliar: classify a "
            "question about one exactly as for a published aerodrome, with its "
            "name in aerodrome_name. " + clash + " each printed with a state "
            "that is also a published aerodrome. A message naming the airstrip, "
            "with or without its state, in any word order, is about the "
            "AIRSTRIP: put the airstrip's name in aerodrome_name — never the "
            "state alone.\n\n")


_ICAO_RULE = "ICAO: only set icao_code if the user literally typed"
assert _SYSTEM.count(_ICAO_RULE) == 1
_SYSTEM = _SYSTEM.replace(_ICAO_RULE, _aerodrome_roster() + _ICAO_RULE)


# THE ENR 4.1 NAVAIDS, given to the model as data (2026-11-25), like the
# aerodrome roster above. The first gold run (444 rows from the PDF) found 11 of
# 12 two-letter NDB/locator questions failing: "EK NDB position" and the IL,
# JS, KC, MA locators were refused as out of scope, BA/JJ/AO/OK/GO got "Which
# aerodrome?". The model has never heard of these idents, so it neither named
# them nor kept them in scope, and _model_named() rightly refuses to take a
# two-letter word from the raw text on its own. Copied from ENR 4.1 (AIRAC
# AMDT 03/2026, pages ENR 4.1-1 to -3): regenerate with each AIRAC (car 3).
ENR_NAVAIDS = (
    ("ABC", "VOR/DME", "Abuja"), ("AK", "locator", "Akure"),
    ("ANU", "DVOR/DME", "Anambra"), ("SAB", "VOR/DME", "Asaba"),
    ("BA", "locator", "Bauchi"), ("IBS", "LLZ", "Bayelsa"),
    ("BEN", "VOR/DME", "Benin"), ("BE", "locator", "Benin"),
    ("BDA", "VOR/DME", "Bida"), ("CAL", "VOR/DME", "Calabar"),
    ("EK", "NDB", "Eket"), ("ENG", "VOR/DME", "Enugu"),
    ("ESC", "NDB", "Escravos"), ("GB", "VOR/DME", "Gboko"),
    ("GME", "VOR/DME", "Gombe"), ("GO", "NDB", "Gombe"),
    ("IBA", "VOR/DME", "Ibadan"), ("ILR", "DVOR/DME", "Ilorin"),
    ("IL", "locator", "Ilorin"), ("JOS", "DVOR/DME", "Jos"),
    ("JS", "locator", "Jos"), ("KDA", "VOR/DME", "Kaduna"),
    ("KUA", "VOR", "Kaduna"), ("KC", "locator", "Kaduna"),
    ("JJ", "locator", "Kainji"), ("KAN", "DVOR/DME", "Kano"),
    ("AO", "NDB", "Kano"), ("KAT", "DVOR/DME", "Katsina"),
    ("KIS", "VOR/DME", "Kishi"), ("LAG", "DVOR/DME", "Lagos"),
    ("MIU", "DVOR/DME", "Maiduguri"), ("MA", "locator", "Maiduguri"),
    ("MNA", "VOR/DME", "Minna"), ("OK", "NDB", "Okitipupa"),
    ("OSB", "VOR", "Osubi"), ("OWR", "VOR/DME", "Owerri"),
    ("POT", "DVOR/DME", "Port Harcourt"), ("SOK", "VOR/DME", "Sokoto"),
    ("AKW", "VOR/DME", "Uyo"), ("YOL", "VOR/DME", "Yola"),
    ("ZA", "locator", "Zaria"),
)


def _navaid_roster() -> str:
    rows = "; ".join(f"{i} {t} {st}" for i, t, st in ENR_NAVAIDS)
    return ("THE EN-ROUTE NAVAIDS THIS AIP PUBLISHES (ENR 4.1; ident, type, "
            "station): " + rows + ". A question about one of these navaids — its "
            "frequency, position or coordinates, hours, or where it is — is "
            "airspace_lookup with the ident, exactly as listed, in aerodrome_name. "
            "It is published AIP data and IN SCOPE, never out_of_scope. A "
            "TWO-LETTER ident is that navaid only when the message uses it as "
            "one: beside a navaid word (NDB, locator, L, VOR, DME) or as the thing "
            "whose frequency or position is asked ('EK NDB position', 'frequency "
            "of the KC locator', 'where is the OK NDB'). In ordinary English it is "
            "just a word and names nothing: 'what will the transition level BE at "
            "Kano', 'is it OK to land at Lagos', 'GO around'.\n\n")


_SYSTEM = _SYSTEM.replace(_ICAO_RULE, _navaid_roster() + _ICAO_RULE)


def _extraction_messages(user_text: str):
    """The messages sent to the extraction model.

    prompts_v2 (EXTRACTION_PROMPT=v2) was measured worse than this prompt on
    every check on 2026-10-21 and has been removed: for gpt-4o-mini, a rule
    stated in the system prompt with examples is followed more reliably than
    the same rule stated only in a schema field description."""
    return [{"role": "system", "content": _SYSTEM},
            {"role": "user", "content": user_text[:2000]}]


def _model_named(ex, token: str) -> bool:
    """May a word of the pilot's raw text be taken as the subject?

    Tokens of three or more characters: yes — that is the measured fix for
    entities the model put in the wrong field. A two-letter token: only when
    the model's own extraction already named it, because two-letter navaid
    idents (BE, GO, OK, MA, IL, ...) are ordinary English words. The model
    decides; the raw text never overrides it with a two-letter word."""
    if len(token) > 2:
        return True
    named = {(ex.aerodrome_name or "").strip().upper(), (ex.icao_code or "").strip().upper()}
    return token.upper() in named


def extract_query_parameters(user_text: str) -> Optional[AIPQueryExtraction]:
    """Returns the parsed parameters, or None if extraction fails (caller abstains)."""
    try:
        response = retry_call(
            client.beta.chat.completions.parse,
            model=config.EXTRACTION_MODEL,
            messages=_extraction_messages(user_text),
            response_format=AIPQueryExtraction,
            **config.model_params(config.EXTRACTION_MODEL, "extraction"),
        )
        return _backstop(response.choices[0].message.parsed, user_text)
    except Exception as e:  # noqa: BLE001 — never let an LLM/API hiccup crash the request
        if type(e).__name__ == "DataUnavailable":
            raise                 # main says "couldn't reach the database", not "not found"

        log.exception("extraction failed")
        return None


def get_embedding(text: str) -> Optional[list]:
    """Embeds the full query. Returns None on failure (caller abstains)."""
    cleaned = text.strip().replace("\n", " ")
    if not cleaned:
        return None
    try:
        response = retry_call(client.embeddings.create,
                              input=[cleaned], model=config.EMBEDDING_MODEL)
        return response.data[0].embedding
    except Exception:  # noqa: BLE001
        log.exception("embedding failed")
        return None
