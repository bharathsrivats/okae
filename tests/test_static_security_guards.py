"""Guards for defects found by the static security scan (bandit).

Each test pins the fixed state of one finding class so a regression fails
the suite instead of waiting for the next scan. They read source text and
the AST only; nothing here imports the app.
"""
from __future__ import annotations

import ast
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCES = sorted(
    p for d in ("app", "scripts") for p in (ROOT / d).rglob("*.py")
)

# Bidirectional controls (Trojan Source) and invisible characters. They must
# be written as escapes (‏), never as literal characters: a reviewer
# cannot see a literal one.
_INVISIBLE = re.compile("[​-‏‪-‮⁠-⁩﻿]")


def _rel(p: pathlib.Path) -> str:
    return str(p.relative_to(ROOT))


def test_no_literal_bidi_or_invisible_characters_in_source():
    bad = []
    for p in SOURCES:
        for n, line in enumerate(p.read_text(encoding="utf-8").split("\n"), 1):
            if _INVISIBLE.search(line):
                bad.append(f"{_rel(p)}:{n}")
    assert not bad, f"literal invisible/bidi characters (use \\u escapes): {bad}"


def test_weak_hashes_are_declared_non_security():
    bad = []
    for p in SOURCES:
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in ("sha1", "md5")
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "hashlib"
            ):
                kw = {k.arg: k.value for k in node.keywords}
                ok = isinstance(kw.get("usedforsecurity"), ast.Constant) and kw[
                    "usedforsecurity"
                ].value is False
                if not ok:
                    bad.append(f"{_rel(p)}:{node.lineno}")
    assert not bad, f"hashlib.sha1/md5 without usedforsecurity=False: {bad}"


def test_chunk_id_digests_are_unchanged_by_the_flag():
    """usedforsecurity=False must not change the digest, or every existing
    chunk id in a deployed index would change."""
    import hashlib

    s = "src|3|0|hello"
    assert (
        hashlib.sha1(s.encode(), usedforsecurity=False).hexdigest()
        == hashlib.sha1(s.encode()).hexdigest()
    )


def test_no_script_imports_code_from_tmp():
    bad = []
    for p in SOURCES:
        for n, line in enumerate(p.read_text(encoding="utf-8").split("\n"), 1):
            if re.search(r"sys\.path\.(insert|append)\([^)]*[\"']/tmp[\"']", line):
                bad.append(f"{_rel(p)}:{n}")
    assert not bad, f"sys.path points at world-writable /tmp: {bad}"


def test_tls_verification_is_never_hardcoded_off():
    """verify=False is banned; curl --insecure exists only behind the explicit
    opt-in in scripts/fetch_textbooks.py (OKAE_NCERT_INSECURE_TLS=1)."""
    src = (ROOT / "scripts" / "fetch_textbooks.py").read_text(encoding="utf-8")
    assert "verify=False" not in src
    assert not re.search(r"""["']--insecure["']\s*,""", src), (
        "curl --insecure must be added conditionally, not hardcoded in argv"
    )
    assert "OKAE_NCERT_INSECURE_TLS" in src
    for p in SOURCES:
        assert "verify=False" not in p.read_text(encoding="utf-8"), (
            f"verify=False in {_rel(p)}"
        )


def test_hub_downloads_are_revision_pinned():
    src = (ROOT / "scripts" / "quantize_embedder.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    calls = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and n.func.attr == "from_pretrained"
        and n.args
        and isinstance(n.args[0], ast.Constant)
        and "/" in str(n.args[0].value)  # a hub id, not a local dir
    ]
    assert calls
    for c in calls:
        assert "revision" in {k.arg for k in c.keywords}, (
            f"quantize_embedder.py:{c.lineno} from_pretrained without revision="
        )


def test_ncert_tls_verification_is_opt_out_only(monkeypatch):
    import importlib

    ft = importlib.import_module("scripts.fetch_textbooks")
    monkeypatch.delenv("OKAE_NCERT_INSECURE_TLS", raising=False)
    assert ft._ncert_insecure_tls() is False
    assert ft._curl_tls_flags() == []
    for bad in ("", "0", "true", "yes"):
        monkeypatch.setenv("OKAE_NCERT_INSECURE_TLS", bad)
        assert ft._curl_tls_flags() == [], bad
    monkeypatch.setenv("OKAE_NCERT_INSECURE_TLS", "1")
    assert ft._curl_tls_flags() == ["--insecure"]


def test_every_nosec_carries_a_reason_and_a_test_id():
    """A bare `# nosec` silences every check on the line. Require the form
    `# <reason>  # nosec BXXX` so each acceptance is explained and scoped."""
    bad = []
    for p in SOURCES:
        for n, line in enumerate(p.read_text(encoding="utf-8").split("\n"), 1):
            if "nosec" not in line or "tests/" in _rel(p):
                continue
            m = re.search(r"#\s*(\S.*?)\s+#\s*nosec\s+B\d+(,B\d+)*\s*$", line)
            if not m:
                bad.append(f"{_rel(p)}:{n}")
    assert not bad, f"nosec without reason or test id: {bad}"


