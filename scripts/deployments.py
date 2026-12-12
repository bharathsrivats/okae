#!/usr/bin/env python3
"""Deployment and partner tracker for OKAE.

  add <id> --organization ... --stage ... --country ...   create or update an entry
  stage <id> <stage> [--note "..."]                        move an entry to a new stage
  photo <id> <file> [<file> ...]                           add photos (metadata removed, resized)
  list                                                     plain table of all entries
  render                                                   refresh the table in deployments/README.md

The folder defaults to ../deployments; override with --root DIR or env OKAE_DEPLOYMENTS_DIR.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

STAGES = ("interested", "pilot", "deployment", "scaled", "paused", "ended")
CONSENTS = ("none", "no-children", "school-written-consent")
ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_SIDE = 1600
QUALITY = 85
START, END = "<!-- registry:start -->", "<!-- registry:end -->"
REQUIRED = ("id", "organization", "stage", "country", "our_owner", "status_note", "consent_photos", "photos", "updated")
INT_FIELDS = ("devices", "schools", "students_approx")
STR_FIELDS = ("organization", "country", "region", "curriculum", "our_owner",
              "partner_contact_role", "status_note")


class UserError(Exception):
    pass


def _valid_date(v):
    if not (isinstance(v, str) and DATE_RE.match(v)):
        return False
    try:
        datetime.date.fromisoformat(v)
    except ValueError:
        return False
    return True


def validate_entry(e):
    errs = []
    if not isinstance(e, dict):
        return ["entry is not an object"]
    for k in REQUIRED:
        if k not in e:
            errs.append(f"missing field: {k}")
    i = e.get("id")
    if not (isinstance(i, str) and ID_RE.match(i)):
        errs.append("id must use only lowercase letters, digits and hyphens (for example example-school)")
    if e.get("stage") not in STAGES:
        errs.append(f"stage must be one of: {', '.join(STAGES)}")
    if e.get("consent_photos") not in CONSENTS:
        errs.append(f"consent_photos must be one of: {', '.join(CONSENTS)}")
    for k in INT_FIELDS:
        v = e.get(k)
        if v is not None and (not isinstance(v, int) or isinstance(v, bool) or v < 0):
            errs.append(f"{k} must be a whole number or empty")
    for k in STR_FIELDS:
        v = e.get(k)
        if v is not None and not isinstance(v, str):
            errs.append(f"{k} must be text")
    for k in ("organization", "country", "our_owner"):
        if not (isinstance(e.get(k), str) and e[k].strip()):
            errs.append(f"{k} must not be empty")
    role = e.get("partner_contact_role") or ""
    if "@" in role or re.search(r"\d{5,}", role.replace(" ", "")):
        errs.append("partner_contact_role must be a role only (no email or phone number)")
    s = e.get("started")
    if s is not None and not _valid_date(s):
        errs.append("started must be YYYY-MM-DD or empty")
    if not _valid_date(e.get("updated")):
        errs.append("updated must be YYYY-MM-DD")
    ph = e.get("photos")
    if not isinstance(ph, list) or not all(isinstance(p, str) for p in ph):
        errs.append("photos must be a list of paths")
    return errs


def validate_registry(data):
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        return ["registry must be an object with an entries list"]
    errs, seen = [], set()
    for n, e in enumerate(data["entries"], 1):
        for m in validate_entry(e):
            errs.append(f"entry {n}: {m}")
        if isinstance(e, dict):
            if e.get("id") in seen:
                errs.append(f"entry {n}: duplicate id {e.get('id')}")
            seen.add(e.get("id"))
    return errs


def load(root):
    path = root / "registry.json"
    if not path.is_file():
        raise UserError(f"Cannot find {path}")
    try:
        data = json.loads(path.read_text())
    except ValueError as exc:
        raise UserError(f"{path} is not valid JSON: {exc}")
    errs = validate_registry(data)
    if errs:
        raise UserError("registry.json has problems:\n  " + "\n  ".join(errs))
    return data


def save(root, data):
    errs = validate_registry(data)
    if errs:
        raise UserError("Not saved, because:\n  " + "\n  ".join(errs))
    path = root / "registry.json"
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def today():
    return datetime.date.today().isoformat()


def find(data, id_):
    for e in data["entries"]:
        if e["id"] == id_:
            return e
    raise UserError(f"No entry with id '{id_}'. Add it first with: add {id_} --organization ... --stage ... --country ...")


def check_id(id_):
    if not ID_RE.match(id_):
        raise UserError(f"'{id_}' is not a valid id. Use lowercase letters, digits and hyphens, like example-school.")


# ---- commands ----------------------------------------------------------------------------

def cmd_add(root, a):
    check_id(a.id)
    data = load(root)
    existing = next((e for e in data["entries"] if e["id"] == a.id), None)
    if existing is None:
        for need in ("organization", "stage", "country"):
            if getattr(a, need) is None:
                raise UserError(f"A new entry needs --{need}.")
        e = {"id": a.id, "organization": None, "stage": None, "country": None, "region": None,
             "started": None, "devices": None, "schools": None, "students_approx": None,
             "curriculum": None, "our_owner": "Bharath", "partner_contact_role": None,
             "status_note": "", "consent_photos": "none", "photos": [], "updated": today()}
        data["entries"].append(e)
    else:
        e = existing
    for k in ("organization", "stage", "country", "region", "started", "devices", "schools",
              "students_approx", "curriculum", "our_owner", "partner_contact_role",
              "status_note", "consent_photos"):
        v = getattr(a, k)
        if v is not None:
            e[k] = v
    e["updated"] = today()
    save(root, data)
    print(("Updated " if existing else "Added ") + a.id)
    return 0


def cmd_stage(root, a):
    if a.stage not in STAGES:
        raise UserError(f"'{a.stage}' is not a stage. Choose one of: {', '.join(STAGES)}")
    data = load(root)
    e = find(data, a.id)
    e["stage"] = a.stage
    if a.note is not None:
        e["status_note"] = a.note
    e["updated"] = today()
    save(root, data)
    print(f"{a.id} is now: {a.stage}")
    return 0


def _to_clean_jpeg(src, dest):
    from PIL import Image, ImageOps, UnidentifiedImageError
    tmpdir = None
    try:
        path = Path(src)
        if path.suffix.lower() in (".heic", ".heif"):
            if shutil.which("sips") is None:
                raise UserError(f"Cannot read {path.name}: HEIC photos need macOS (the sips tool). "
                                "Convert it to JPEG first, or run this on the Mac.")
            tmpdir = tempfile.mkdtemp()
            conv = Path(tmpdir) / "c.jpg"
            r = subprocess.run(["sips", "-s", "format", "jpeg", str(path), "--out", str(conv)],
                               capture_output=True, text=True)
            if r.returncode != 0 or not conv.is_file():
                raise UserError(f"Could not convert {path.name} from HEIC.")
            path = conv
        try:
            with Image.open(path) as im:
                im = ImageOps.exif_transpose(im)
                im.load()
                im = im.convert("RGB")
        except (UnidentifiedImageError, OSError):
            raise UserError(f"{Path(src).name} is not an image I can read.")
        im.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
        clean = Image.frombytes("RGB", im.size, im.tobytes())
        clean.save(dest, "JPEG", quality=QUALITY, optimize=True)
    finally:
        if tmpdir:
            shutil.rmtree(tmpdir, ignore_errors=True)


def cmd_photo(root, a):
    data = load(root)
    e = find(data, a.id)
    if e["consent_photos"] == "none":
        raise UserError(f"Photos are not allowed for '{a.id}' because consent_photos is \"none\". "
                        f"If the partner agrees, set it with: add {a.id} --consent-photos no-children "
                        f"(or school-written-consent when children's faces are visible).")
    for f in a.files:
        if not Path(f).is_file():
            raise UserError(f"File not found: {f}")
    folder = root / "photos" / a.id
    folder.mkdir(parents=True, exist_ok=True)
    for f in a.files:
        n = 1
        while (folder / f"{a.id}-{n:02d}.jpg").exists() or f"photos/{a.id}/{a.id}-{n:02d}.jpg" in e["photos"]:
            n += 1
        dest = folder / f"{a.id}-{n:02d}.jpg"
        _to_clean_jpeg(f, dest)
        e["photos"].append(f"photos/{a.id}/{dest.name}")
        e["updated"] = today()
        save(root, data)
        print(f"Added {dest.relative_to(root)}")
    return 0


def _fmt(v):
    return "" if v is None else str(v)


def cmd_list(root, a):
    data = load(root)
    cols = ("id", "organization", "stage", "country", "devices", "students", "photos", "updated")
    rows = [[e["id"], e["organization"], e["stage"], e["country"], _fmt(e["devices"]),
             _fmt(e["students_approx"]), str(len(e["photos"])), e["updated"]] for e in data["entries"]]
    if not rows:
        print("No entries yet.")
        return 0
    w = [max(len(c), *(len(r[i]) for r in rows)) for i, c in enumerate(cols)]
    print("  ".join(c.ljust(w[i]) for i, c in enumerate(cols)))
    for r in rows:
        print("  ".join(c.ljust(w[i]) for i, c in enumerate(r)))
    return 0


def _cell(v):
    return _fmt(v).replace("|", "/").replace("\n", " ")


def render_block(data):
    es = data["entries"]
    if not es:
        return "_No entries yet._"
    out = ["| Id | Organization | Stage | Country | Started | Devices | Students | Photos | Updated | Note |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for e in es:
        out.append("| " + " | ".join(_cell(x) for x in (
            e["id"], e["organization"], e["stage"], e["country"], e["started"], e["devices"],
            e["students_approx"], len(e["photos"]), e["updated"], e["status_note"])) + " |")
    for e in es:
        if e["photos"]:
            out += ["", f"**{_cell(e['organization'])}** ({e['id']})", ""]
            out.append(" ".join(f'<img src="{p}" width="160" alt="{e["id"]}">' for p in e["photos"]))
    return "\n".join(out)


def cmd_render(root, a):
    data = load(root)
    readme = root / "README.md"
    if not readme.is_file():
        raise UserError(f"Cannot find {readme}")
    text = readme.read_text()
    if START not in text or END not in text or text.index(START) > text.index(END):
        raise UserError(f"{readme.name} must contain the lines {START} and {END}, in that order.")
    head, rest = text.split(START, 1)
    tail = rest.split(END, 1)[1]
    new = head + START + "\n" + render_block(data) + "\n" + END + tail
    if new != text:
        readme.write_text(new)
    print("README table is up to date.")
    return 0


# ---- cli ---------------------------------------------------------------------------------

def _int(v):
    try:
        n = int(v)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{v}' is not a whole number")
    if n < 0:
        raise argparse.ArgumentTypeError("must not be negative")
    return n


class Parser(argparse.ArgumentParser):
    def error(self, message):
        print(f"Error: {message}", file=sys.stderr)
        raise SystemExit(1)


def build():
    p = Parser(description="OKAE deployment and partner tracker")
    p.add_argument("--root", help="deployments folder (default: the repository's deployments/)")
    sub = p.add_subparsers(dest="cmd", required=True, parser_class=Parser)
    a = sub.add_parser("add", help="create or update an entry")
    a.add_argument("id")
    a.add_argument("--organization")
    a.add_argument("--stage")
    a.add_argument("--country")
    a.add_argument("--region")
    a.add_argument("--started", help="YYYY-MM-DD")
    a.add_argument("--devices", type=_int)
    a.add_argument("--schools", type=_int)
    a.add_argument("--students-approx", dest="students_approx", type=_int)
    a.add_argument("--curriculum")
    a.add_argument("--our-owner", dest="our_owner")
    a.add_argument("--partner-contact-role", dest="partner_contact_role")
    a.add_argument("--status-note", dest="status_note")
    a.add_argument("--consent-photos", dest="consent_photos", choices=CONSENTS)
    s = sub.add_parser("stage", help="move an entry to a new stage")
    s.add_argument("id")
    s.add_argument("stage")
    s.add_argument("--note")
    ph = sub.add_parser("photo", help="add photos to an entry")
    ph.add_argument("id")
    ph.add_argument("files", nargs="+")
    sub.add_parser("list", help="print all entries")
    sub.add_parser("render", help="refresh the table in deployments/README.md")
    return p


def main(argv=None):
    a = build().parse_args(argv)
    root = Path(a.root or os.environ.get("OKAE_DEPLOYMENTS_DIR")
                or Path(__file__).resolve().parent.parent / "deployments")
    try:
        if a.cmd == "add":
            if a.stage is not None and a.stage not in STAGES:
                raise UserError(f"'{a.stage}' is not a stage. Choose one of: {', '.join(STAGES)}")
            if a.started is not None and not _valid_date(a.started):
                raise UserError("--started must look like 2026-09-30")
        return {"add": cmd_add, "stage": cmd_stage, "photo": cmd_photo,
                "list": cmd_list, "render": cmd_render}[a.cmd](root, a)
    except UserError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
