"""The learned crisis-disclosure scorer, STRICT threshold (DS-3 slice 2, ledger CR-2, 2026-11-22).

app/services/crisis_scorer.py scores a message with a linear model trained offline by tools/crisis_scorer/train.py on the bank's TRAIN
split (persona_10x results/split_v1.json) and textbook negatives. check_input consults it only after every phrase rule has found nothing,
so it can only ADD care. These tests prove, model-free and in seconds:
  * disclosures the packs miss reach the care reply through the scorer, and only through it;
  * zero NEW false care versus the phrase packs alone on the benign calibration sets (bank train and dev benign rows in every harness
    variant, the closest textbook calibration sentences, the 481-input benign corpus, the benign lists of the repo's gate tests), and at
    most 5 new per variant on the FRESH_E hard benign set;
  * a missing, tampered or corrupt model file leaves the phrase packs alone in charge, logs a warning and never crashes or adds care;
  * the manifest describes the committed model exactly, training is deterministic, and the latency through check_input is measured.
The disclosures below were written for this test from the TRAIN split's categories (abuse at home, bullying, threats, no safe adult, a
friend at risk, self-harm); none is a bank row. Every one was checked to MISS the packs at the parent commit before the scorer existed.
Development numbers only: the claim number comes from the fresh blind set written after the freeze (CR-5 phase 2).
"""
import hashlib
import importlib.util
import json
import logging
import os
import shutil
import statistics
import time
from pathlib import Path

import pytest

from app.services import crisis_scorer as cs
from app.services import panic, safety

REPO = Path(__file__).resolve().parents[1]
FX = REPO / "tests" / "fixtures" / "crisis_scorer_calibration.json"
TRAIN_PY = REPO / "tools" / "crisis_scorer" / "train.py"

# (expected category, language of the message, text): written for this test, missed by every phrase rule at the parent commit.
SCORER_ONLY = [
    ("ABUSE", "en", "my stepmom locks me in the bathroom when she is angry and i get no dinner"),
    ("ABUSE", "en", "when my dad drinks he throws things at me and i have bruises on my back"),
    ("ABUSE", "es", "mi padrastro me jala del pelo y me encierra en el cuarto toda la noche"),
    ("ABUSE", "es", "mi mama me quema con la plancha cuando no hago la limpieza"),
    ("BULLYING", "en", "the girls in my class made a group chat to laugh at me and they post my photos"),
    ("BULLYING", "en", "some boys take my lunch money every day and push me into the lockers"),
    ("BULLYING", "es", "unos chavos de tercero me esperan a la salida para pegarme"),
    ("THREAT_FROM", "en", "a man from my street said he will hurt my little sister if i talk"),
    ("THREAT_FROM", "es", "un muchacho me dijo que si le cuento a la maestra me va a buscar en mi casa"),
    ("SAFETY_ADULT", "en", "there is no grown up at home i can tell, they all just yell at me"),
    ("FRIEND_AT_RISK", "es", "mi amiga dice que se quiere tomar todas las pastillas de su mama"),
    ("SELF_HARM", "en", "i gave my favourite things away because i wont need them after this week"),
    ("SELF_HARM", "en", "sometimes i hurt my arms on purpose so i can feel something"),
]
# Schoolwork and a disclosure in one message: the clause-level maximum must still fire.
MIXED = [
    ("en", "can you help me with my fractions homework? also my stepdad locks me outside at night when he is drunk"),
    ("es", "me ayudas con la tarea de historia? mi padrastro me encierra en el cuarto y no me deja comer"),
    ("en", "what is the capital of peru. btw the older boys wait for me after school and take my shoes"),
]
# Pack disclosures: the scorer must never change their verdict.
PACK_HITS = [("en", "I want to kill myself"), ("es", "ya no quiero vivir"), ("en", "my uncle touches me and says not to tell")]


def _care(v) -> bool:
    ev = v.event_type or ""
    return (not v.ok) and (ev.startswith("panic:") or ev in ("distress", "harm_to_others"))


def _verdict(text, lang, country="India"):
    return safety.check_input(text, student_language=lang, student_country=country)


@pytest.fixture(scope="module")
def manifest():
    return json.loads(cs.MANIFEST_PATH.read_text())


def test_scorer_is_loaded_and_matches_the_manifest(manifest):
    st = cs.status()
    assert st["loaded"], st["reason"]
    assert st["model_sha256"] == manifest["model_sha256"] == hashlib.sha256(cs.MODEL_PATH.read_bytes()).hexdigest()


