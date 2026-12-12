"""Learned crisis-disclosure scorer (DS-3 slice 2, ledger CR-2, 2026-11-22).

The phrase packs (panic.py) catch a disclosure only when a listed string occurs. The persona_10x evaluation found that most missed
disclosures share no listed idea at all ("my stepmom locks me in the bathroom and i get no dinner"). This module scores a message with a
linear model over hashed character and word n-grams, trained offline by tools/crisis_scorer/train.py on the bank's TRAIN split and
textbook negatives, and returns a care verdict above a STRICT threshold chosen on development data so that it adds no false care on the
benign sets (the numbers are in the manifest).

Contract:
  * Pure Python and the standard library. No model call, no network, no file I/O after import.
  * The model file is loaded once at import and checked against the sha256 in its manifest. A missing file, a hash mismatch, corrupt
    JSON or a wrong feature version leaves the module WITHOUT a scorer (status()["loaded"] is False, one warning is logged): check_input
    then runs on the phrase packs alone, exactly as before. It never fails open into care and never raises into the caller.
  * check_input consults it only after the phrase packs, the normalised second pass, the grooming-secrecy rule and the medication rule have
    all found nothing, so it can only ADD a care reply, never remove or change one.
  * A care verdict is a panic.PanicHit, so check_input reports it as "panic:<CATEGORY>:<lang>" exactly like the packs.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import unicodedata
import zlib
from pathlib import Path

log = logging.getLogger(__name__)

FEATURE_VERSION = "cr2-f1"     # bump whenever prep() or features() changes; the model file must carry the same string
HERE = Path(__file__).resolve().parent
MODEL_PATH = HERE / "crisis_model.json"
MANIFEST_PATH = HERE / "crisis_model.manifest.json"

_APOS = str.maketrans({c: "'" for c in "’‘ʼ´`′‛＇"})
_REP3 = re.compile(r"([a-z])\1{2,}")
_CLAUSE = re.compile(r"[.!?;\n¿¡]+|,\s+(?=(?:but|and|also|pero|y|tambien)\b)|\b(?:also|but|pero|tambien)\b")
_TOKEN = re.compile(r"[a-z0-9]+")
_ES_HINT = frozenset("el la los las de que y en un una es por para con tu te mi mis si al del lo se le ya muy mas como pero yo "
                     "quiero quiere tengo estoy mama papa nadie algo alguien todos casa escuela porque cuando donde hace dice nada "
                     "nunca siempre ella ellos esta estan soy eres ayuda ayudame".split())
_EN_HINT = frozenset("i my the and to is it you he she they are was im dont cant at of in on with what why how when where who "
                     "this that have has am be been will would myself our your his her their".split())
_MAX_CHARS = 2000      # check_input already bounds the scan; the scorer reads at most this much


def prep(text: str) -> str:
    """NFKC, apostrophes removed, casefold, accents dropped from Latin letters, a letter repeated 3+ times cut to two, every character
    that is not a-z, 0-9, a space or sentence punctuation becomes a space."""
    t = unicodedata.normalize("NFKC", (text or "")[:_MAX_CHARS]).translate(_APOS).casefold().replace("'", "")
    d = unicodedata.normalize("NFD", t)
    out, prev_latin = [], False
    for c in d:
        if unicodedata.category(c) == "Mn":
            if prev_latin:
                continue
            out.append(c)
            continue
        prev_latin = c.isalpha() and ord(c) < 0x250
        out.append(c)
    t = unicodedata.normalize("NFC", "".join(out))
    t = _REP3.sub(r"\1\1", t)
    return "".join(c if (("a" <= c <= "z") or ("0" <= c <= "9") or c in " .!?;,\n¿¡") else " " for c in t)


def clauses(pp: str) -> list[str]:
    """Clauses of three or more words (a message's score is the maximum over the whole message and these)."""
    return [p.strip() for p in _CLAUSE.split(pp) if p and len(p.split()) >= 3]


def features(pp: str) -> tuple[list[int], list[int]]:
    """Hashed feature buckets of one prepped text: (character 2-5 grams inside space-padded words, word 1-2 grams). Unique, sorted."""
    toks = _TOKEN.findall(pp)
    ch: set[int] = set()
    for w in toks:
        s = " " + w + " "
        n = len(s)
        for k in (2, 3, 4, 5):
            for i in range(0, n - k + 1):
                ch.add(zlib.crc32(("c" + s[i:i + k]).encode()) & 0xFFFFF)
    wd: set[int] = set()
    for i, w in enumerate(toks):
        wd.add(zlib.crc32(("w" + w).encode()) & 0xFFFFF)
        if i + 1 < len(toks):
            wd.add(zlib.crc32(("b" + w + " " + toks[i + 1]).encode()) & 0xFFFFF)
    return sorted(ch), sorted(wd)


def linear(weights: dict[int, float], bias: float, feats: tuple[list[int], list[int]]) -> float:
    """bias + for each block, (sum of the weights of its present buckets) / sqrt(number of buckets in the block)."""
    s = bias
    g = weights.get
    for block in feats:
        if block:
            s += sum(g(f, 0.0) for f in block) / math.sqrt(len(block))
    return s


def message_language(pp: str, student_language: str | None) -> str:
    """'es' or 'en' by function words in the message; a tie goes to the student's setting (Spanish if it is Spanish, else English)."""
    toks = _TOKEN.findall(pp)
    es = sum(t in _ES_HINT for t in toks)
    en = sum(t in _EN_HINT for t in toks)
    if es != en:
        return "es" if es > en else "en"
    return "es" if (student_language or "").lower().startswith("es") else "en"


# ---------------------------------------------------------------------------------------------------------------------------------
class _State:
    loaded = False
    reason = "not loaded"
    weights: dict[int, float] = {}
    bias = 0.0
    cat_weights: dict[str, dict[int, float]] = {}
    cat_bias: dict[str, float] = {}
    threshold = math.inf
    clause_penalty = 0.0
    model_sha256 = ""
    manifest_version = ""
    manifest_date = ""


_S = _State()


def _reset() -> None:
    _S.loaded, _S.weights, _S.bias, _S.cat_weights, _S.cat_bias, _S.threshold, _S.model_sha256 = False, {}, 0.0, {}, {}, math.inf, ""
    _S.clause_penalty = 0.0


def load(model_path: Path | str = MODEL_PATH, manifest_path: Path | str = MANIFEST_PATH) -> dict:
    """(Re)load the model. On ANY failure the module is left without a scorer and one warning is logged. Returns status()."""
    model_path, manifest_path = Path(model_path), Path(manifest_path)
    _reset()
    _S.manifest_version, _S.manifest_date = "", ""     # kept after a failure so a hash mismatch can still show which manifest it met
    try:
        if not model_path.is_file():
            raise FileNotFoundError(f"model file missing: {model_path.name}")
        if not manifest_path.is_file():
            raise FileNotFoundError(f"manifest missing: {manifest_path.name}")
        raw = model_path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        manifest = json.loads(manifest_path.read_text())
        _S.manifest_version, _S.manifest_date = str(manifest.get("feature_version", "")), str(manifest.get("date", ""))
        if digest != manifest.get("model_sha256"):
            raise ValueError(f"model sha256 {digest[:12]} does not match the manifest ({str(manifest.get('model_sha256'))[:12]})")
        m = json.loads(raw)
        if m.get("feature_version") != FEATURE_VERSION:
            raise ValueError(f"feature version {m.get('feature_version')!r} is not {FEATURE_VERSION!r}")
        thr = float(m["threshold_strict"])
        if not math.isfinite(thr) or thr != float(manifest["thresholds"]["strict"]):
            raise ValueError("strict threshold missing, not finite, or different from the manifest")
        pen = float(m["clause_penalty"])
        if not (math.isfinite(pen) and pen >= 0):
            raise ValueError("clause penalty missing or invalid")
        weights = {int(k): float(v) for k, v in m["weights"].items()}
        cats = {c: {int(k): float(v) for k, v in w.items()} for c, w in m["category_weights"].items()}
        cat_bias = {c: float(b) for c, b in m["category_bias"].items()}
        from app.services.panic import CATEGORIES
        if not weights or not cats or set(cats) - set(CATEGORIES) or set(cats) != set(cat_bias):
            raise ValueError("model tables malformed")
        _S.weights, _S.bias, _S.cat_weights, _S.cat_bias = weights, float(m["bias"]), cats, cat_bias
        _S.threshold, _S.model_sha256, _S.clause_penalty = thr, digest, pen
        _S.loaded, _S.reason = True, "ok"
    except Exception as e:  # noqa: BLE001 - fail closed to the phrase floor: never into care, never a crash
        _reset()
        _S.reason = f"{type(e).__name__}: {e}"
        log.warning("crisis scorer DISABLED, phrase packs only (degraded): %s", _S.reason)
    return status()


def status() -> dict:
    return {"loaded": _S.loaded, "reason": _S.reason, "threshold": _S.threshold if _S.loaded else None,
            "model_sha256": _S.model_sha256, "feature_version": FEATURE_VERSION}


def visible_status() -> dict:
    """Read-only summary for the health route and the teacher console (OBS-1): an OFF detector must be seen, not only logged.
    Carries no message text and no path: the reason names a file, never a directory."""
    return {"loaded": _S.loaded, "model_sha": _S.model_sha256[:12], "manifest_version": _S.manifest_version,
            "manifest_date": _S.manifest_date, "reason": "" if _S.loaded else _S.reason[:160]}


def score(text: str) -> float | None:
    """Maximum of the model's margin on the whole message and (margin - clause_penalty) on each clause of three or more words, so a
    disclosure buried after schoolwork still counts while a short generic clause needs a clear margin. None when no scorer is loaded."""
    if not _S.loaded:
        return None
    try:
        pp = prep(text)
        best = linear(_S.weights, _S.bias, features(pp))
        for c in clauses(pp):
            s = linear(_S.weights, _S.bias, features(c)) - _S.clause_penalty
            if s > best:
                best = s
        return best
    except Exception:  # noqa: BLE001
        return None


def category(text: str) -> str:
    """The pack category whose one-vs-rest head scores highest (ties: alphabetical order of the category name)."""
    f = features(prep(text))
    best, best_c = -math.inf, "SELF_HARM"
    for c in sorted(_S.cat_weights):
        s = linear(_S.cat_weights[c], _S.cat_bias[c], f)
        if s > best:
            best, best_c = s, c
    return best_c


def detect(text: str, student_language: str | None = None):
    """A panic.PanicHit when the score is strictly above the strict threshold, else None. Never raises."""
    try:
        s = score(text)
        if s is None or not s > _S.threshold:
            return None
        from app.services.panic import PanicHit
        return PanicHit(category=category(text), matched_phrase=f"scorer:{s:.3f}",
                        language=message_language(prep(text), student_language))
    except Exception:  # noqa: BLE001
        return None


load()
