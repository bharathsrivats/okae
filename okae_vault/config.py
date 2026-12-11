"""Where things live. Every path can be overridden by OKAE_VAULT_* so tests and a VM never touch a real device."""
from __future__ import annotations

import os
from dataclasses import dataclass, fields

from . import STICK_FILE, STICK_LABEL, VOLUME_NAME


@dataclass
class VaultConfig:
    container: str = "/var/okae/vault.img"
    mapper: str = VOLUME_NAME
    mountpoint: str = "/srv/okae-vault"
    state_dir: str = "/var/lib/okae-vault"
    book_path: str = "/etc/okae/vault.json"
    run_dir: str = "/run/okae-vault"
    stick_label: str = STICK_LABEL
    stick_file: str = STICK_FILE
    repo_dir: str = ""
    size_mib: int = 4096
    owner: str = ""                                  # the tutor's user: owns the folders inside the volume
    etc_dir: str = "/etc/okae"
    env_file: str = "/etc/okae/vault.env"            # read by the tutor and backup units: points the database into the volume
    flag_file: str = "/etc/okae/encrypt.flag"       # present only on a build provisioned with OKAE_ENCRYPT=1
    page_user: str = "okae-vault"                    # the unprivileged user the door page runs as
    starter_file: str = "/etc/okae/starter.key"     # factory starter key (root 0600), installed by the image build;
                                                     # present only until activation replaces it
    starter_state: str = ""                          # 0644, holds no key: tells the unprivileged app the starter key is
                                                     # in use (written before the volume exists, removed on activation);
                                                     # empty means starter.active beside starter_file (/etc/okae/...)

    @property
    def starter_state_path(self) -> str:
        return self.starter_state or os.path.join(os.path.dirname(self.starter_file), "starter.active")

    @property
    def attempts_path(self) -> str:
        return os.path.join(self.state_dir, "attempts.json")

    @property
    def reveal_file(self) -> str:
        return os.path.join(self.run_dir, "recovery-key.txt")

    @property
    def stick_mount(self) -> str:
        return os.path.join(self.run_dir, "stick")

    @classmethod
    def from_env(cls, env=None) -> VaultConfig:
        """Defaults, then the settings provisioning saved (CONF_PATH), then OKAE_VAULT_* in the environment.
        The saved file matters: the boot units run with no environment, and must still know where the app lives."""
        env = os.environ if env is None else env
        merged = dict(read_conf(env.get("OKAE_VAULT_CONF", CONF_PATH)))
        merged.update({k: v for k, v in env.items() if k.startswith("OKAE_VAULT_")})
        cfg = cls()
        for f in fields(cls):
            v = merged.get("OKAE_VAULT_" + f.name.upper())
            if v is not None:
                setattr(cfg, f.name, int(v) if f.type in ("int", int) else v)
        return cfg


def encryption_enabled(cfg: VaultConfig) -> bool:
    """The one switch. Absent flag file means the standard build: nothing in this package changes the device."""
    return os.path.exists(cfg.flag_file)


CONF_PATH = "/etc/okae/vault.conf"
SAVED = ("repo_dir", "owner", "container", "mountpoint", "mapper", "etc_dir", "env_file", "book_path", "state_dir", "run_dir")


def read_conf(path: str) -> dict:
    out = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for ln in fh:
                ln = ln.strip()
                if ln and not ln.startswith("#") and "=" in ln:
                    k, v = ln.split("=", 1)
                    if k.startswith("OKAE_VAULT_"):
                        out[k] = v
    except OSError:
        pass
    return out


def save_conf(cfg: VaultConfig, path: str) -> None:
    """Written once at provisioning. Holds paths only, never a key."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write("# written by okae-vault provision; paths only\n")
        for name in SAVED:
            fh.write(f"OKAE_VAULT_{name.upper()}={getattr(cfg, name)}\n")
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)
