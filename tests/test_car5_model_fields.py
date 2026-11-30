"""Car 5 — the model's fields decide routing, not the wording (audit
principle 3). Each test failed on the code before its step."""
import inspect
import re

import main
from schemas import AIPQueryExtraction


def _process_src():
    return inspect.getsource(main.process)


def test_d18_enroute_and_sar_are_model_fields():
    fields = AIPQueryExtraction.model_fields
    assert fields["enroute_chart_request"].default is False
    assert fields["sar_request"].default is False
    # The trap words are named in the descriptions, as data the model reads.
    assert "firefighting" in fields["enroute_chart_request"].description
    assert "RESCUE AND FIRE FIGHTING" in fields["sar_request"].description


def test_d18_no_substring_decides_fir_or_sar_charts():
    src = _process_src()
    assert '"fir" in ql' not in src and '"en-route" in ql' not in src
    assert not re.search(r"\\\\brescue\\\\b", src)
    assert src.count('getattr(ex, "enroute_chart_request", False)') == 2
    assert 'is_sar = bool(getattr(ex, "sar_request", False))' in src


def test_d18_check_scripts_mirror_the_bot():
    import pathlib
    root = pathlib.Path(main.__file__).parent
    for name in ("checks/harness.py", "checks/e2e.py"):
        text = (root / name).read_text()
        assert '"fir" in ql' not in text, name
        assert "enroute_chart_request" in text, name


def test_d17_the_model_decides_what_is_a_greeting():
    import agent
    assert not hasattr(agent, "_REAL_GREETING_RE")
    src = inspect.getsource(agent._apply_corrections)
    assert '"general_greeting" and not' not in src
    assert 'getattr(ex, "refers_to_previous", False)' in src
    assert AIPQueryExtraction.model_fields["refers_to_previous"].default is False
    desc = AIPQueryExtraction.model_fields["intent"].description
    for example in ("'Hello Vannie'", "'ok thanks'", "'can you list them?'"):
        assert example in desc


def test_d16_holding_words_no_longer_force_the_approach_flow():
    """Step 6b removed. The approach_request description is unchanged: a
    paragraph about ground holding, tried first, moved 7 "What is the
    approach in X" questions to the Approach unit (473/480, 29 Nov)."""
    import agent
    assert not hasattr(agent, "_APPROACH_PROC_RE")
    src = inspect.getsource(agent._apply_corrections)
    assert "_APPROACH_PROC_RE" not in src


def test_d9_no_branch_routes_by_the_previous_questions_words():
    """D9: "Kano magnetic variation" then "what about the tower frequency?"
    went to AD 2.2 — _AERODROME_DATA_RE read the joined follow-up text."""
    assert not hasattr(main, "_AERODROME_DATA_RE")
    src = _process_src()
    assert ".search(follow_query)" not in src
