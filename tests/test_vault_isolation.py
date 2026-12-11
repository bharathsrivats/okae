"""The vault package must stay standard-library only and inert unless the build was provisioned with the flag."""
import ast
import shutil
import subprocess
import sys
from pathlib import Path

from okae_vault import config as CF

ROOT = Path(__file__).resolve().parent.parent


def test_package_imports_only_the_standard_library():
    code = (f"import sys; sys.path.insert(0, {str(ROOT)!r}); import okae_vault.cli, okae_vault.server, okae_vault.ops;"
            "std=set(sys.stdlib_module_names)|{'okae_vault','sitecustomize'};"
            "bad=sorted({m.split('.')[0] for m in sys.modules if m.split('.')[0] not in std and not m.startswith('_')});"
            "print(','.join(bad))")
    out = subprocess.run([sys.executable, "-I", "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "", "non-stdlib modules loaded: " + out.stdout


def test_default_build_is_unchanged_without_the_flag(tmp_path):
    cfg = CF.VaultConfig(flag_file=str(tmp_path / "encrypt.flag"))
    assert not CF.encryption_enabled(cfg)
    (tmp_path / "encrypt.flag").write_text("1\n")
    assert CF.encryption_enabled(cfg)


ALLOWED_MODULE = "okae_vault.passphrase_policy"
ALLOWED_NAME = "passphrase_problems"
VAULT = "okae_vault"


def _literal_prefix(node):
    """The constant text an import argument starts with, and whether the whole argument is constant."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value, True
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, whole = _literal_prefix(node.left)
        if not whole:
            return left, False
        right, whole_r = _literal_prefix(node.right)
        return left + right, whole_r
    if isinstance(node, ast.JoinedStr):
        text = ""
        for v in node.values:
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                text += v.value
            else:
                return text, False
        return text, True
    return "", False


def _is_vault(name: str) -> bool:
    return name == VAULT or name.startswith(VAULT + ".")


def vault_imports(root: Path) -> list[dict]:
    """Every way a file under root/app names the vault package: import, from-import, importlib.import_module and
    __import__ with a literal or concatenated literal. A dynamic import whose text cannot be shown to name some
    other package is reported too (fail closed)."""
    found = []
    for path in sorted((root / "app").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        top = {id(n) for n in tree.body}
        rel = str(path.relative_to(root))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    if _is_vault(a.name):
                        found.append({"file": rel, "line": node.lineno, "kind": "import", "module": a.name,
                                      "names": [], "top": id(node) in top})
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if node.level == 0 and _is_vault(mod):
                    found.append({"file": rel, "line": node.lineno, "kind": "from", "module": mod,
                                  "names": [a.name for a in node.names], "top": id(node) in top})
            elif isinstance(node, ast.Call) and node.args:
                f = node.func
                fname = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
                if fname not in ("import_module", "__import__"):
                    continue
                text, whole = _literal_prefix(node.args[0])
                could_be_vault = _is_vault(text) if whole else (VAULT.startswith(text) or text.startswith(VAULT))
                if could_be_vault:
                    found.append({"file": rel, "line": node.lineno, "kind": fname, "module": text if whole else text + "?",
                                  "names": [], "top": False})
    return found


def guard_problems(root: Path) -> list[str]:
    found = vault_imports(root)
    ok = [f for f in found if f["kind"] == "from" and f["module"] == ALLOWED_MODULE and f["names"] == [ALLOWED_NAME]
          and f["top"]]
    problems = [f"{f['file']}:{f['line']}: {f['kind']} {f['module']} {f['names']}" for f in found if f not in ok[:1]]
    if len(ok) != 1:
        problems.append(f"want exactly one top-level 'from {ALLOWED_MODULE} import {ALLOWED_NAME}' in app/, found {len(ok)}")
    return problems


def test_the_application_imports_one_name_from_the_vault_by_syntax_tree():
    # One recorded exception (D-2, docs/THREAT_MODEL.md "Backup passphrase"): the passphrase policy, a standard-library
    # module, imported at module top so a build without it fails at start, not when the export button is clicked. Any
    # other reference to okae_vault in app/ fails here. Syntax cannot see every dynamic import; this guard stops drift,
    # the security boundary stays the root-owned copy under python3 -I.
    assert guard_problems(ROOT) == [], guard_problems(ROOT)


def _app_copy(tmp_path: Path) -> Path:
    def keep(d, names):
        return [n for n in names if not n.endswith(".py") and not (Path(d) / n).is_dir() or n in ("static", "__pycache__")]
    shutil.copytree(ROOT / "app", tmp_path / "app", ignore=keep)
    assert guard_problems(tmp_path) == []
    return tmp_path


ALLOWED_LINE = f"from {ALLOWED_MODULE} import {ALLOWED_NAME}"


def _plant(root: Path, rel: str, old: str, new: str) -> None:
    p = root / rel
    text = p.read_text(encoding="utf-8")
    assert text.count(old) == 1, (rel, old)
    p.write_text(text.replace(old, new), encoding="utf-8")


def test_guard_catches_a_second_import_on_the_allowed_line(tmp_path):
    root = _app_copy(tmp_path)
    _plant(root, "app/main.py", ALLOWED_LINE + "\n", ALLOWED_LINE + "; import okae_vault.ops\n")
    assert any("okae_vault.ops" in p for p in guard_problems(root))


def test_guard_catches_extra_names_on_the_allowed_import(tmp_path):
    root = _app_copy(tmp_path)
    _plant(root, "app/main.py", ALLOWED_LINE + "\n", ALLOWED_LINE + ", COMMON_WORDS\n")
    assert guard_problems(root)


def test_guard_catches_a_concatenated_import_module(tmp_path):
    root = _app_copy(tmp_path)
    (root / "app" / "sneaky.py").write_text("import importlib\n\n\ndef f():\n"
                                            "    return importlib.import_module('okae_' + 'vault.ops')\n")
    assert any("okae_vault.ops" in p for p in guard_problems(root))
    (root / "app" / "sneaky.py").write_text("def f(m):\n    return __import__(m)\n")       # fully dynamic: fail closed
    assert guard_problems(root)


def test_guard_catches_a_second_file_using_the_allowed_import(tmp_path):
    root = _app_copy(tmp_path)
    (root / "app" / "second.py").write_text(ALLOWED_LINE + "\n")
    assert guard_problems(root)


def test_guard_catches_the_allowed_import_moved_inside_a_function(tmp_path):
    root = _app_copy(tmp_path)
    _plant(root, "app/main.py", ALLOWED_LINE + "\n", "def _late():\n    " + ALLOWED_LINE + "\n")
    assert guard_problems(root)


def test_config_paths_are_overridable_for_tests_and_vms(monkeypatch, tmp_path):
    monkeypatch.setenv("OKAE_VAULT_CONTAINER", str(tmp_path / "x.img"))
    monkeypatch.setenv("OKAE_VAULT_SIZE_MIB", "64")
    cfg = CF.VaultConfig.from_env()
    assert cfg.container.endswith("x.img") and cfg.size_mib == 64


def test_no_source_file_holds_a_literal_key_or_passphrase():
    import re
    for p in (ROOT / "okae_vault").glob("*.py"):
        text = p.read_text(encoding="utf-8")
        assert not re.search(r"[A-Z2-7]{4}(-[A-Z2-7]{4}){12,}", text), p
        assert "password =" not in text.lower() and "passphrase =" not in text.lower().replace("passphrase = normalize", ""), p
