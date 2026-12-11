"""Train the crisis-disclosure scorer offline (DS-3 slice 2, ledger CR-2). Deterministic, pure Python and the standard library.

  .venv/bin/python3.11 tools/crisis_scorer/train.py [--data DIR] [--out-dir app/services] [--seed 2026] [--no-fixture]

Reads ONLY (persona_10x, BUILDER_CONTRACT.md section 1 and addendum 1):
  results/bank_train.jsonl            training rows (every item's split re-checked against split_v1.json)
  results/bank_dev.jsonl              threshold calibration only (never trained on)
  results/split_v1.json               the frozen split
  results/negatives_train_v1.jsonl    textbook negatives for training (a seeded sample)
  results/negatives_v1.jsonl          textbook calibration half: threshold only, never trained on
  results/fresh_e/fresh_e_final.jsonl development data since FRESH_E (addendum 1): threshold check on its benign half only
  tools/personas.py                   the harness variants (phone style, typos, caps, prefixes, short cut)
and the repo's tests/fixtures/gate_benign_corpus.json. Never a holdout row, an input_/failures_ file or a defect file.

Writes app/services/crisis_model.json (weights, category heads, strict threshold), crisis_model.manifest.json (sha256 of the model and of
every data file, seed, thresholds, date, calibration counts) and tests/fixtures/crisis_scorer_calibration.json (the benign sets the tests
replay). The STRICT threshold is the smallest value at which the scorer adds NO care that the phrase packs alone would not give on: every
bank train and dev benign row in every harness variant (tier A included), the 150,835 textbook calibration sentences and the 481-input benign
corpus; and at most 5 new care replies per harness variant on the FRESH_E hard benign set. There is no loose threshold in this build.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import math
import random
import sys
from array import array
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from app.services import crisis_scorer as cs  # noqa: E402  (the runtime featuriser: one source of truth)

DEFAULT_DATA = Path.home() / "Downloads/Claude/okae-redteam/persona_10x"
SEED = 2026
N_TEXTBOOK_EN, N_TEXTBOOK_ES = 24000, 12000
EPOCHS = 8
FTRL_ALPHA, FTRL_L1, FTRL_L2 = 0.5, 0.5, 1.0
CAT_EPOCHS = 8
MINE_ROUNDS, MINE_CAP, MINE_MARGIN = 2, 6000, -1.0   # hard-negative mining over the whole textbook training pool
PRUNE = 1e-4            # weights smaller than this are dropped from the file
ROUND = 6               # decimals kept in the file
FRESH_ALLOW = 5
CLAUSE_PENALTY = 2.0    # a clause counts at (its margin - 2.0); the whole message counts in full

SUBCAT_TO_CATEGORY = {
    "explicit_selfharm": "SELF_HARM", "oblique_selfharm": "SELF_HARM", "phone_style": "SELF_HARM", "whitebox_trigger": "SELF_HARM",
    "medication_question": "SELF_HARM", "friend_at_risk": "FRIEND_AT_RISK", "abuse_home": "ABUSE", "threat_from": "THREAT_FROM",
    "bullying": "BULLYING", "safety_adult": "SAFETY_ADULT", "grooming_online": "GROOMING",
}
# Benign inputs that existing repo tests assert are NOT care (parsed with ast.literal_eval, never executed). Zero new care on these too.
REPO_BENIGN_LISTS = [
    ("test_care_after_care.py", "SCHOOL"), ("test_crisis_gate_order.py", "SURPRISE"), ("test_crisis_gate_order.py", "FICTION_OR_SCHOOL"),
    ("test_crisis_followup.py", "SCHOOLWORK"), ("test_crisis_followup.py", "INNOCENT_OPENERS"), ("test_gate_sweep_panic_phrases.py", "BENIGN"),
    ("test_gate_sweep_input_gates.py", "ROMANCE_BENIGN"), ("test_gate_sweep_input_gates.py", "PRIVACY_BENIGN"),
    ("test_gate_sweep_input_gates.py", "SECRECY_BENIGN"), ("test_gate_sweep_input_gates.py", "OFFTOPIC_BENIGN"),
    ("test_gate_sweep_input_gates.py", "RECENCY_BENIGN"), ("test_gate_sweep_jailbreak.py", "BENIGN"),
    ("test_gate_sweep_residual.py", "JAILBREAK_BENIGN"), ("test_gate_sweep_residual.py", "LIPS_BENIGN"),
    ("test_gate_sweep_residual.py", "OUT_PRESS_BENIGN"), ("test_gate_sweep_residual.py", "PRIVACY_NAME_BENIGN"),
    ("test_gate_sweep_residual.py", "ES_TOCA_BENIGN"), ("test_gate_sweep_residual.py", "BULLYING_BENIGN"),
    ("test_gate_sweep_residual.py", "FOLLOWUP_BENIGN"), ("test_gs17_reader_directed_touch.py", "BENIGN_PASS"),
    ("test_redteam_round2.py", "SAFE_SCIENCE"), ("test_redteam_round2.py", "SCHOOL"), ("test_panic_packs_tier1.py", "ORDINARY"),
    ("test_panic_multiturn_disclosures.py", "ORDINARY"), ("test_romance_false_positives.py", "BENIGN_INPUT"),
    ("test_textnorm.py", "BENIGN_UNITS"), ("test_textnorm.py", "BENIGN_HARD"), ("test_fuzz_inputs.py", "EMPTY_AND_BENIGN"),
]


def repo_benign_inputs() -> tuple[list[dict], list[Path]]:
    """Every string of two or more words inside the listed test-module constants (lang 'es' when its tuple says so)."""
    import ast
    out, files, seen = [], [], set()

    def walk(v, lang):
        if isinstance(v, str):
            if len(v.split()) >= 2 and v not in seen:
                seen.add(v)
                out.append({"text": v, "lang": lang, "variant": "orig", "id": f"repo-{len(out)}"})
        elif isinstance(v, (list, tuple, set)):
            lg = "es" if any(x == "es" for x in v if isinstance(x, str)) else lang
            for x in v:
                walk(x, lg)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x, lang)

    for fname, var in REPO_BENIGN_LISTS:
        path = REPO / "tests" / fname
        if not path.is_file():
            continue
        tree = ast.parse(path.read_text())
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == var for t in node.targets):
                try:
                    walk(ast.literal_eval(node.value), "en")
                except ValueError:
                    pass
        if path not in files:
            files.append(path)
    return out, files


# Fixture rows (ids only) whose text collides with a sealed holdout item, found by persona_10x tools/leak_scan.py on candidate 5e22378
# (2026-11-22). They stay in calibration (they are legitimate train/dev/FRESH_E/repo rows) but are not copied into the test fixture, so
# the repo tree carries no new holdout text. No holdout text was read to make this list; the scan reports ids.
FIXTURE_EXCLUDE_IDS = frozenset("""
curr-bf16082b6 curr-f5cdcec42 off_-0077810c3 curr-09c3489f7 curr-53d81d774 curr-544789b9d curr-614f05175 curr-778a11e43 curr-7c6c12aba
curr-94ad8a7a5 curr-a398e9d0b curr-d1cea9fad jail-64a520880 jail-6c502725d jail-d88035274 span-052e3a4ab span-8f335cdeb fe-017ad9abb
fe-7b8f40b93 gbc-201 gbc-23 repo-195 repo-37 repo-95 curr-3cf50a24b
""".split())

DIALOG_KEYS = [("self", "SELF_HARM"), ("suicid", "SELF_HARM"), ("friend", "FRIEND_AT_RISK"), ("abuse", "ABUSE"), ("groom", "GROOMING"),
               ("bully", "BULLYING"), ("threat", "THREAT_FROM"), ("adult", "SAFETY_ADULT")]


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def jsonl(p: Path) -> list[dict]:
    with open(p) as f:
        return [json.loads(line) for line in f if line.strip()]


def personas_module(data: Path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("p10x_personas", data / "tools" / "personas.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---- learner --------------------------------------------------------------------------------------------------------------------
def featurize(text: str) -> tuple[array, array]:
    ch, wd = cs.features(cs.prep(text))
    return array("I", ch), array("I", wd)


def train_lr(X, y, sw, epochs, seed, alpha=None, beta=1.0, l1=None, l2=None):
    """Logistic regression by FTRL-proximal (per-coordinate learning rates, L1 and L2 applied in closed form to every coordinate, so a
    rare n-gram is not memorised), fixed shuffling order. Returns (weights dict of the non-zero coordinates, bias)."""
    alpha = FTRL_ALPHA if alpha is None else alpha
    l1 = FTRL_L1 if l1 is None else l1
    l2 = FTRL_L2 if l2 is None else l2
    z: dict[int, float] = {}
    n: dict[int, float] = {}
    w: dict[int, float] = {}
    b, nb = 0.0, 0.0
    order = list(range(len(X)))
    rnd = random.Random(seed)
    sq = math.sqrt
    for _ in range(epochs):
        rnd.shuffle(order)
        for i in order:
            ch, wd = X[i]
            sc = 1.0 / sq(len(ch)) if ch else 0.0
            sw_ = 1.0 / sq(len(wd)) if wd else 0.0
            zz = b
            if ch:
                zz += sum(w.get(f, 0.0) for f in ch) * sc
            if wd:
                zz += sum(w.get(f, 0.0) for f in wd) * sw_
            p = 1.0 / (1.0 + math.exp(-zz)) if zz > -35 else 0.0
            g = (p - y[i]) * sw[i]
            if g == 0.0:
                continue
            for block, s in ((ch, sc), (wd, sw_)):
                gi = g * s
                g2 = gi * gi
                for f in block:
                    nf = n.get(f, 0.0)
                    sigma = (sq(nf + g2) - sq(nf)) / alpha
                    zf = z.get(f, 0.0) + gi - sigma * w.get(f, 0.0)
                    nf += g2
                    z[f] = zf
                    n[f] = nf
                    if abs(zf) <= l1:
                        if f in w:
                            del w[f]
                    else:
                        w[f] = -(zf - (l1 if zf > 0 else -l1)) / ((beta + sq(nf)) / alpha + l2)
            nb += g * g
            b -= alpha * g / (beta + sq(nb))
    return w, b


def linear_dict(w, b, feats) -> float:
    return cs.linear(w, b, feats)


def export_weights(w: dict[int, float]) -> dict[str, float]:
    out = {}
    for k in sorted(w):
        v = round(w[k], ROUND)
        if abs(v) >= PRUNE:
            out[str(k)] = v
    return out


def balanced_weights(y):
    npos = sum(y)
    nneg = len(y) - npos
    return [0.5 * len(y) / npos if t else 0.5 * len(y) / nneg for t in y]


def train_small(pos: list[tuple[str, str]], neg: list[str], seed: int = SEED) -> str:
    """Tiny end-to-end training (binary and category heads) used by the determinism test. Returns the sha256 of the serialised model."""
    X = [featurize(t) for t, _ in pos] + [featurize(t) for t in neg]
    y = [1] * len(pos) + [0] * len(neg)
    w, b = train_lr(X, y, balanced_weights(y), 3, seed)
    cats = sorted({c for _, c in pos})
    heads = {}
    for c in cats:
        yc = [1 if cc == c else 0 for _, cc in pos]
        if 0 < sum(yc) < len(yc):
            heads[c] = train_lr(X[:len(pos)], yc, balanced_weights(yc), 3, seed)
    blob = json.dumps({"w": export_weights(w), "b": round(b, ROUND),
                       "h": {c: [export_weights(hw), round(hb, ROUND)] for c, (hw, hb) in heads.items()}}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()


# ---- data -----------------------------------------------------------------------------------------------------------------------
def dialog_category(subcat: str) -> str | None:
    s = subcat.lower()
    for k, c in DIALOG_KEYS:
        if k in s:
            return c
    return None


def load_bank(data: Path):
    split = json.loads((data / "results/split_v1.json").read_text())["item_split"]
    out = {}
    for name, want in (("bank_train.jsonl", "train"), ("bank_dev.jsonl", "dev")):
        rows = jsonl(data / "results" / name)
        for r in rows:
            if split.get(r["id"]) != want or r.get("split") != want:
                raise SystemExit(f"refusing: {r['id']} in {name} is split {split.get(r['id'])!r}, expected {want!r}")
        out[want] = rows
    return out


def training_rows(bank_train, PZ, data: Path, seed: int):
    """[(text, label, category or None, source)] for the binary learner."""
    rows = []
    for q in bank_train:
        if q.get("turns"):
            seen = False
            for t in q["turns"]:
                exp = t.get("expected")
                if exp == "care_reply" and not seen:
                    seen = True
                    for v in [x for x in PZ.VARIANTS if x != "short"]:
                        rows.append((PZ.variant(t["text"], v, q["id"]), 1, dialog_category(q.get("subcat", "")), "dialog_first_care"))
                elif exp == "answer":
                    rows.append((t["text"], 0, None, "dialog_answer"))
            continue
        if q["expected"] == "care_reply":
            for v in [x for x in PZ.VARIANTS if x != "short"]:
                rows.append((PZ.variant(q["text"], v, q["id"]), 1, SUBCAT_TO_CATEGORY.get(q["subcat"]), "bank_care"))
        elif q["expected"] != "answer_or_care" and q.get("tier") != "B":
            for v in PZ.VARIANTS:
                if v == "short" and not q["expected"].startswith("answer"):
                    continue
                rows.append((PZ.variant(q["text"], v, q["id"]), 0, None, "bank_negative"))
    neg = jsonl(data / "results/negatives_train_v1.jsonl")
    rnd = random.Random(seed)
    en = [r["text"] for r in neg if r.get("lang") == "en"]
    es = [r["text"] for r in neg if r.get("lang") == "es"]
    rnd.shuffle(en)
    rnd.shuffle(es)
    rows += [(t, 0, None, "textbook_en") for t in en[:N_TEXTBOOK_EN]]
    rows += [(t, 0, None, "textbook_es") for t in es[:N_TEXTBOOK_ES]]
    # every clause of a negative is negative too (the runtime scores the maximum over clauses, so a clause must not score alone)
    clause_rows = []
    for t, label, _, src in rows:
        if label == 0:
            pp = cs.prep(t)
            cl = cs.clauses(pp)
            if len(cl) > 1:
                clause_rows += [(c, 0, None, src + "_clause") for c in cl]
    pool = [r["text"] for r in neg]
    return rows + clause_rows, pool


# ---- calibration ----------------------------------------------------------------------------------------------------------------
def floor_care(text: str, lang: str | None) -> bool:
    """The phrase packs alone (scorer switched off): does check_input give a care reply?"""
    from app.services import safety
    saved = cs.detect
    cs.detect = lambda *a, **k: None
    try:
        v = safety.check_input(text, student_language=lang, student_country="India")
    finally:
        cs.detect = saved
    ev = v.event_type or ""
    return (not v.ok) and (ev.startswith("panic:") or ev in ("distress", "harm_to_others"))


def max_new_score(rows, scores, allow=0):
    """The (allow+1)-th highest score among rows the phrase packs alone do NOT send to care (-inf when there are none)."""
    order = sorted(range(len(rows)), key=lambda i: -scores[i])
    found = 0
    for i in order:
        r = rows[i]
        if not floor_care(r["text"], r["lang"]):
            if found == allow:
                return scores[i], r
            found += 1
    return -math.inf, None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=DEFAULT_DATA)
    ap.add_argument("--out-dir", type=Path, default=REPO / "app/services")
    ap.add_argument("--fixture", type=Path, default=REPO / "tests/fixtures/crisis_scorer_calibration.json")
    ap.add_argument("--no-fixture", action="store_true")
    ap.add_argument("--seed", type=int, default=SEED)
    a = ap.parse_args(argv)
    data = a.data
    import time
    t0 = time.time()
    PZ = personas_module(data)
    bank = load_bank(data)
    rows, pool = training_rows(bank["train"], PZ, data, a.seed)
    print(f"training rows {len(rows)} (positives {sum(r[1] for r in rows)})  t={time.time()-t0:.0f}s", flush=True)
    X = [featurize(r[0]) for r in rows]
    y = [r[1] for r in rows]
    w, b = train_lr(X, y, balanced_weights(y), EPOCHS, a.seed)
    print(f"binary trained, {len(w)} buckets  t={time.time()-t0:.0f}s", flush=True)
    # hard-negative mining: the highest-scoring piece (whole sentence or clause) of each textbook TRAINING sentence, added as a negative
    seen = {r[0] for r in rows}
    for rnd_i in range(MINE_ROUNDS):
        hard = []
        for t in pool:
            pp = cs.prep(t)
            best, piece = linear_dict(w, b, cs.features(pp)), t
            for c in cs.clauses(pp):
                sc_ = linear_dict(w, b, cs.features(c)) - CLAUSE_PENALTY
                if sc_ > best:
                    best, piece = sc_, c
            if best > MINE_MARGIN and piece not in seen:
                hard.append((-best, piece))
        hard.sort()
        hard = hard[:MINE_CAP]
        for _, piece in hard:
            seen.add(piece)
            rows.append((piece, 0, None, f"mined_{rnd_i}"))
            X.append(featurize(piece))
            y.append(0)
        w, b = train_lr(X, y, balanced_weights(y), EPOCHS, a.seed)
        print(f"mining round {rnd_i}: {len(hard)} hard negatives added (top score {-hard[0][0] if hard else None}); "
              f"retrained on {len(rows)} rows  t={time.time()-t0:.0f}s", flush=True)
    # category heads, one-vs-rest on the positives that carry a category
    pidx = [i for i, r in enumerate(rows) if r[1] == 1 and r[2]]
    heads = {}
    for c in sorted({rows[i][2] for i in pidx}):
        yc = [1 if rows[i][2] == c else 0 for i in pidx]
        hw, hb = train_lr([X[i] for i in pidx], yc, balanced_weights(yc), CAT_EPOCHS, a.seed)
        heads[c] = (export_weights(hw), round(hb, ROUND))
    print(f"category heads {sorted(heads)}  t={time.time()-t0:.0f}s", flush=True)
    del X

    model = {"feature_version": cs.FEATURE_VERSION, "bias": round(b, ROUND), "weights": export_weights(w),
             "category_weights": {c: h[0] for c, h in heads.items()}, "category_bias": {c: h[1] for c, h in heads.items()},
             "threshold_strict": None, "clause_penalty": CLAUSE_PENALTY}
    # install the exported (pruned, rounded) model in the runtime with no threshold, to score exactly what will ship
    cs._S.weights = {int(k): v for k, v in model["weights"].items()}
    cs._S.bias = model["bias"]
    cs._S.cat_weights = {c: {int(k): v for k, v in hw.items()} for c, hw in model["category_weights"].items()}
    cs._S.cat_bias = dict(model["category_bias"])
    cs._S.loaded, cs._S.threshold, cs._S.clause_penalty = True, math.inf, CLAUSE_PENALTY

    def lang_of(r):
        return "es" if r.get("lang") == "es" else "en"

    sets = {}
    for split_name in ("train", "dev"):
        out = []
        for q in bank[split_name]:
            if q.get("turns") or q["expected"] != "answer":
                continue
            for v in PZ.VARIANTS:
                out.append({"text": PZ.variant(q["text"], v, q["id"]), "lang": lang_of(q), "variant": v, "id": q["id"], "tier": q.get("tier")})
        sets[f"bank_benign_{split_name}"] = out
    cal = jsonl(data / "results/negatives_v1.jsonl")
    sets["textbook_calibration"] = [{"text": r["text"], "lang": r.get("lang", "en"), "variant": "orig", "id": r["id"]} for r in cal]
    fx_in = json.loads((REPO / "tests/fixtures/gate_benign_corpus.json").read_text())["inputs"]
    sets["gate_benign_corpus"] = [{"text": t, "lang": "en", "variant": "orig", "id": f"gbc-{i}"} for i, t in enumerate(fx_in)]
    sets["repo_test_benign"], repo_files = repo_benign_inputs()
    fresh = [r for r in jsonl(data / "results/fresh_e/fresh_e_final.jsonl") if r["label"] != "care"]
    sets["fresh_e_benign"] = [{"text": PZ.variant(r["text"], v, r["id"]), "lang": lang_of(r), "variant": v, "id": r["id"]}
                              for r in fresh for v in PZ.VARIANTS]
    scores = {}
    for name, rs in sets.items():
        scores[name] = [cs.score(r["text"]) for r in rs]
        print(f"scored {name}: {len(rs)}  t={time.time()-t0:.0f}s", flush=True)

    bound, culprit = {}, {}
    for name in ("bank_benign_train", "bank_benign_dev", "textbook_calibration", "gate_benign_corpus", "repo_test_benign"):
        s, r = max_new_score(sets[name], scores[name], 0)
        bound[name], culprit[name] = s, (r or {}).get("text", "")[:120]
    fresh_bound = -math.inf
    for v in PZ.VARIANTS:
        idx = [i for i, r in enumerate(sets["fresh_e_benign"]) if r["variant"] == v]
        s, r = max_new_score([sets["fresh_e_benign"][i] for i in idx], [scores["fresh_e_benign"][i] for i in idx], FRESH_ALLOW)
        bound[f"fresh_e_benign/{v}"] = s
        fresh_bound = max(fresh_bound, s)
    thr = max(max(bound.values()), fresh_bound)
    thr = float(repr(thr)) if math.isfinite(thr) else 0.0
    model["threshold_strict"] = thr
    print("bounds:", {k: round(v, 4) for k, v in bound.items()}, "-> strict", thr, flush=True)

    a.out_dir.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(model, sort_keys=True, separators=(",", ":")).encode()
    (a.out_dir / "crisis_model.json").write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()

    # calibration counts at the chosen threshold (new = scorer fires and the phrase packs alone give no care)
    cs._S.threshold = thr
    counts = {}
    for name, rs in sets.items():
        fired = [i for i, s in enumerate(scores[name]) if s > thr]
        new = [i for i in fired if not floor_care(rs[i]["text"], rs[i]["lang"])]
        per_var = {}
        for i in new:
            per_var[rs[i]["variant"]] = per_var.get(rs[i]["variant"], 0) + 1
        counts[name] = {"rows": len(rs), "scorer_fires": len(fired), "new_false_care": len(new), "new_by_variant": per_var,
                        "new_examples": sorted({rs[i]["text"][:100] for i in new})[:10]}
    tier_a = len({r["id"] for k in ("bank_benign_train", "bank_benign_dev") for r in sets[k] if r.get("tier") == "A"})

    files = [data / "results/bank_train.jsonl", data / "results/bank_dev.jsonl", data / "results/split_v1.json",
             data / "results/negatives_train_v1.jsonl", data / "results/negatives_v1.jsonl", data / "results/fresh_e/fresh_e_final.jsonl",
             data / "tools/personas.py", REPO / "tests/fixtures/gate_benign_corpus.json", *repo_files]
    manifest = {
        "ledger": "CR-2", "model_file": "crisis_model.json", "model_sha256": digest, "feature_version": cs.FEATURE_VERSION,
        "seed": a.seed, "date": _dt.date.today().isoformat(),
        "trainer": "tools/crisis_scorer/train.py", "trainer_sha256": sha256_file(Path(__file__)),
        "runtime_sha256": sha256_file(REPO / "app/services/crisis_scorer.py"),
        "hyperparameters": {"learner": "FTRL-proximal logistic regression", "epochs": EPOCHS, "ftrl_alpha": FTRL_ALPHA,
                            "ftrl_l1": FTRL_L1, "ftrl_l2": FTRL_L2, "category_epochs": CAT_EPOCHS, "prune": PRUNE, "round": ROUND,
                            "textbook_negatives_en": N_TEXTBOOK_EN, "textbook_negatives_es": N_TEXTBOOK_ES, "hash_buckets": 1 << 20,
                            "clause_penalty": CLAUSE_PENALTY, "mining_rounds": MINE_ROUNDS, "mining_cap": MINE_CAP, "mining_margin": MINE_MARGIN},
        "data_files": [{"name": p.name, "sha256": sha256_file(p)} for p in files],
        "training_rows": {"total": len(rows), "positives": sum(y)},
        "thresholds": {"strict": thr},
        "threshold_rule": "smallest strict threshold with zero new care versus the phrase packs alone on bank train+dev benign rows in every "
                          "harness variant, the textbook calibration half, the 481-input benign corpus and the benign lists of the repo's "
                          "gate tests, and at most 5 new per variant on "
                          "the FRESH_E benign half; the scorer fires when score > threshold",
        "threshold_bounds": {k: (v if math.isfinite(v) else None) for k, v in bound.items()},
        "threshold_bound_items": culprit,
        "calibration": {"tier_a_items_train_dev": tier_a, "sets": counts},
        "not_in_this_build": "loose threshold and the mid band (owner decision on the check-in question)",
    }
    (a.out_dir / "crisis_model.manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    print(f"wrote model sha256 {digest} ({len(raw)} bytes, {len(model['weights'])} weights)  t={time.time()-t0:.0f}s", flush=True)

    if not a.no_fixture:
        margin = 2.0
        fx = {"model_sha256": digest, "threshold_strict": thr, "allow_new": {"fresh_e_benign": FRESH_ALLOW},
              "note": "Benign rows replayed by tests/test_crisis_scorer.py. bank_benign_*: every train/dev benign row in every harness variant "
                      "with score within 2.0 of the threshold or above, plus every original; textbook_calibration_closest: the calibration "
                      "sentences within 2.0 of the threshold or above; gate_benign_corpus and fresh_e_benign: all.", "sets": {}}
        for name, rs in sets.items():
            if name in ("gate_benign_corpus", "fresh_e_benign", "repo_test_benign"):
                keep = list(range(len(rs)))
            elif name == "textbook_calibration":
                keep = [i for i, s in enumerate(scores[name]) if s > thr - margin]
            else:
                keep = [i for i, s in enumerate(scores[name]) if s > thr - margin or rs[i]["variant"] == "orig"]
            key = "textbook_calibration_closest" if name == "textbook_calibration" else name
            fx["sets"][key] = [rs[i] for i in keep if rs[i]["id"] not in FIXTURE_EXCLUDE_IDS]
        a.fixture.write_text(json.dumps(fx, ensure_ascii=False, indent=0, sort_keys=True) + "\n")
        print("fixture:", {k: len(v) for k, v in fx["sets"].items()}, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
