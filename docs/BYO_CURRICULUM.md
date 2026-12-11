# Bring your own curriculum

How the OKAE index is built, so a technical team can reproduce the method with content it has
the rights to. Read `LICENSES_CONTENT.md` first.

Status: written from the code on 2026-12-07. Not yet replayed on a clean machine, so treat
timings and counts as unproven until the replay record is added here.

## 1. What you need
- Python 3.11+ with `pip install -r requirements.txt`
- `pdftotext` (macOS: `brew install poppler`; Debian: `apt install poppler-utils`).
  It is required for PDFs.
- Build on a laptop or server, then copy the finished index to the Pi.
- Disk: our compressed index is about 7 GB and our compressed source files about 24 GB.

## 2. The recipe (the values that must match)
| Setting | Value |
|---|---|
| Chunk size | 1024 characters (256 tokens at 4 characters each) |
| Overlap | 200 characters |
| Shortest chunk kept | more than 100 characters |
| Shortest ZIM article kept | 200 characters |
| PDF text | `pdftotext -layout`, one page at a time |
| Plain text | split into 3000-character pages |
| Search model | new library: `ibm-granite/granite-embedding-30m-english`; ours was built with `BAAI/bge-small-en-v1.5` |
| Vector store | ChromaDB, cosine distance, collection `curriculum_v4` |

The same model must build and query a library. The app records it on the library and refuses a mismatch.
Our published results used the older model; a library built with the new one has not been benchmarked.

## 3. Prepare your sources
Put PDFs or `.txt` files in `curriculum/<pack>/`. Beside each file add
`<file name>.attribution.json`:

```json
{"title": "Biology, Grade 9", "publisher": "Ministry of Education",
 "license": "full licence text or URL", "license_short": "CC BY 4.0",
 "source_url": "https://example.org/book", "source": "MoE",
 "subjects": ["biology"], "class_level": "9", "language": "en"}
```
`title` becomes the citation the student sees. A file without this record is cited by file name
and carries no licence, so do not ship it.

## 4. Build
```bash
python -m scripts.ingest_curriculum curriculum/<pack>/
```
For Kiwix ZIM files (https://download.kiwix.org/zim/):
```bash
python -m scripts.ingest_zim data/zim/<file>.zim --label "Simple Wikipedia" --max 300000
```
`--max` defaults to 5000 articles, which silently truncates a large file.

`PER_PDF_TIMEOUT` (default 90 seconds) skips a PDF that takes too long. The summary line counts
timeouts and errors: re-run those with a higher value.

Public source packs we have scripts for: `python -m scripts.fetch_extras --pack gutenberg`.

## 5. Check the index before trusting it
1. The ingest summary shows 0 timed out and 0 errored.
2. The Library page lists every source with its licence.
3. Ask 20 questions whose answers you know are in your books. Each answer should cite the right page.
4. Ask 5 questions your books cannot answer. The tutor should not invent a source.
5. Read passages at random. Page headers, exercise lists and web markup are noise that lowers accuracy.

## 6. Rules we learned the hard way
- Clean the text before embedding. Web markup left in a ZIM extract once added about 367,000
  junk passages to our index.
- Re-ingesting a source replaces its passages, but not atomically: after a crash, re-run it.
- Strip printed exercises and answer-choice lists from passages (`OKAE_STRIP_EXERCISES`).
- More passages are not free on a Pi: each one adds to the wait for the first word.
- A keyword grader overstates accuracy. Read the answers.

## 7. Measure your own deployment
Our published figures describe our index and our questions. Write your own question set from
your curriculum before tuning, keep part of it unseen, run it through the real chat route,
and have a person grade every answer as correct, minor error or major error.

## FAQ
**Can I use your index?** No. It contains content we may not redistribute.
**Can I sell a box?** The code licence allows it. Content and some libraries have their own terms
(`docs/LICENSING.md`).
**Another language?** Use content and an embedding model suited to it, then rebuild and measure.
Our Spanish answers have not had native review.
**Does the box need the internet?** Not to run. You need it to download models and sources once.
**How big can the library be?** The open library of the card image holds 662,641 passages on an 8 GB Pi 5.
