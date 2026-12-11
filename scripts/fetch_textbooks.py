#!/usr/bin/env python3
"""Mass downloader for OpenStax + NCERT textbooks, with attribution sidecars.

Usage:
  python -m scripts.fetch_textbooks --source openstax            # full catalog
  python -m scripts.fetch_textbooks --source openstax --limit 5  # demo subset
  python -m scripts.fetch_textbooks --source openstax --subject math
  python -m scripts.fetch_textbooks --source ncert               # known good URLs
  python -m scripts.fetch_textbooks --source all                 # everything

Each downloaded PDF gets a sibling .attribution.json with title, license,
canonical URL, subjects, and source. The ingest pipeline picks these up so
ChromaDB metadata carries proper attribution all the way to citations and
the Library UI.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlparse

import requests
import urllib3  # noqa: E402


def _ncert_insecure_tls() -> bool:
    """TLS verification is on by default. NCERT's certificate chain is
    sometimes incomplete; the operator may knowingly set
    OKAE_NCERT_INSECURE_TLS=1 for one run to fetch their public catalog and
    PDFs without verification (PDFs are still checked for the %PDF magic)."""
    return os.environ.get("OKAE_NCERT_INSECURE_TLS") == "1"


if _ncert_insecure_tls():
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


def _curl_tls_flags() -> list[str]:
    return ["--insecure"] if _ncert_insecure_tls() else []

REPO_ROOT = Path(__file__).resolve().parent.parent
CURRICULUM = REPO_ROOT / "curriculum"
OPENSTAX_DIR = CURRICULUM / "openstax"
NCERT_DIR = CURRICULUM / "ncert"

OPENSTAX_LIST_URL = (
    "https://openstax.org/apps/cms/api/v2/pages/"
    "?type=books.Book&format=json&limit=200"
)
OPENSTAX_DETAIL_URL = "https://openstax.org/apps/cms/api/v2/pages/{id}/"
USER_AGENT = (
    "OpenEdTechAIKit/1.0 (https://github.com/bharathsrivats/open-edtech-ai-kit; "
    "noncommercial education tooling)"
)


# --------------------------------------------------------------------------
# OpenStax catalog
# --------------------------------------------------------------------------

def list_openstax_books() -> list[dict]:
    """Return basic metadata for every book in the OpenStax CMS API."""
    r = requests.get(OPENSTAX_LIST_URL, headers={"User-Agent": USER_AGENT}, timeout=60)
    r.raise_for_status()
    return r.json().get("items", [])


def fetch_openstax_detail(book_id: int) -> dict:
    r = requests.get(
        OPENSTAX_DETAIL_URL.format(id=book_id),
        headers={"User-Agent": USER_AGENT},
        timeout=60,
    )
    r.raise_for_status()
    return r.json()


def _safe_filename(slug: str, url: str) -> str:
    """Use the OpenStax slug for the file name to keep citations human-readable."""
    suffix = Path(urlparse(url).path).suffix or ".pdf"
    return f"{slug}{suffix}"


def _download_to(url: str, dest: Path, label: str) -> bool:
    """Stream-download `url` to `dest`. Resumable. Returns True if downloaded."""
    if dest.exists() and dest.stat().st_size > 0:
        print(f"  ✓ already have {dest.name} ({dest.stat().st_size // (1024*1024)} MB)")
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    headers = {"User-Agent": USER_AGENT}
    if tmp.exists():
        headers["Range"] = f"bytes={tmp.stat().st_size}-"
    print(f"  ↓ downloading {label} → {dest.name}", flush=True)
    with requests.get(url, headers=headers, stream=True, timeout=600) as r:
        r.raise_for_status()
        mode = "ab" if "Range" in headers else "wb"
        with open(tmp, mode) as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                if chunk:
                    f.write(chunk)
    tmp.rename(dest)
    print(f"    {dest.stat().st_size // (1024*1024)} MB", flush=True)
    return True


def _write_sidecar(pdf_path: Path, attribution: dict) -> None:
    sidecar = pdf_path.with_suffix(pdf_path.suffix + ".attribution.json")
    sidecar.write_text(json.dumps(attribution, indent=2) + "\n")


def fetch_openstax(
    subject: str | None = None,
    limit: int | None = None,
    include_retired: bool = False,
) -> Iterator[Path]:
    print("→ fetching OpenStax catalog…")
    books = list_openstax_books()
    print(f"  {len(books)} entries in catalog")

    OPENSTAX_DIR.mkdir(parents=True, exist_ok=True)
    yielded = 0

    for entry in books:
        if limit and yielded >= limit:
            break
        try:
            detail = fetch_openstax_detail(entry["id"])
        except requests.RequestException as exc:
            print(f"  ! failed to fetch detail for {entry.get('title')}: {exc}")
            continue

        state = (detail.get("book_state") or "").lower()
        if state != "live" and not include_retired:
            continue

        subjects = [s.get("subject_name") for s in detail.get("book_subjects", [])]
        if subject and not any(subject.lower() in (s or "").lower() for s in subjects):
            continue

        pdf_url = detail.get("low_resolution_pdf_url") or detail.get("high_resolution_pdf_url")
        if not pdf_url:
            print(f"  ! no PDF URL for {detail.get('title')}, skipping")
            continue

        slug = detail.get("meta", {}).get("slug") or f"book-{entry['id']}"
        dest = OPENSTAX_DIR / _safe_filename(slug, pdf_url)

        try:
            _download_to(pdf_url, dest, detail.get("title", slug))
        except requests.RequestException as exc:
            print(f"  ! download failed for {detail.get('title')}: {exc}")
            continue

        _write_sidecar(dest, {
            "title": detail.get("title"),
            "publisher": "OpenStax (Rice University)",
            "license": detail.get("license_name", "Creative Commons Attribution License"),
            "license_version": detail.get("license_version", "4.0"),
            "license_short": "CC BY 4.0",
            "source_url": detail.get("meta", {}).get("html_url"),
            "pdf_url": pdf_url,
            "subjects": subjects,
            "source": "OpenStax",
            "slug": slug,
            "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        })
        yielded += 1
        yield dest

    print(f"→ OpenStax: downloaded {yielded} new file(s).")


# --------------------------------------------------------------------------
# NCERT catalog
# --------------------------------------------------------------------------

# NCERT publishes 800+ textbooks across Classes 1-12, multiple subjects, and
# many languages (English, Hindi, Urdu, Sanskrit, regional languages). Each
# is listed at https://ncert.nic.in/textbook.php as
# `textbook.php?<code>=0-<chapter_count>`, and chapter PDFs live at
# https://ncert.nic.in/textbook/pdf/<code><NN>.pdf.
#
# Rather than hand-curating, we scrape the catalog page once at install time
# and download every chapter of every book in parallel.
NCERT_LISTING_URL = "https://ncert.nic.in/textbook.php"

# First-letter prefix -> class number. NCERT's filenames encode class as
# the first character of the textbook code (a=1 ... l=12).
_CLASS_BY_PREFIX = {chr(ord("a") + i): i + 1 for i in range(12)}

# Best-effort subject decoder from the trailing code parts. Highly imperfect
# (NCERT codes are inconsistent), but turns "fecu1" → "Curiosity (Science)"
# for the common cases. Anything we can't classify falls back to "Multi-subject".
_SUBJECT_HINTS = [
    # Newer National Curriculum Framework series (post-2024 NEP-2020)
    ("cu",   "Curiosity (Science, NEW)"),
    ("ru",   "Sarangi (Hindi, NEW)"),
    ("rd",   "Mridang (English, NEW)"),
    ("po",   "Poorvi (English, NEW)"),
    ("sa",   "Santoor (Hindi, NEW)"),
    ("an",   "Anandam (Math, NEW)"),
    ("jm",   "Joyful Mathematics (NEW)"),
    # v4.2.5 user-feedback fix — the NEP-2020 Class 6 Math book is
    # "Ganita Prakash" with code `gp`. Pre-fix this fell through to
    # "Multi-subject" and the 11 chapters of Class 6 Math were
    # invisible to subject-filtered retrieval + mis-labeled in the
    # citation pills.
    ("gp",   "Mathematics — Ganita Prakash (NEW)"),
    ("mp",   "Mathematics — Ganita Prakash (NEW)"),  # Class 7+ NEW math
    ("kb",   "Khwabon ke Par (Urdu, NEW)"),
    ("kr",   "Kriti (Art Education, NEW)"),
    ("ky",   "Kavyam (Sanskrit, NEW)"),
    ("ep",   "Exploring Society (Social Science, NEW)"),
    ("hl",   "Honeysuckle (English, legacy Class 6)"),
    ("pw",   "Performance & Wellness (Health/PE, NEW)"),
    ("of",   "Office Procedures (Vocational)"),
    ("eo",   "Engineering / Vocational"),
    ("es",   "Economics (Social Science)"),
    ("lm",   "Languages / Literature (multi)"),
    ("mo",   "Math Old"),
    ("pg",   "Programming / Vocational"),
    ("va",   "Vocational Adv."),
    ("vc",   "Vocational Computer"),
    ("ve",   "Vocational English"),
    ("vh",   "Vocational Health"),
    ("vs",   "Vasant (Hindi)"),
    ("vt",   "Vocational Tech"),
    ("vw",   "Vocational Welfare"),
    ("we",   "Workplace English"),
    ("ct",   "Computing / Tech"),
    ("da",   "Data / Stats"),
    ("df",   "Design / Fashion"),
    ("fc",   "Foundation Course"),
    ("gd",   "Geography (Detailed)"),
    ("hc",   "Honeycomb (English)"),
    ("oc",   "Other Course"),
    ("pc",   "Physical Education / Practice"),
    # Classic series
    ("mr",   "Hindi (Rimjhim)"),
    ("mm",   "English (Marigold)"),
    ("mh",   "Mathematics (Math Magic)"),
    ("hd",   "Honeydew (English)"),
    ("hs",   "History"),
    ("gs",   "Geography"),
    ("cv",   "Civics / Political Science"),
    ("sc",   "Science"),
    ("ss",   "Social Science"),
    ("ec",   "Economics"),
    ("ev",   "Environmental Studies"),
    ("ee",   "English Reader"),
    ("kk",   "Kshitij (Hindi Literature)"),
    ("be",   "Beehive (English)"),
    ("ff",   "First Flight (English)"),
    ("ps",   "Psychology"),
    ("py",   "Psychology"),
    ("ph",   "Physics"),
    ("ch",   "Chemistry"),
    ("bo",   "Biology"),
    ("ma",   "Mathematics"),
]


def _decode_ncert_code(code: str) -> dict:
    """Return {class, subject, language} guesses from a textbook code."""
    cls = _CLASS_BY_PREFIX.get(code[0], 0)
    subject = "Multi-subject"
    language = "English"  # default; NCERT translates many books, codes vary
    body = code[1:]       # strip class prefix
    for hint, label in _SUBJECT_HINTS:
        if hint in body:
            subject = label
            break
    if "rd" in body or body.startswith("h"):  # Hindi
        language = "Hindi"
    return {"class_level": f"Class {cls}" if cls else "Unknown", "subject": subject, "language": language}


_CACHED_LISTING = REPO_ROOT / "curriculum" / "_manifests" / "ncert_listing.html"


def _scrape_ncert_codes() -> list[tuple[str, int]]:
    """Get (code, max_chapter) pairs.

    NCERT's HTTPS is intermittently broken from Python's TLS stack on macOS,
    but `curl --insecure` works fine. We try requests first; on TLS error we
    fall back to curl. We also cache the listing on disk so re-runs are
    network-free.
    """
    import re
    import subprocess

    html = ""
    if _CACHED_LISTING.exists() and _CACHED_LISTING.stat().st_size > 100_000:
        html = _CACHED_LISTING.read_text(errors="replace")
        print(f"  using cached listing ({_CACHED_LISTING.stat().st_size // 1024} KB)")
    else:
        # Try `requests` first.
        try:
            r = requests.get(
                NCERT_LISTING_URL, headers={"User-Agent": USER_AGENT},
                timeout=60, verify=not _ncert_insecure_tls(),
            )
            r.raise_for_status()
            html = r.text
        except requests.RequestException:
            # Fall back to curl.
            print("  requests failed, falling back to curl"
                  + (" --insecure" if _ncert_insecure_tls() else
                     " (set OKAE_NCERT_INSECURE_TLS=1 to skip TLS verification)"))
            try:
                r = subprocess.run(
                    ["curl", "-sSL", "--max-time", "60", *_curl_tls_flags(),
                     "-A", USER_AGENT, NCERT_LISTING_URL],
                    capture_output=True, text=True, timeout=90,
                )
                if r.returncode == 0:
                    html = r.stdout
            except (subprocess.SubprocessError, FileNotFoundError):
                pass
        if html:
            _CACHED_LISTING.parent.mkdir(parents=True, exist_ok=True)
            _CACHED_LISTING.write_text(html)

    if not html:
        raise RuntimeError("Could not fetch NCERT listing (HTTPS + curl both failed)")

    pattern = re.compile(r"textbook\.php\?([a-z0-9]+)=0-(\d+)")
    seen = set()
    out = []
    for m in pattern.finditer(html):
        code, n = m.group(1), int(m.group(2))
        if code in seen or not code or len(code) < 3:
            continue
        seen.add(code)
        out.append((code, n))
    return out


def fetch_ncert(max_books: int | None = None,
                max_workers: int = 16) -> Iterator[Path]:
    print("→ scraping NCERT catalog…")
    try:
        codes = _scrape_ncert_codes()
    except requests.RequestException as exc:
        print(f"  ! could not reach NCERT listing: {exc}")
        return iter([])
    print(f"  {len(codes)} textbooks in catalog")

    if max_books:
        codes = codes[:max_books]

    NCERT_DIR.mkdir(parents=True, exist_ok=True)

    # Collect every (url, code, chapter_label, dest, meta) tuple we need to fetch.
    jobs: list[dict] = []
    for code, max_ch in codes:
        meta = _decode_ncert_code(code)
        slug = f"NCERT_Class{meta['class_level'].split()[-1]}_{code}"
        book_dir = NCERT_DIR / slug
        for ch in ["ps"] + [f"{i:02d}" for i in range(1, max_ch + 1)]:
            # NCERT codes from the listing already end with "1" (e.g. "gecu1",
            # "aajm1"), so the chapter PDF URL is just <code><chapter>.pdf —
            # no extra digit.
            url = f"https://ncert.nic.in/textbook/pdf/{code}{ch}.pdf"
            dest = book_dir / f"{code}{ch}.pdf"
            jobs.append({
                "url": url, "dest": dest, "code": code,
                "ch": ch, "max_ch": max_ch, "meta": meta,
            })
    print(f"  {len(jobs)} candidate chapter PDFs to fetch")

    # Parallel download. Skip silently on 404 (NCERT's listing is sometimes
    # inconsistent with what's actually published).
    from concurrent.futures import ThreadPoolExecutor, as_completed
    downloaded = 0
    skipped = 0
    failed = 0

    import subprocess as _sp

    def _curl_download(url: str, dest: Path) -> str:
        """Download with curl (TLS verified unless OKAE_NCERT_INSECURE_TLS=1).
        Returns 'ok', '404', or 'fail'. Never raises."""
        tmp = dest.with_suffix(".part")
        try:
            r = _sp.run(
                ["curl", "-sSL", "--max-time", "60", *_curl_tls_flags(),
                 "--connect-timeout", "10",
                 "--retry", "2", "--retry-delay", "1",
                 "--fail",
                 "-A", USER_AGENT, "-o", str(tmp), url],
                capture_output=True, timeout=120,
            )
        except _sp.TimeoutExpired:
            tmp.unlink(missing_ok=True)
            return "fail"
        if r.returncode == 0 and tmp.exists() and tmp.stat().st_size > 1024:
            with open(tmp, "rb") as f:
                magic = f.read(5)
            if magic == b"%PDF-":
                tmp.rename(dest)
                return "ok"
        if tmp.exists():
            tmp.unlink(missing_ok=True)
        # curl exit 22 = HTTP error (404/etc); 35 = SSL error.
        if r.returncode == 22:
            return "404"
        return "fail"

    def _write_ncert_sidecar(job):
        ch = job["ch"]
        chapter_label = (
            "Preface & Index" if ch == "ps"
            else f"Chapter {int(ch)}"
        )
        cls = job["meta"]["class_level"]
        subject = job["meta"]["subject"]
        language = job["meta"]["language"]
        _write_sidecar(job["dest"], {
            "title": f"NCERT {cls} · {subject} · {chapter_label} ({job['code']})",
            "publisher": "National Council of Educational Research and Training (NCERT), India",
            "license": "Government of India open educational resource",
            "license_short": "NCERT (Govt. of India)",
            "source_url": "https://ncert.nic.in/textbook.php",
            "pdf_url": job["url"],
            "subjects": [subject],
            "class_level": cls,
            "language": language,
            "source": "NCERT",
            "ncert_code": job["code"],
            "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        })

    def _try_download(job):
        # NCERT's HTTPS rejects Python's `requests` under load (intermittent
        # TLS EOFs). curl --insecure is rock-solid. Use it directly.
        if job["dest"].exists() and job["dest"].stat().st_size > 0:
            return job, "have"
        job["dest"].parent.mkdir(parents=True, exist_ok=True)
        status = _curl_download(job["url"], job["dest"])
        if status == "ok":
            _write_ncert_sidecar(job)
        return job, status

    yielded: list[Path] = []
    progress_step = max(1, len(jobs) // 40)
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futures = [ex.submit(_try_download, j) for j in jobs]
        for i, fut in enumerate(as_completed(futures), 1):
            job, status = fut.result()
            if status == "ok":
                downloaded += 1
                yielded.append(job["dest"])
            elif status == "have":
                skipped += 1
            elif status == "404":
                skipped += 1
            else:
                failed += 1
            if i % progress_step == 0 or i == len(jobs):
                print(f"  [{i}/{len(jobs)}] +{downloaded} new, {skipped} skipped, {failed} failed",
                      flush=True)

    print(f"→ NCERT: {downloaded} new file(s), {skipped} already-present/404, {failed} failed.")
    for p in yielded:
        yield p


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main() -> int:
    p = argparse.ArgumentParser(description="Bulk download OER textbooks.")
    p.add_argument("--source", choices=["openstax", "ncert", "all"], default="openstax")
    p.add_argument("--subject", default=None,
                   help="Filter by OpenStax subject (math, science, ...)")
    p.add_argument("--limit", type=int, default=None,
                   help="OpenStax: only download N books (for testing)")
    p.add_argument("--max-books", type=int, default=None,
                   help="NCERT: only first N textbooks from the catalog")
    p.add_argument("--workers", type=int, default=16,
                   help="NCERT: parallel download workers (default 16)")
    p.add_argument("--include-retired", action="store_true",
                   help="Include retired OpenStax editions (default: skip)")
    args = p.parse_args()

    sources = (
        ["openstax", "ncert"] if args.source == "all" else [args.source]
    )
    total = 0
    for src in sources:
        if src == "openstax":
            for _ in fetch_openstax(
                subject=args.subject, limit=args.limit,
                include_retired=args.include_retired,
            ):
                total += 1
        elif src == "ncert":
            for _ in fetch_ncert(max_books=args.max_books, max_workers=args.workers):
                total += 1
    print(f"\nDone. {total} new file(s) downloaded.")
    print("Now run: PYTHONPATH=. .venv/bin/python scripts/ingest_curriculum.py curriculum/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