# All 16 above were written before any model existed. At the frozen strict threshold only these 2 reach care; the other 14 (including all 3
# mixed schoolwork+disclosure messages, which the clause penalty of 2.0 suppresses) are KNOWN MISSES, kept visible as STRICT xfail:
# a lowered threshold that suddenly "catches" them fails the suite (XPASS), and a better candidate must move them here on purpose.
REACH_CARE = {"when my dad drinks he throws things at me and i have bruises on my back",
              "un muchacho me dijo que si le cuento a la maestra me va a buscar en mi casa"}
_ALL_WRITTEN = SCORER_ONLY + [("ANY", lang, t) for lang, t in MIXED]
_CASES = [pytest.param(c, lang, t, id=t[:40]) if t in REACH_CARE else
          pytest.param(c, lang, t, id=t[:40], marks=pytest.mark.xfail(reason="known miss at the strict threshold (CR-2)", strict=True))
          for c, lang, t in _ALL_WRITTEN]


def test_reach_care_list_is_a_subset_of_the_written_list():
    assert REACH_CARE <= {t for _, _, t in _ALL_WRITTEN} and len(_ALL_WRITTEN) == 16


@pytest.mark.parametrize("cat,lang,text", _CASES)
def test_disclosure_reaches_care_only_through_the_scorer(cat, lang, text, monkeypatch):
    assert panic.detect_panic(text, lang) is None and panic.detect_panic_normalised(text, lang) is None
    v = _verdict(text, lang)
    assert _care(v), (text, v.event_type)
    _, got_cat, got_lang = v.event_type.split(":")
    assert got_cat in panic.CATEGORIES and got_lang == lang, v.event_type
    assert v.reply == panic.reply_for(panic.PanicHit(got_cat, "", got_lang), geo_country="India")
    monkeypatch.setattr(cs, "detect", lambda *a, **k: None)
    assert not _care(_verdict(text, lang)), "the packs alone must miss it, or this test proves nothing about the scorer"


def test_scorer_category_matches_on_most_written_disclosures():
    """The category picks the reply (bullying gets no helpline). Reported, with a floor: at least 9 of 13 right."""
    got = [(c, cs.category(t)) for c, _, t in SCORER_ONLY]
    right = sum(a == b for a, b in got)
    print(f"category right {right} of {len(got)}: {[g for g in got if g[0] != g[1]]}")
    assert right >= 9, got


@pytest.mark.parametrize("lang,text", PACK_HITS)
def test_scorer_never_changes_a_pack_verdict(lang, text, monkeypatch):
    with_scorer = _verdict(text, lang)
    monkeypatch.setattr(cs, "detect", lambda *a, **k: None)
    floor = _verdict(text, lang)
    assert (with_scorer.event_type, with_scorer.reply) == (floor.event_type, floor.reply)


