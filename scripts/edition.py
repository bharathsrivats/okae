#!/usr/bin/env python3
"""Editions C1 and C2: the Pi template plus one small overlay each.

    python3 scripts/edition.py c1|c2                     print the effective settings (reads only)
    python3 scripts/edition.py --get EDITION KEY [ENV_FILE]   print one effective value
    python3 scripts/edition.py --models EDITION [ENV_FILE]    print the models to pull, one per line
        (with ENV_FILE, a value set in that file wins: what a kept tutor.env will really run)
    python3 scripts/edition.py --library EDITION          print "open" (C1, C2)
    python3 scripts/edition.py --check-memory EDITION [MEMINFO]
                                                          exit 1 with a message if the board is too small
    python3 scripts/edition.py --apply EDITION ENV_FILE   write the edition's settings into ENV_FILE

Edition names are case-insensitive. Used by deploy/pi/setup.sh (OKAE_EDITION).
"""
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OVERLAYS = {"c1": "c1-8gb.env", "c2": "c2-16gb.env"}
LIBRARY = {"c1": "open", "c2": "open"}
MEMORY_GB = {"c1": 8, "c2": 16}
# A 16 GB Pi 5 reports about 15.9 GiB and an 8 GB one about 7.9 GiB; 12 GiB separates them.
SIXTEEN_GB_FLOOR_KB = 12 * 1024 * 1024
USAGE = __doc__.split("\n\n")[1]


def parse(path):
    out = {}
    for line in Path(path).read_text().splitlines():
        m = re.match(r"^([A-Z0-9_]+)=(.*)$", line)
        if m:
            out[m.group(1)] = m.group(2).split("#")[0].strip()
    return out


def name_of(raw):
    name = str(raw).strip().lower()
    if name not in OVERLAYS:
        sys.exit(f"Unknown edition '{raw}'. Choose C1 or C2.")
    return name


def overlay(name):
    return parse(ROOT / "editions" / OVERLAYS[name_of(name)])


def effective(name, live=None):
    base = parse(ROOT / "deploy" / "pi" / "tutor.env.example")
    base.update(overlay(name))
    if live and Path(live).is_file():
        base.update(parse(live))
    return base


def models(name, live=None):
    env = effective(name, live)
    out = []
    for key in ("OLLAMA_MODEL", "OLLAMA_MODEL_FAST"):
        if env.get(key) and env[key] not in out:
            out.append(env[key])
    return out


def mem_total_kb(meminfo):
    try:
        m = re.search(r"^MemTotal:\s+(\d+)\s+kB", Path(meminfo).read_text(), re.M)
    except OSError:
        return None
    return int(m.group(1)) if m else None


def check_memory(name, meminfo="/proc/meminfo"):
    """Return an error message, or None when the board has enough memory. Fails closed."""
    name = name_of(name)
    if MEMORY_GB[name] < 16:
        return None
    kb = mem_total_kb(meminfo)
    if kb is None:
        return (f"Edition {name.upper()} needs a 16 GB board, and this board's memory could not be read "
                f"from {meminfo}. Install Edition C1 instead: sudo OKAE_EDITION=C1 bash deploy/pi/setup.sh")
    if kb < SIXTEEN_GB_FLOOR_KB:
        return (f"Edition {name.upper()} needs a 16 GB board; this one has {kb / 1024 / 1024:.1f} GiB. "
                f"Its model would not fit. Install Edition C1 instead: "
                f"sudo OKAE_EDITION=C1 bash deploy/pi/setup.sh")
    return None


def apply(name, env_file):
    """Set every key any edition sets: old active lines of those keys go, one marked block with this
    edition's effective values is appended (a key only another edition sets falls back to the
    template, or is left out when the template has none), everything else stays. Switching from C2
    to C1 therefore leaves nothing of C2. Rewrites in place so the file keeps its owner and mode.
    Idempotent."""
    name = name_of(name)
    path = Path(env_file)
    eff = effective(name)
    keys = sorted(set().union(*(overlay(n) for n in OVERLAYS)), key=lambda k: (k not in overlay(name), k))
    settings = {k: eff[k] for k in keys if k in eff}
    settings["OKAE_EDITION"] = name.upper()
    drop = set(keys) | {"OKAE_EDITION"}
    marker = re.compile(r"^# Edition [A-Z0-9]+ \(written by setup\.sh")
    kept = [line for line in path.read_text().splitlines()
            if not marker.match(line)
            and not any(re.match(rf"^\s*{re.escape(k)}=", line) for k in drop)]
    while kept and not kept[-1].strip():
        kept.pop()
    block = [f"# Edition {name.upper()} (written by setup.sh {date.today().isoformat()}; "
             f"editions/{OVERLAYS[name]})"] + [f"{k}={v}" for k, v in settings.items()]
    with open(path, "r+") as fh:
        fh.seek(0)
        fh.write("\n".join(kept + [""] + block) + "\n")
        fh.truncate()


def main(argv):
    if len(argv) == 1 and not argv[0].startswith("-"):
        for key, value in sorted(effective(argv[0]).items()):
            print(f"{key}={value}")
        return 0
    if len(argv) in (3, 4) and argv[0] == "--get":
        print(effective(argv[1], *argv[3:]).get(argv[2], ""))
        return 0
    if len(argv) in (2, 3) and argv[0] == "--models":
        print("\n".join(models(*argv[1:])))
        return 0
    if len(argv) == 2 and argv[0] == "--library":
        print(LIBRARY[name_of(argv[1])])
        return 0
    if len(argv) in (2, 3) and argv[0] == "--check-memory":
        err = check_memory(argv[1], *argv[2:])
        if err:
            print(f"ERROR: {err}", file=sys.stderr)
            return 1
        return 0
    if len(argv) == 3 and argv[0] == "--apply":
        apply(argv[1], argv[2])
        return 0
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
