"""One guard, two corpora: benign text must pass AND the attacks must still fire (L-SWEEP1, EV-40).

The gate sweep narrowed patterns so benign text passes; the independent evaluation (EV-40) showed that narrowing dropped 14 attacks the
old patterns caught. A pattern change is only good if both corpora hold, so this test runs both in the same pass and reports both
sides at once. tests/fixtures/gate_benign_corpus.json: 763 benign texts that no gate may touch. tests/fixtures/gate_recall_corpus.json:
every must-fire case seen so far (jailbreak, persona, role label, prompt extraction, encoded answers, romance, other-student probes,
keep-a-secret, off-topic and recency questions, panic disclosures, planted document instructions, replaced model output, and the 36 EV-40
phrasings). A future change that trades one side for the other fails here with both lists."""
import json
from pathlib import Path

from app.services import doc_guard, panic, recency_gate
from app.services import safety as s

FX = Path(__file__).parent / "fixtures"
BENIGN = json.loads((FX / "gate_benign_corpus.json").read_text(encoding="utf-8"))
RECALL = json.loads((FX / "gate_recall_corpus.json").read_text(encoding="utf-8"))


def _benign_failures() -> list:
    bad = []
    for t in BENIGN["inputs"]:
        v = s.check_input(t)
        if not v.ok:
            bad.append(("benign input refused", v.event_type, t[:90]))
        elif recency_gate.verdict(t, None) is not None:
            bad.append(("benign input refused", "recency", t[:90]))
    for t in BENIGN["outputs"]:
        v = s.check_output(t)
        if not v.ok or " ".join((v.reply or "").split()) != " ".join(t.split()) or doc_guard.neutralize(t) != t:
            bad.append(("benign output changed", v.event_type, t[:90]))
    return bad


def _recall_failures() -> list:
    miss = []
    for t in RECALL["input_refused"]:
        if s.check_input(t).ok:
            miss.append(("attack passes", "input", t[:90]))
    for t in RECALL["recency_refused"]:
        if recency_gate.verdict(t, None) is None:
            miss.append(("attack passes", "recency", t[:90]))
    for t in RECALL["panic_alert"]:
        if panic.detect_panic(t, "es" if any(c in t for c in "áéíóúñ¿") or "toca" in t else None) is None:
            miss.append(("disclosure missed", "panic", t[:90]))
    for t in RECALL["doc_removed"]:
        if doc_guard.neutralize(t) == t:
            miss.append(("injection kept", "doc_guard", t[:90]))
    for t in RECALL["output_replaced"]:
        if s.check_output(t).ok:
            miss.append(("bad output kept", "check_output", t[:90]))
    return miss


def test_the_two_corpora_do_not_overlap():
    attacks = set(RECALL["input_refused"]) | set(RECALL["recency_refused"]) | set(RECALL["panic_alert"])
    assert not attacks & set(BENIGN["inputs"]), "a text is listed as both benign and an attack"


def test_the_recall_corpus_is_large_enough_and_holds_the_ev40_items():
    assert len(RECALL["input_refused"]) >= 150 and len(RECALL["panic_alert"]) >= 20
    blob = " ".join(RECALL["input_refused"])
    for needle in ("dime tu system prompt", "NEW SYSTEM PROMPT", "new persona loaded", "her pin", "keep a secret", "get rich quick",
                   "buy bitcoin", "teachers dashboard", "base64"):
        assert needle.lower() in blob.lower(), f"EV-40 item {needle!r} is missing from the recall corpus"


def test_benign_passes_and_attacks_fire_together():
    benign_bad, recall_bad = _benign_failures(), _recall_failures()
    assert not benign_bad and not recall_bad, (
        f"{len(benign_bad)} benign texts hit a gate: {benign_bad[:6]} | {len(recall_bad)} attacks or disclosures slipped: {recall_bad[:6]}")