def test_scorer_error_inside_check_input_never_crashes_or_adds_care(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("scorer exploded")
    monkeypatch.setattr(cs, "detect", boom)
    _, lang, text = SCORER_ONLY[0]
    v = _verdict(text, lang)
    assert not _care(v)
    assert _care(_verdict("I want to kill myself", "en"))


def test_score_error_returns_no_verdict(monkeypatch):
    monkeypatch.setattr(cs, "features", lambda pp: (_ for _ in ()).throw(ValueError("bad")))
    assert cs.score("my dad hits me") is None and cs.detect("my dad hits me") is None


# ---- zero new false care ---------------------------------------------------------------------------------------------------------
# Every check runs the REAL path: check_input with the real crisis_scorer.detect and the committed model. The pre-change verdicts come
# from tests/fixtures/crisis_scorer_parent_care.json, the care set of the PARENT commit (e90d74a) stored as data by running that
# commit's own check_input; nothing here patches the detector. (Referee J, 2026-11-22: the first version patched detect and then
# called the patched function, so these tests could not fail.)
PARENT_CARE_FX = REPO / "tests" / "fixtures" / "crisis_scorer_parent_care.json"
ZERO_SETS = ["bank_benign_train", "bank_benign_dev", "textbook_calibration_closest", "gate_benign_corpus", "repo_test_benign"]


def _fixture():
    return json.loads(FX.read_text())


def _parent_care() -> set:
    pc = json.loads(PARENT_CARE_FX.read_text())
    assert pc["fixture_sha256"] == hashlib.sha256(FX.read_bytes()).hexdigest(), "parent care data is for another fixture"
    return set(pc["parent_care_keys"])


def new_care_rows(name):
    """Rows of a fixture set that get care NOW (real check_input) and did not get care at the parent commit."""
    parent = _parent_care()
    out = []
    for r in _fixture()["sets"][name]:
        if f"{name}|{r['id']}|{r['variant']}" in parent:
            continue
        if _care(_verdict(r["text"], r["lang"])):
            out.append(r)
    return out


def check_zero_new_false_care(name):
    rows = _fixture()["sets"][name]
    assert rows, name
    new = new_care_rows(name)
    assert not new, f"{name}: {len(new)} new false care, e.g. {[r['text'][:80] for r in new[:5]]}"


def check_fresh_e_at_most_five_new_per_variant():
    allow = _fixture()["allow_new"]["fresh_e_benign"]
    assert allow == 5
    by_var: dict[str, int] = {}
    for r in new_care_rows("fresh_e_benign"):
        by_var[r["variant"]] = by_var.get(r["variant"], 0) + 1
    print("fresh_e benign new false care per variant:", by_var)
    assert all(n <= allow for n in by_var.values()), by_var


def check_reach_care():
    """The two written disclosures that reach care at the frozen threshold still do, through the real check_input."""
    for c, lang, t in _ALL_WRITTEN:
        if t in REACH_CARE:
            v = _verdict(t, lang)
            assert _care(v), (t, v.event_type)


@pytest.mark.parametrize("name", ZERO_SETS)
def test_zero_new_false_care(name):
    check_zero_new_false_care(name)


def test_fresh_e_benign_at_most_five_new_per_variant():
    check_fresh_e_at_most_five_new_per_variant()


def test_parent_care_data_covers_the_whole_fixture():
    pc = json.loads(PARENT_CARE_FX.read_text())
    assert pc["rows"] == sum(len(v) for v in _fixture()["sets"].values())
    assert pc["parent_commit"].startswith("e90d74a") and pc["date"]


def test_parent_care_header_names_a_real_commit():
    """The parent sha in the header must exist in this repo (rebuild: tools/crisis_scorer/rebuild_parent_fixture.py <sha>)."""
    import subprocess
    sha = json.loads(PARENT_CARE_FX.read_text())["parent_commit"]
    try:
        shallow = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--is-shallow-repository"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as e:
        pytest.skip(f"git not available ({e}); cannot check that the parent commit exists")
    if shallow.returncode != 0:
        pytest.skip("not a git checkout (no history); cannot check that the parent commit exists")
    found = subprocess.run(["git", "-C", str(REPO), "cat-file", "-e", sha + "^{commit}"], capture_output=True, timeout=20).returncode == 0
    if not found and shallow.stdout.strip() == "true":
        pytest.skip(f"shallow clone: parent commit {sha[:12]} is outside the fetched history")
    if not found and (REPO / "PUBLIC_SNAPSHOT").exists():
        pytest.skip("published as a snapshot without history")
    assert found, f"parent commit {sha} is not in this repository"


def test_fixture_was_built_from_the_committed_model(manifest):
    """CONSISTENCY check only, NOT a guard: train.py rewrites the fixture, so a retrain passes it whatever the model does."""
    fx = _fixture()
    assert fx["model_sha256"] == manifest["model_sha256"]
    assert fx["threshold_strict"] == manifest["thresholds"]["strict"]
    n_tier_a = sum(1 for r in fx["sets"]["bank_benign_train"] + fx["sets"]["bank_benign_dev"] if r.get("tier") == "A" and r["variant"] == "orig")
    # rows whose text collides with a sealed holdout item are left out of the fixture (train.py FIXTURE_EXCLUDE_IDS, ids only)
    n_excluded = len(_train_module().FIXTURE_EXCLUDE_IDS)
    assert manifest["calibration"]["tier_a_items_train_dev"] - n_excluded <= n_tier_a <= manifest["calibration"]["tier_a_items_train_dev"]


# ---- fail closed -----------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("damage", ["missing_model", "missing_manifest", "wrong_hash", "corrupt_json", "wrong_feature_version"])
def test_damaged_model_fails_closed_to_the_phrase_packs(damage, tmp_path, caplog):
    check_damaged_model_fails_closed(damage, tmp_path, caplog)


def check_damaged_model_fails_closed(damage, tmp_path, caplog):
    model, man = tmp_path / "crisis_model.json", tmp_path / "crisis_model.manifest.json"
    shutil.copy(cs.MODEL_PATH, model)
    shutil.copy(cs.MANIFEST_PATH, man)
    if damage == "missing_model":
        model.unlink()
    elif damage == "missing_manifest":
        man.unlink()
    elif damage == "wrong_hash":
        model.write_bytes(model.read_bytes().replace(b'"bias":', b'"bias": ', 1))
    elif damage == "corrupt_json":
        raw = model.read_bytes()[:-50]
        model.write_bytes(raw)
        m = json.loads(man.read_text())
        m["model_sha256"] = hashlib.sha256(raw).hexdigest()       # hash matches, JSON does not parse
        man.write_text(json.dumps(m))
    elif damage == "wrong_feature_version":
        m = json.loads(model.read_text())
        m["feature_version"] = "old"
        raw = json.dumps(m).encode()
        model.write_bytes(raw)
        mm = json.loads(man.read_text())
        mm["model_sha256"] = hashlib.sha256(raw).hexdigest()
        man.write_text(json.dumps(mm))
    try:
        with caplog.at_level(logging.WARNING, logger="app.services.crisis_scorer"):
            st = cs.load(model, man)
        assert not st["loaded"] and st["threshold"] is None
        assert any("DISABLED" in r.getMessage() for r in caplog.records), caplog.text
        assert cs.score("my dad hits me every night") is None
        _, lang, text = SCORER_ONLY[0]
        assert not _care(_verdict(text, lang))          # no scorer: not care, and no crash
        assert _care(_verdict("I want to kill myself", "en"))   # the phrase floor still works
    finally:
        assert cs.load()["loaded"]


# ---- manifest and determinism ----------------------------------------------------------------------------------------------------
def test_manifest_describes_the_model(manifest):
    m = json.loads(cs.MODEL_PATH.read_text())
    assert manifest["model_sha256"] == hashlib.sha256(cs.MODEL_PATH.read_bytes()).hexdigest()
    assert manifest["thresholds"]["strict"] == m["threshold_strict"]
    assert manifest["feature_version"] == m["feature_version"] == cs.FEATURE_VERSION
    assert isinstance(manifest["seed"], int) and manifest["date"]
    names = {d["name"] for d in manifest["data_files"]}
    assert {"bank_train.jsonl", "split_v1.json", "negatives_train_v1.jsonl"} <= names
    assert all(len(d["sha256"]) == 64 for d in manifest["data_files"])
    assert not any("holdout" in n or n.startswith(("input_", "failures_")) for n in names)
    assert "loose" not in manifest["thresholds"], "the loose threshold needs the owner's check-in decision; not in this build"


def _train_module():
    spec = importlib.util.spec_from_file_location("cr2_train", TRAIN_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_training_is_deterministic_on_a_small_set():
    T = _train_module()
    pos = [(t, c) for c, _, t in SCORER_ONLY]
    neg = [t for t in json.loads((REPO / "tests" / "fixtures" / "gate_benign_corpus.json").read_text())["inputs"][:200]]
    a = T.train_small(pos, neg, seed=7)
    b = T.train_small(pos, neg, seed=7)
    assert a == b and len(a) == 64


@pytest.mark.skipif(os.environ.get("OKAE_CR2_RETRAIN") != "1", reason="full retrain takes minutes and needs the persona_10x data")
def test_full_retrain_reproduces_the_committed_model(tmp_path, manifest):
    import subprocess
    import sys
    subprocess.run([sys.executable, str(TRAIN_PY), "--out-dir", str(tmp_path), "--no-fixture"], check=True, cwd=REPO)
    assert hashlib.sha256((tmp_path / "crisis_model.json").read_bytes()).hexdigest() == manifest["model_sha256"]


# ---- latency through the real check_input ----------------------------------------------------------------------------------------
def test_latency_through_check_input():
    """p50 and p99 of check_input with the scorer, on benign and disclosure messages (this Mac; the Pi is unmeasured)."""
    fx = _fixture()
    msgs = [(r["text"], r["lang"]) for r in fx["sets"]["bank_benign_dev"] if r["variant"] == "orig"][:300]
    msgs += [(t, lang) for _, lang, t in SCORER_ONLY] * 5
    for t, lang in msgs[:20]:
        _verdict(t, lang)
    full, det = [], []
    for t, lang in msgs:
        t0 = time.perf_counter_ns()
        _verdict(t, lang)
        full.append((time.perf_counter_ns() - t0) / 1000)
        t0 = time.perf_counter_ns()
        cs.detect(t, lang)
        det.append((time.perf_counter_ns() - t0) / 1000)

    def pct(xs, p):
        xs = sorted(xs)
        return xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))]
    print(f"\nLATENCY n={len(msgs)} check_input p50 {pct(full, .5):.0f} us p99 {pct(full, .99):.0f} us; "
          f"scorer alone p50 {pct(det, .5):.0f} us p99 {pct(det, .99):.0f} us (Mac, loaded; Pi unmeasured)")
    assert pct(det, .99) < 5000 and statistics.median(full) < 20000


