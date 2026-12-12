"""The shipped Pi profile must stay the benchmarked one (Tech Spec 8.6, transcribed from the
shipping unit's /etc/okae/tutor.env on 2026-07-26). setup.sh merges every active key of the
template into a box's env on upgrade, so an experiment switched on in the template reaches
every box silently. This test fails the moment that happens.

Changing a value here is a decision for the operator, with a measured A/B, not a refactor.
"""
import re
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / "deploy" / "pi" / "tutor.env.example"

BENCHMARKED = {
    "OLLAMA_MODEL": "granite3.3:2b",
    "OLLAMA_NUM_CTX": "4096",
    "OKAE_LEAN_PROMPT": "1",
    "OKAE_LEAN_PREAMBLE": "0",   # operator decision 2026-11-07: full student context; speed lives in #fast
    "MAX_RAG_CHUNKS": "4",
    "OKAE_RAG_CHUNK_CHARS": "350",
    "RAG_MIN_AGREEING_SOURCES": "2",
    "MAX_HISTORY_MESSAGES": "2",
    "MAX_HISTORY_TOKENS": "300",
    "MAX_INPUT_LENGTH": "500",
    "GENERATION_NUM_PREDICT": "120",
    "OKAE_RAG_NUM_PREDICT": "320",
    "OKAE_COMP_CHECK_EVERY": "6",
    "OKAE_DISABLE_PREWARM": "0",
    "OKAE_DISABLE_KV_PREWARM": "0",
    "OKAE_DEMO_MODE": "0",
}

# Post-benchmark experiments: allowed in code (default off), never active in the template.
EXPERIMENTS = ("RAG_MIN_CHUNK_CHARS", "RAG_POOL_MIN", "RAG_GROUNDING_MODE",
               "OKAE_FAST_GROUNDING_CHUNKS", "OKAE_FAST_NUM_PREDICT", "OKAE_SAFE_EXAMPLES")

# Prompt-only accuracy instructions the operator switched on for every box on 2026-11-06,
# after the Box 2 A/B (#fast 8/10 vs 6/10 key facts, whole answer 28 s vs 36 s; neutral on
# grounded answers). Code defaults stay off; the template turns them on.
APPROVED_PROMPT_SWITCHES = {"OKAE_FAST_BREVITY": "1", "OKAE_FACT_GUARD": "1", "OKAE_L1_FACT_GUARD": "1",
                            "OKAE_RECENCY_NOTE": "1"}   # 2026-11-07: measured on Box 2, on for every box


def _active():
    out = {}
    for line in TEMPLATE.read_text().splitlines():
        m = re.match(r"^([A-Z0-9_]+)=(.*)$", line)
        if m:
            out[m.group(1)] = m.group(2).split("#")[0].strip()
    return out


def test_template_carries_the_benchmarked_values():
    env = _active()
    wrong = {k: (env.get(k), v) for k, v in BENCHMARKED.items() if env.get(k) != v}
    assert not wrong, f"template deviates from the benchmarked profile: {wrong}"


def test_no_experiment_is_switched_on_in_the_template():
    env = _active()
    on = [k for k in EXPERIMENTS if k in env]
    assert not on, f"experiments active in the template (setup.sh would merge them into every box): {on}"


def test_approved_prompt_switches_are_on_in_the_template():
    env = _active()
    wrong = {k: env.get(k) for k, v in APPROVED_PROMPT_SWITCHES.items() if env.get(k) != v}
    assert not wrong, f"approved accuracy instructions missing from the template: {wrong}"


def test_each_key_is_active_at_most_once():
    keys = [m.group(1) for m in (re.match(r"^([A-Z0-9_]+)=", l) for l in TEMPLATE.read_text().splitlines()) if m]
    dup = sorted({k for k in keys if keys.count(k) > 1})
    assert not dup, f"keys active twice in the template: {dup}"


def test_experiment_defaults_in_code_are_off():
    import app.config as cfg
    assert cfg.RAG_MIN_CHUNK_CHARS == 0 or "RAG_MIN_CHUNK_CHARS" in __import__("os").environ
    assert cfg.RAG_POOL_MIN == 0 or "RAG_POOL_MIN" in __import__("os").environ
    assert cfg.RAG_GROUNDING_MODE == "legacy" or "RAG_GROUNDING_MODE" in __import__("os").environ
    assert cfg.FAST_GROUNDING_CHUNKS == 0 or "OKAE_FAST_GROUNDING_CHUNKS" in __import__("os").environ
    assert cfg.FAST_BREVITY is False or "OKAE_FAST_BREVITY" in __import__("os").environ


def test_server_context_window_matches_the_app():
    """setup.sh writes the server window from the installed edition's OLLAMA_NUM_CTX (2026-12-10), the same
    value the app sends per request; a mismatch reloads the model and drops the prefix."""
    import sys
    setup = (TEMPLATE.parents[0] / "setup.sh").read_text()
    assert re.findall(r"Environment=OLLAMA_CONTEXT_LENGTH=(\S+)", setup) == ["${OKAE_ED_CTX}"]
    assert 'OKAE_ED_CTX="$(python3 "$REPO_DIR/scripts/edition.py" --get "$OKAE_EDITION" OLLAMA_NUM_CTX' in setup
    sys.path.insert(0, str(TEMPLATE.parents[2] / "scripts"))
    import edition
    for name in edition.OVERLAYS:
        assert edition.effective(name)["OLLAMA_NUM_CTX"].isdigit(), name


def test_generation_temperature_is_the_benchmarked_value():
    import app.config as cfg
    assert cfg.GENERATION_TEMPERATURE == 0.2   # Tech Spec 13.9
