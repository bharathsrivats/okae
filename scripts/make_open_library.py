#!/usr/bin/env python3
"""Edition C library: copy only redistributable passages, with their embeddings, into a new library.

    python3 scripts/make_open_library.py SOURCE_CHROMA_DIR NEW_CHROMA_DIR
Nothing is re-read from PDFs or re-embedded: the new library is a space-saving
copy-on-write clone (macOS cp -c) with every other passage deleted. For measuring only: deleted text can linger
in the file, so a library to be SHARED must be exported fresh, never handed over as this clone. Allow-list: Wikimedia/Kiwix, Project Gutenberg and OpenStax. A passage whose
licence says NC or ND is dropped whatever its provider. NCERT, CK-12 and local files are never copied.
Writes NEW_CHROMA_DIR/CONTENTS.json with counts by provider and licence: read it before sharing anything."""
import collections
import json
import re
import subprocess
import sys
from pathlib import Path

import chromadb

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services import chroma_quiet  # noqa: E402

KEEP = ("kiwix", "gutenberg", "openstax")


def allowed(meta):
    provider = str((meta or {}).get("provider", "")).lower()
    licence = f"{(meta or {}).get('license_short', '')} {(meta or {}).get('license', '')}"
    if "openstax" in provider and (meta or {}).get("license") != "Creative Commons Attribution License":
        return False
    return any(k in provider for k in KEEP) and not re.search(r"\bNC\b|\bND\b|non.?commercial|no.?deriv", licence, re.I)


def main():
    src_dir, new_dir = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
    if (new_dir / "CONTENTS.json").exists():
        sys.exit("the new library already exists")
    if not new_dir.exists():
        subprocess.run(["cp", "-Rc", str(src_dir), str(new_dir)], check=True)
    col = chromadb.PersistentClient(path=str(new_dir), settings=chroma_quiet.settings()).get_collection(
        "curriculum_v4")
    kept, dropped, drop_ids, total, offset = collections.Counter(), collections.Counter(), [], col.count(), 0
    while offset < total:
        got = col.get(limit=5000, offset=offset, include=["metadatas"])
        if not got["ids"]:
            break
        offset += len(got["ids"])
        for pid, m in zip(got["ids"], got["metadatas"]):
            key = f"{(m or {}).get('provider', '?')} | {(m or {}).get('license_short', '?')}"
            if allowed(m):
                kept[key] += 1
            else:
                dropped[key] += 1
                drop_ids.append(pid)
    for i in range(0, len(drop_ids), 5000):
        col.delete(ids=drop_ids[i:i + 5000])
        print("removed", min(i + 5000, len(drop_ids)), "of", len(drop_ids), flush=True)
    (new_dir / "CONTENTS.json").write_text(json.dumps(
        {"source_passages": total, "kept": dict(kept), "dropped": dict(dropped), "total_kept": col.count()}, indent=2))
    print("done", col.count())


if __name__ == "__main__":
    main()