# ---- the reachability assumptions behind the dependency advisory triage (security/advisories.json) ----
# 35 advisories in torch, transformers, sentence-transformers and chromadb are recorded as not reachable
# because of how the runtime uses those libraries. That is only true while the facts below hold, so they
# are tested: a change that breaks one fails here and the triage has to be redone.
APP_SOURCES = sorted((ROOT / "app").rglob("*.py"))


def _calls(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Attribute):
                base = f.value.id if isinstance(f.value, ast.Name) else (
                    f.value.attr if isinstance(f.value, ast.Attribute) else "")
                yield node, base, f.attr
            elif isinstance(f, ast.Name):
                yield node, "", f.id


def test_runtime_never_loads_a_model_file_or_remote_code_by_hand():
    """Class A (untrusted model, checkpoint or config leads to code execution), D (torch.jit, lstm_cell),
    E (transformers image loading) and F (save_pretrained): none of those entry points is called in app/."""
    forbidden_attrs = {"from_pretrained", "save_pretrained", "load_state_dict", "lstm_cell"}
    bad = []
    for p in APP_SOURCES:
        src = p.read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node, base, name in _calls(tree):
            if name in forbidden_attrs:
                bad.append(f"{_rel(p)}:{node.lineno} {name}()")
            if base == "torch" and name == "load":
                bad.append(f"{_rel(p)}:{node.lineno} torch.load()")
            if base == "jit" or (base == "torch" and name in ("jit", "compile")):
                bad.append(f"{_rel(p)}:{node.lineno} torch.jit")
            for kw in node.keywords:
                if kw.arg == "trust_remote_code" and not (isinstance(kw.value, ast.Constant) and kw.value.value is False):
                    bad.append(f"{_rel(p)}:{node.lineno} trust_remote_code")
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                mods = [node.module or ""]
            for m in mods:
                if m == "transformers" or m.startswith("transformers.") or m == "pickle" or m.startswith("torch.jit"):
                    bad.append(f"{_rel(p)}:{node.lineno} import {m}")
    assert not bad, f"model-loading or unsafe-deserialisation entry points in app/ (redo the advisory triage): {bad}"


def test_the_embedding_model_is_loaded_in_one_place_from_configuration():
    """The one model the runtime loads through sentence-transformers is named by deployment configuration,
    never by a request."""
    sites = []
    for p in APP_SOURCES:
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for node, _base, name in _calls(tree):
            if name in ("SentenceTransformer", "CrossEncoder"):
                sites.append((_rel(p), node))
    assert [s[0] for s in sites] == ["app/services/rag.py"], [s[0] for s in sites]
    arg = sites[0][1].args[0]
    assert isinstance(arg, ast.Name) and arg.id == "model_name"
    rag = (ROOT / "app" / "services" / "rag.py").read_text(encoding="utf-8")
    built = [n for n, _b, name in _calls(ast.parse(rag)) if name == "TunedSTEmbedder"]
    assert len(built) == 1
    first = built[0].args[0] if built[0].args else {k.arg: k.value for k in built[0].keywords}.get("model_name")
    options = [first.body, first.orelse] if isinstance(first, ast.IfExp) else [first]
    assert all(isinstance(o, ast.Name) and o.id.startswith("EMBEDDING_MODEL") for o in options), \
        "the model name must be a configuration constant"
    assert "EMBEDDING_MODEL" in ast.unparse(first), ast.unparse(first)
    assert "request." not in rag, "rag.py must not read the HTTP request"


def test_chroma_runs_embedded_never_as_a_server():
    """Class C: the chromadb advisories are about its HTTP server and its multi-tenant authorisation."""
    bad, embedded = [], 0
    for p in APP_SOURCES + [ROOT / "gunicorn.conf.py"]:
        src = p.read_text(encoding="utf-8")
        for node, base, name in _calls(ast.parse(src)):
            if base == "chromadb" and name in ("HttpClient", "AsyncHttpClient", "Client", "CloudClient"):
                bad.append(f"{_rel(p)}:{node.lineno} chromadb.{name}")
            if base == "chromadb" and name == "PersistentClient":
                embedded += 1
    assert not bad, bad
    assert embedded == 1
    for unit in (ROOT / "deploy").rglob("*.service"):
        assert "chroma run" not in unit.read_text(encoding="utf-8"), unit


def test_the_hub_is_forced_offline_by_default():
    cfg = (ROOT / "app" / "config.py").read_text(encoding="utf-8")
    assert 'os.environ.setdefault("HF_HUB_OFFLINE", "1")' in cfg
    assert 'os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")' in cfg
