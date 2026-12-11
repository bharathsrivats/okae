"""Shipping images are encrypted by default; --no-encrypt is the only way to build an unencrypted (dev/test) image."""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "deploy" / "pi" / "build_image.sh"


def _plan(*args):
    # --plan parses the arguments, prints what would be built and exits before the root check or any disk access
    r = subprocess.run(["bash", str(BUILD), "--plan", *args], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
    return r.returncode, r.stdout + r.stderr


def _field(out, name):
    for line in out.splitlines():
        if line.startswith(name + "="):
            return line.split("=", 1)[1]
    raise AssertionError(f"{name}= not in plan output:\n{out}")


def test_default_build_is_encrypted():
    rc, out = _plan()
    assert rc == 0, out
    assert _field(out, "encrypt") == "1"
    assert _field(out, "flavor") == "pi-lite-box3"


def test_default_with_a_flavor_is_encrypted():
    rc, out = _plan("pi-full-kenya")
    assert rc == 0, out
    assert _field(out, "encrypt") == "1" and _field(out, "flavor") == "pi-full-kenya-box3"


def test_no_encrypt_turns_it_off_and_marks_the_image_unencrypted():
    for args in (("--no-encrypt",), ("--no-encrypt", "pi-lite-india"), ("pi-lite-india", "--no-encrypt")):
        rc, out = _plan(*args)
        assert rc == 0, out
        assert _field(out, "encrypt") == "0", args
        assert _field(out, "flavor").endswith("-UNENCRYPTED-dev"), args


def test_explicit_encrypt_still_accepted_and_conflicting_flags_refused():
    rc, out = _plan("--encrypt")
    assert rc == 0 and _field(out, "encrypt") == "1"
    rc, out = _plan("--encrypt", "--no-encrypt")
    assert rc == 2, out
    rc, out = _plan("--no-encrpyt")  # a misspelt flag must not become a flavor name and silently ship encrypted-or-not
    assert rc == 2, out


def test_help_documents_the_default_and_the_escape_hatch():
    r = subprocess.run(["bash", str(BUILD), "--help"], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
    assert r.returncode == 0, r.stderr
    low = r.stdout.lower()
    assert "--no-encrypt" in low and "encrypted by default" in low
    assert "off by default" not in BUILD.read_text(encoding="utf-8").lower()


def test_the_vault_install_runs_only_on_the_encrypted_path():
    t = BUILD.read_text(encoding="utf-8")
    assert "ENCRYPT=1" in t.split("for a in", 1)[0], "the default must be set before the argument loop"
    assert t.count("install_vault.sh") == 1 and t.index("install_vault.sh") > t.index('if [ "$ENCRYPT" = "1" ]')