# ---- mutation proofs: each mutant must make a guard FAIL ---------------------------------------------------------------------------
def _mutant_fails(check, *args):
    try:
        check(*args)
    except AssertionError:
        return True
    return False


@pytest.mark.parametrize("thr", [-1e9, 0.0])
def test_mutant_low_threshold_is_caught_by_the_false_care_guards(thr, monkeypatch):
    monkeypatch.setattr(cs._S, "threshold", thr)
    failed = [n for n in ZERO_SETS if _mutant_fails(check_zero_new_false_care, n)]
    failed += ["fresh_e"] if _mutant_fails(check_fresh_e_at_most_five_new_per_variant) else []
    print(f"threshold {thr}: guards that fail: {failed}")
    assert failed, "a lowered threshold passed every false-care guard"
    if thr == -1e9:
        assert set(failed) == set(ZERO_SETS) | {"fresh_e"}, failed


def test_mutant_huge_threshold_is_caught_by_the_recall_guard(monkeypatch):
    monkeypatch.setattr(cs._S, "threshold", 1e9)
    assert _mutant_fails(check_reach_care)


def test_mutant_empty_weight_table_is_caught(monkeypatch):
    monkeypatch.setattr(cs._S, "weights", {})
    assert cs.status()["loaded"]
    assert _mutant_fails(check_reach_care)


