#!/usr/bin/env python3
"""Set each OpenStax book's licence in the library from the notice printed in the book itself.

    python3 scripts/relabel_openstax.py SIDECAR_DIR LINKS_JSON WORK_DIR REPORT.json   (from the app copy to fix)
A book whose notice cannot be read or found is marked "unverified", never open. Labels only: no text changes."""
import json
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

import requests

from app.services.ingest import _source_label
from app.services.rag import get_collection

OPEN = ("Creative Commons Attribution License", "CC BY 4.0")
NC = ("Creative Commons Attribution-NonCommercial-ShareAlike License", "CC BY-NC-SA 4.0")
UNKNOWN = ("Licence not verified", "unverified")


def classify(text):
    flat = " ".join(text.split()).lower().replace("- ", "-")
    if "noncommercial" in flat or "by-nc" in flat:
        return NC
    if "creative commons attribution 4.0" in flat or "attribution 4.0 international" in flat:
        return OPEN
    return UNKNOWN


def main():
    sidecars, links, work, report = map(Path, sys.argv[1:5])
    work.mkdir(parents=True, exist_ok=True)
    current = {i["meta"]["slug"]: i.get("high_resolution_pdf_url") for i in json.loads(links.read_text())["items"]}
    col, out = get_collection(), {}
    for side in sorted(sidecars.glob("*.pdf.attribution.json")):
        meta = json.loads(side.read_text())
        book = side.name.split(".pdf")[0]
        pdf = work / f"{book}.pdf"
        title = _source_label(pdf, meta)
        licence, why = UNKNOWN, ""
        try:
            url = current.get(book) or meta.get("pdf_url", "")
            if urlparse(url).hostname not in ("assets.openstax.org", "openstax.org"):
                raise ValueError("not an OpenStax address")
            with requests.get(url, stream=True, timeout=(30, 300)) as r:
                r.raise_for_status()
                with pdf.open("wb") as fh:
                    shutil.copyfileobj(r.raw, fh)
            text = subprocess.run(["pdftotext", "-l", "25", str(pdf), "-"], capture_output=True, text=True,
                                  errors="replace", timeout=300, check=True).stdout
            licence = classify(text)
        except Exception as exc:  # one unreadable book stays "unverified" and is listed
            why = f"{type(exc).__name__}: {exc}"[:160]
        finally:
            pdf.unlink(missing_ok=True)
        got = col.get(where={"source": title}, include=["metadatas"])
        for i in range(0, len(got["ids"]), 5000):
            col.update(ids=got["ids"][i:i + 5000], metadatas=[
                {**m, "license": licence[0], "license_short": licence[1]} for m in got["metadatas"][i:i + 5000]])
        out[book] = {"title": title, "licence": licence[1], "passages": len(got["ids"]), "error": why}
        report.write_text(json.dumps(out, indent=1))
        print(book, licence[1], len(got["ids"]), why, flush=True)
    print("relabel finished")


if __name__ == "__main__":
    main()
