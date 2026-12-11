"""Running the commands. Secrets travel through pipe file descriptors, never argv, never a file, never a log.

A Step's argv may hold {fd:NAME}. At run time each is replaced by /dev/fd/N, where N is the read end of a pipe
that already holds the named secret. A dry run prints <fd:NAME> instead and runs nothing.
"""
from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass

from . import VOLUME_NAME
from .keys import Secret
from .slots import Step

_PLACEHOLDER = re.compile(r"\{fd:([a-z_0-9]+)\}")
STDERR_TAIL = 400


class StepFailed(RuntimeError):
    def __init__(self, purpose: str, returncode: int, tail: str):
        super().__init__(f"{purpose} failed (exit {returncode})")
        self.purpose, self.returncode, self.tail = purpose, returncode, tail


@dataclass
class Result:
    returncode: int
    stdout: str = ""
    stderr: str = ""


def render_dry(step: Step) -> str:
    """A step as it would run, secrets shown as <fd:name>. Safe to print and to put in a pull request."""
    return " ".join(_PLACEHOLDER.sub(lambda m: f"<fd:{m.group(1)}>", a) for a in step.argv)


def argv_has_secret(argv, secrets: dict[str, Secret]) -> bool:
    """Used by tests and by the runner as a last guard: a secret value must never be in argv."""
    flat = "\0".join(argv).encode("utf-8", "surrogateescape")
    for s in secrets.values():
        raw = s.reveal()
        if raw and raw in flat:
            return True
    return False


class Runner:
    """`exec_fn(argv, pass_fds) -> Result` is injectable so every flow can be tested without root."""

    def __init__(self, dry_run: bool = False, exec_fn=None, out=None):
        self.dry_run = dry_run
        self.exec_fn = exec_fn or self._real_exec
        self.out = out
        self.ran: list[str] = []

    @staticmethod
    def _real_exec(argv, pass_fds) -> Result:
        p = subprocess.run(argv, capture_output=True, text=True, pass_fds=pass_fds, timeout=600,
                           stdin=subprocess.DEVNULL, env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"})
        return Result(p.returncode, p.stdout, p.stderr)

    def run(self, step: Step, secrets: dict[str, Secret] | None = None) -> Result:
        secrets = secrets or {}
        self.ran.append(render_dry(step))
        if self.dry_run:
            if self.out is not None:
                self.out(("DRY-RUN " if not step.destructive else "DRY-RUN (destructive) ") + step.purpose + ": " + render_dry(step))
            return Result(0)
        names = _PLACEHOLDER.findall(" ".join(step.argv))
        missing = [n for n in names if n not in secrets]
        if missing:
            raise StepFailed(step.purpose, 125, "a required key was not provided")
        rfds = {}
        try:
            for n in dict.fromkeys(names):
                r, w = os.pipe()
                os.write(w, secrets[n].reveal())
                os.close(w)
                rfds[n] = r
            argv = [_PLACEHOLDER.sub(lambda m: f"/dev/fd/{rfds[m.group(1)]}", a) for a in step.argv]
            if argv_has_secret(argv, secrets):
                raise StepFailed(step.purpose, 125, "refusing to put a key on a command line")
            res = self.exec_fn(argv, tuple(rfds.values()))
        finally:
            for r in rfds.values():
                try:
                    os.close(r)
                except OSError:
                    pass
        if res.returncode != 0:
            raise StepFailed(step.purpose, res.returncode, (res.stderr or "")[-STDERR_TAIL:])
        return res

    def run_all(self, steps, secrets=None) -> list[Result]:
        return [self.run(s, secrets) for s in steps]


# ---- step builders (no secrets except by name) -----------------------------------------------------

def mapper_path(name: str = VOLUME_NAME) -> str:
    return f"/dev/mapper/{name}"


def step_allocate(container: str, size_mib: int) -> Step:
    return Step("reserve space for the encrypted volume", ("fallocate", "-l", f"{int(size_mib)}M", container))


def step_format(container: str, secret: str) -> Step:
    return Step("create the encrypted volume (LUKS2, key in slot 0)",
                ("cryptsetup", "luksFormat", "--batch-mode", "--type", "luks2", "--cipher", "aes-xts-plain64",
                 "--key-size", "512", "--hash", "sha256", "--pbkdf", "pbkdf2", "--pbkdf-force-iterations", "1000",
                 "--key-slot", "0", "--key-file", f"{{fd:{secret}}}", container), (secret,), destructive=True)


def step_open(container: str, secret: str, slot: int | None = None, name: str = VOLUME_NAME) -> Step:
    argv = ["cryptsetup", "open", "--type", "luks2", "--key-file", f"{{fd:{secret}}}"]
    if slot is not None:
        argv += ["--key-slot", str(slot)]
    argv += [container, name]
    return Step("open the encrypted volume", tuple(argv), (secret,))


def step_close(name: str = VOLUME_NAME) -> Step:
    return Step("close the encrypted volume", ("cryptsetup", "close", name))


def step_mkfs(name: str = VOLUME_NAME) -> Step:
    return Step("make the file system inside the volume", ("mkfs.ext4", "-q", "-L", "okae-vault", mapper_path(name)))


def step_mount(mountpoint: str, name: str = VOLUME_NAME) -> Step:
    return Step("mount the volume", ("mount", "-o", "nodev,nosuid,noexec,noatime", mapper_path(name), mountpoint))


def step_umount(mountpoint: str) -> Step:
    return Step("unmount the volume", ("umount", mountpoint))


def step_bind(src: str, dst: str) -> Step:
    return Step(f"bind {src} onto {dst}", ("mount", "--bind", src, dst))


def step_dump_json(container: str) -> Step:
    return Step("read the key slot list from the header", ("cryptsetup", "luksDump", "--dump-json-metadata", container))


def step_erase(container: str) -> Step:
    return Step("destroy every key slot (the data becomes unreadable)", ("cryptsetup", "luksErase", "--batch-mode", container),
                destructive=True)