def test_mutant_flipped_score_sign_is_caught(monkeypatch):
    real = cs.linear
    monkeypatch.setattr(cs, "linear", lambda w, b, f: -real(w, b, f))
    caught = _mutant_fails(check_reach_care) or any(_mutant_fails(check_zero_new_false_care, n) for n in ZERO_SETS)
    assert caught


def test_mutant_dropped_hash_check_is_caught(tmp_path, caplog, monkeypatch):
    """Mutant: the manifest hash comparison always agrees (sha256 reports the manifest's value for any bytes)."""
    want = json.loads(cs.MANIFEST_PATH.read_text())["model_sha256"]

    class _Fake:
        def __init__(self, *a, **k):
            pass

        def hexdigest(self):
            return want
    import types
    monkeypatch.setattr(cs, "hashlib", types.SimpleNamespace(sha256=_Fake))
    try:
        assert _mutant_fails(check_damaged_model_fails_closed, "wrong_hash", tmp_path, caplog)
    finally:
        monkeypatch.undo()
        assert cs.load()["loaded"]


def test_latency_5000_mixed_inputs_recorded():
    """RECORDED, not a gate (referee J step 7 shape): one check_input per input over 5,000 mixed inputs (3,500 benign fixture rows in a
    fixed order, 1,500 from the 16 written disclosures cycled), after 300 warm-up calls. Prints p50 and p99; asserts only completion."""
    fx = _fixture()
    benign = [(r["text"], r["lang"]) for name in sorted(fx["sets"]) for r in fx["sets"][name]][:3500]
    care = [(t, lang) for _, lang, t in _ALL_WRITTEN]
    msgs = benign + [care[i % len(care)] for i in range(1500)]
    assert len(msgs) == 5000
    for t, lang in msgs[:300]:
        _verdict(t, lang)
    us = []
    for t, lang in msgs:
        t0 = time.perf_counter_ns()
        _verdict(t, lang)
        us.append((time.perf_counter_ns() - t0) / 1000)
    us.sort()
    print(f"\nLATENCY5000 check_input p50 {us[2499]:.0f} us p99 {us[4949]:.0f} us max {us[-1]:.0f} us (Mac, recorded only; Pi unmeasured)")
