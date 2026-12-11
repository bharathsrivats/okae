#!/usr/bin/env python3
"""Re-ingest OpenStax books whose index is short, with the library's own ingestion code.

    python3 scripts/repair_openstax.py SIDECAR_DIR WORK_DIR REPORT.jsonl   (run from the app copy to be repaired)
Downloads one book at a time from its recorded OpenStax address, counts the passages today's code gets from it and,
only when that is over 10% more than the library holds under the same title, replaces that title's passages.
A title the library does not already hold is left alone. Resumes from REPORT.jsonl."""
import json
import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse

import requests

from app.services.ingest import _source_label, chunk_page, extract_pages, ingest_pdf
from app.services.rag import get_collection


def main():
    sidecars, work, report = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    work.mkdir(parents=True, exist_ok=True)
    done = {json.loads(x)["book"] for x in report.read_text().splitlines() if '"error"' not in x} if report.exists() else set()
    col = get_collection()
    for side in sorted(sidecars.glob("*.pdf.attribution.json")):
        meta = json.loads(side.read_text())
        rec = {"book": side.name.split(".pdf")[0]}
        if rec["book"] in done:
            continue
        pdf = work / side.name.replace(".attribution.json", "")
        try:
            url = meta.get("pdf_url", "")
            if urlparse(url).hostname not in ("assets.openstax.org", "openstax.org"):
                raise ValueError("not an OpenStax address")
            title = _source_label(pdf, meta)
            have = len(col.get(where={"source": title}, include=[])["ids"])
            rec.update(title=title, had=have)
            if have:
                with requests.get(url, stream=True, timeout=(30, 300)) as r:
                    r.raise_for_status()
                    with pdf.open("wb") as fh:
                        shutil.copyfileobj(r.raw, fh)
                shutil.copy(side, work / side.name)
                rec["would"] = sum(len(chunk_page(t)) for _, t in extract_pages(pdf))
                if rec["would"] > have * 1.1:
                    rec["now"] = ingest_pdf(pdf, source_name=title)
        except Exception as exc:  # one bad book must not stop the rest; it is reported
            rec["error"] = f"{type(exc).__name__}: {exc}"[:200]
        finally:
            pdf.unlink(missing_ok=True)
        with report.open("a") as fh:
            fh.write(json.dumps(rec) + "\n")
        print(rec, flush=True)
    print("repair finished")


if __name__ == "__main__":
    main()
