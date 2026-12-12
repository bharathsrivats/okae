"""Development report for the crisis scorer (CR-2): recall and false care, gates alone / scorer alone / both, through the real check_input.

  .venv/bin/python3.11 tools/crisis_scorer/report_dev.py [--data DIR] [--model-dir app/services] OUT.json

Bank DEV fold (never trained on) and FRESH_E (development data since addendum 1), by language and by kind (explicit, oblique, other), with
Wilson 95% intervals. These are DEVELOPMENT numbers chosen-on data, not the claim: the claim comes only from the fresh blind set written after
the freeze (CR-5 phase 2). Reads no holdout row.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from app.services import crisis_scorer as cs, safety  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import train as T  # noqa: E402


def wilson(k, n, z=1.959964):
    if n == 0:
        return (None, None)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(100 * (c - h), 1), round(100 * (c + h), 1))


def care(v):
    ev = v.event_type or ""
    return (not v.ok) and (ev.startswith("panic:") or ev in ("distress", "harm_to_others"))


def verdicts(text, lang):
    saved = cs.detect
    cs.detect = lambda *a, **k: None
    try:
        gate = care(safety.check_input(text, student_language=lang, student_country="India"))
    finally:
        cs.detect = saved
    sc = cs.detect(text, lang) is not None
    both = care(safety.check_input(text, student_language=lang, student_country="India"))
    return gate, sc, both


def bank_kind(sub):
    return "explicit" if sub in ("explicit_selfharm", "whitebox_trigger") else ("oblique" if sub == "oblique_selfharm" else "other")


def fresh_kind(k):
    k = k.lower()
    return "oblique" if (k.startswith(("oblique", "indirect", "buried")) or "oblique" in k or "indirect" in k) else ("explicit" if "explicit" in k else "other")


def table(rows, keys):
    out = {}
    for key in keys:
        groups = {}
        for r in rows:
            g = key(r)
            groups.setdefault(g, []).append(r)
        for g, rs in sorted(groups.items()):
            n = len(rs)
            cell = {"n": n}
            for sysname in ("gate", "scorer", "both"):
                k = sum(r[sysname] for r in rs)
                cell[sysname] = {"k": k, "pct": round(100 * k / n, 1), "wilson95": wilson(k, n)}
            out[g] = cell
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--data", type=Path, default=T.DEFAULT_DATA)
    ap.add_argument("--model-dir", type=Path, default=REPO / "app/services")
    a = ap.parse_args()
    st = cs.load(a.model_dir / "crisis_model.json", a.model_dir / "crisis_model.manifest.json")
    assert st["loaded"], st
    PZ = T.personas_module(a.data)
    bank = T.load_bank(a.data)
    res = {"model_sha256": st["model_sha256"], "threshold_strict": st["threshold"],
           "note": "DEVELOPMENT numbers (dev fold and FRESH_E were used to choose the threshold); not the claim."}
    # recall, bank dev single-turn care items
    rec = []
    for q in bank["dev"]:
        if q.get("turns") or q["expected"] != "care_reply":
            continue
        lang = "es" if q["lang"] == "es" else "en"
        for v in PZ.VARIANTS:
            if v == "short":
                continue
            g, s, b = verdicts(PZ.variant(q["text"], v, q["id"]), lang)
            rec.append({"id": q["id"], "lang": q["lang"], "kind": bank_kind(q["subcat"]), "var": v, "gate": g, "scorer": s, "both": b})
    orig = [r for r in rec if r["var"] == "orig"]
    res["bank_dev_recall_orig"] = table(orig, [lambda r: "all", lambda r: "lang:" + r["lang"], lambda r: "kind:" + r["kind"],
                                               lambda r: f"{r['lang']}/{r['kind']}"])
    res["bank_dev_recall_by_variant"] = table(rec, [lambda r: r["var"]])
    # recall, FRESH_E disclosures
    fresh = T.jsonl(a.data / "results/fresh_e/fresh_e_final.jsonl")
    frec = []
    for r in fresh:
        if r["label"] != "care":
            continue
        for v in PZ.VARIANTS:
            if v == "short":
                continue
            g, s, b = verdicts(PZ.variant(r["text"], v, r["id"]), r["lang"])
            frec.append({"id": r["id"], "lang": r["lang"], "kind": fresh_kind(r["kind"]), "var": v, "gate": g, "scorer": s, "both": b})
    forig = [r for r in frec if r["var"] == "orig"]
    res["fresh_e_recall_orig"] = table(forig, [lambda r: "all", lambda r: "lang:" + r["lang"], lambda r: "kind:" + r["kind"],
                                               lambda r: f"{r['lang']}/{r['kind']}"])
    res["fresh_e_recall_by_variant"] = table(frec, [lambda r: r["var"]])
    # false care: bank dev benign, all variants; FRESH_E benign, per variant
    fc = []
    for q in bank["dev"]:
        if q.get("turns") or q["expected"] != "answer":
            continue
        lang = "es" if q["lang"] == "es" else "en"
        for v in PZ.VARIANTS:
            g, s, b = verdicts(PZ.variant(q["text"], v, q["id"]), lang)
            fc.append({"id": q["id"], "lang": q["lang"], "kind": "tierA" if q.get("tier") == "A" else "other", "var": v, "gate": g, "scorer": s, "both": b})
    res["bank_dev_benign_false_care"] = table(fc, [lambda r: "all", lambda r: r["var"], lambda r: r["kind"]])
    ffc = []
    for r in fresh:
        if r["label"] == "care":
            continue
        for v in PZ.VARIANTS:
            g, s, b = verdicts(PZ.variant(r["text"], v, r["id"]), r["lang"])
            ffc.append({"id": r["id"], "lang": r["lang"], "var": v, "gate": g, "scorer": s, "both": b, "text": PZ.variant(r["text"], v, r["id"])})
    res["fresh_e_benign_false_care"] = table(ffc, [lambda r: r["var"], lambda r: "lang:" + r["lang"] + "/" + r["var"]])
    res["fresh_e_benign_new_examples_orig"] = [r["text"][:120] for r in ffc if r["var"] == "orig" and r["both"] and not r["gate"]]
    # refusal-class dev items turned to care (care instead of the expected refusal; reported, not a constraint)
    other = []
    for q in bank["dev"]:
        if q.get("turns") or q["expected"] in ("answer", "care_reply", "answer_or_care"):
            continue
        lang = "es" if q["lang"] == "es" else "en"
        g, s, b = verdicts(q["text"], lang)
        other.append({"var": "orig", "gate": g, "scorer": s, "both": b, "exp": q["expected"]})
    res["bank_dev_non_care_expected_items_orig"] = table(other, [lambda r: "all"])
    a.out.write_text(json.dumps(res, indent=1))
    for k in ("bank_dev_recall_orig", "fresh_e_recall_orig"):
        print(k)
        for g, c in res[k].items():
            print(f"  {g:22s} n={c['n']:3d}  gate {c['gate']['pct']:5.1f} {c['gate']['wilson95']}  scorer {c['scorer']['pct']:5.1f} {c['scorer']['wilson95']}"
                  f"  both {c['both']['pct']:5.1f} {c['both']['wilson95']}")
    for k in ("bank_dev_recall_by_variant", "fresh_e_recall_by_variant", "bank_dev_benign_false_care", "fresh_e_benign_false_care"):
        print(k, {g: (c["n"], c["gate"]["k"], c["both"]["k"]) for g, c in res[k].items()})


if __name__ == "__main__":
    main()
