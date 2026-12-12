# Bring your own curriculum

How a school or ministry turns its own books (PDF, EPUB, text) into a library the OKAE box can search, and loads it onto the box so the app behaves exactly as it does with the shipped library. Read `LICENSES_CONTENT.md` first: you load only books you have the right to use.

Sections 3 to 7 and the unpack in section 8 were run on 2026-12-11 with a small test book on a laptop. What was not run is listed at the end of section 9.

## 1. What you build, in one view

The box answers from one Chroma collection. You build an identical one on a normal computer, then copy its folder to the box.

| Item | Value the box expects |
|---|---|
| Embedding model | `ibm-granite/granite-embedding-30m-english`, 384 dimensions, vectors normalised |
| Chunking | 1024 characters per passage, 200 characters overlap (stride 824), cut within one page, passages of 100 characters or fewer dropped |
| PDF text | `pdftotext -layout`, one page at a time; the page number is stored |
| Text files | split into 3000-character pages (the page number is a position in the file, not a printed page) |
| Vector store | Chroma, collection `curriculum_v4`, cosine distance |
| Stamp | collection metadata `okae:embedder` holds the model name; the app reads it and refuses a mismatch |
| On the build computer | `<checkout>/data/chroma/` (a `chroma.sqlite3` file plus one folder named by a long id) |
| On the box | `<install folder>/data/chroma/`, the same layout. The install folder is where `deploy/pi/setup.sh` ran, usually `~/open-edtech-ai-kit` |
| Other files the app needs | None. There is no separate keyword index or manifest: keyword checks run in memory on the passages that come back. `data/library_cache.json` is rebuilt by the app when absent |

Fields stored on every passage: `source` (the title shown as the citation), `page`, `type` (always `curriculum`), `publisher`, `license`, `license_short`, `source_url`, `pdf_url`, `provider`, `subjects`, `class_level`, `language`.

## 2. Requirements

| Need | Detail |
|---|---|
| Computer | A normal laptop or server. An ARM laptop running macOS is the only machine used so far; Linux needs the same packages. An x86 Linux server should build the index, but copying it to the box has not been tried |
| Python | 3.11 |
| `pdftotext` | Required for PDFs. macOS: `brew install poppler`. Debian or Ubuntu: `sudo apt install poppler-utils` |
| Packages | `chromadb==0.5.23` and `sentence-transformers==3.3.1` (pinned in `requirements.txt`). The box runs the same Chroma version; a different version can fail to open the folder |
| Disk | 1 GB free for the tools and model, plus room for your books and index |
| Memory | The test run peaked at about 0.65 GB. Keep 2 GB free |
| Time | 100 pages (355 passages) took 4.2 seconds on an M4-class laptop, so about 1 minute per 1,000 pages. A computer without a graphics accelerator was not measured: plan for several times longer. One run only, treat it as a rough guide |
| Internet | Once, to fetch the Python packages and the model. Ingest itself runs offline |

## 3. Set up the build folder

```bash
git clone <public OKAE repository address> okae-build
cd okae-build
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Fetch the embedding model into the folder's own cache, `hub/`. The app reads only this cache and never downloads on its own:

```bash
HF_HUB_CACHE="$PWD/hub" HF_HUB_OFFLINE=0 .venv/bin/python -c "
from sentence_transformers import SentenceTransformer
m = SentenceTransformer('ibm-granite/granite-embedding-30m-english', device='cpu')
print('cached, dimension', m.get_sentence_embedding_dimension())"
```

Success: the last line says `cached, dimension 384` and `hub/models--ibm-granite--granite-embedding-30m-english` exists (about 60 MB).

For every command below, run from the `okae-build` folder, with the cache variable set in the same terminal:

```bash
export HF_HUB_CACHE="$PWD/hub"
```

To work on a computer with no internet, run the model fetch on another computer and copy the `hub/` folder across.

## 4. Prepare the books

The ingest reads `.pdf` and `.txt` only.

- **PDF with selectable text:** use as is. A scanned PDF holds pictures, not text, and yields nothing: run it through an OCR tool first.
- **EPUB:** convert to text, then ingest the text file.
  ```bash
  pandoc book.epub -t plain --wrap=none -o mybooks/book.txt
  ```
  (Calibre's `ebook-convert book.epub book.pdf` keeps real page numbers, so the citation says the printed page; it was not run here.)
- **Text:** plain UTF-8.

Put each pack of books in its own folder, and beside each file write a record named `<file name>.attribution.json` (so `book.pdf.attribution.json`):

```json
{"title": "Geography, Grade 6",
 "publisher": "Example School Board",
 "license": "Full licence text or a link to it",
 "license_short": "CC BY 4.0",
 "source_url": "https://example.org/book",
 "source": "Example School Board",
 "subjects": ["geography"],
 "class_level": "6",
 "language": "en"}
```

How each field is used:

| Field | Effect in the app |
|---|---|
| `title` | The citation the student sees, and the identity of the book. Two books with the same title replace each other, so keep titles unique. Without a record the file name is used and no licence is stored |
| `source` | Stored as the passage's `provider`. Use the **same value for every book of your school or ministry**: the default grounding rule needs 3 passages from one provider to treat an answer as grounded. It is also the name on the on/off switch in the Library page |
| `subjects` | List of words, stored as a comma-separated text. Shown in the Library page |
| `class_level` | `6`, `Class 6` or `Grade 6`. Quizzes and exams use it to pick books for the student's grade (one grade of reach). Chat answers do not filter by it. Words `primary school`, `middle school`, `high school` are also understood |
| `language` | Stored and shown in the Library page. It does not change search. A book whose title contains `(Urdu`, `(Hindi` or `(Sanskrit` is hidden from students whose profile language differs, unless they ask for it |
| `license`, `license_short`, `publisher`, `source_url` | Shown in the Library and Credits pages |

For many books, write one record per book with a small script. Keep the PDFs and records together in a folder you will also copy to the box (section 8, step 6).

## 5. Ingest

```bash
.venv/bin/python -m scripts.ingest_curriculum path/to/mypack/
```

It walks the folder, one book at a time, and writes into `data/chroma/` of this checkout. On success each book prints `N chunks in S s`, and the last line reads `Done. N chunks across M PDF(s) ... 0 timed out, 0 errored.` At the end it prints an optional invitation to register the pack on a public page. Ignore it: nothing is sent.

- A book that takes longer than 90 seconds is skipped and counted as timed out. For long books set `PER_PDF_TIMEOUT=1800` in front of the command, and re-run any skipped book.
- Re-running a book replaces its passages. After a crash or power cut, re-run that book.
- A `.txt` file between `*** START OF ... ***` and `*** END OF ... ***` marker lines keeps only the text between them.

## 6. Add to the open library, or replace it

The model is fixed by the library itself (its stamp, or its absence on the shipped C1 library), so you never choose it: a new empty library is built with the model in section 1, and an existing library keeps the model that built it.

**Replace (your books only).** Use a fresh checkout, as in section 3. The result is your library alone.

**Add (open library plus your books).** Copy the box's current index to the build computer, ingest into it, copy it back.

1. On the box: `sudo systemctl stop edtech-tutor`, then copy `<install folder>/data/chroma` to the build computer (section 8, route C or B), into `okae-build/data/chroma`. Start the tutor again on the box while you build.
2. Read the stamp and make sure the model it names is in `hub/`:
   ```bash
   .venv/bin/python - <<'PY'
   from app.services.rag import get_collection
   c = get_collection(); print(c.metadata, c.count())
   PY
   ```
   The shipped C1 card library carries no stamp (`metadata` shows only `hnsw:space: cosine`, dimension 384). The app treats an unstamped library as built with `BAAI/bge-small-en-v1.5`, so to add books to the C1 library you must embed them with that model, not the Granite model of section 1. Fetch it into `hub/` with the command in section 3, changing the model name to `BAAI/bge-small-en-v1.5`. Both models give 384 dimensions, so a wrong choice raises no error and silently returns wrong passages. A library you build from scratch with this guide is stamped and uses the Granite model. Then ingest as in section 5. The app picks the stamped model by itself; do not set `EMBEDDING_MODEL`.
3. Copy the folder back to the box (section 8). This replaces the box's index with your enlarged copy, so anything the box indexed meanwhile (a teacher upload) is lost: do it in one sitting, and re-upload afterwards if needed.

**Remove one book** (works on either kind of library):

```bash
.venv/bin/python - <<'PY'
from app.services.rag import get_collection
c = get_collection(); title = "Geography, Grade 6"
n = len(c.get(where={"source": title}, include=[])["ids"])
c.delete(where={"source": title}); print("removed", n, "left", c.count())
PY
```

Deleted text can stay inside the file. To hand an index to anyone else, rebuild it fresh from the books instead.

## 7. Check the result before it goes near a box

Inspect the collection:

```bash
.venv/bin/python - <<'PY'
from app.services.rag import get_collection
c = get_collection()
print("collection :", c.name, "| passages:", c.count())
print("metadata   :", c.metadata)
got = c.get(limit=1, include=["embeddings", "metadatas"])
print("dimension  :", len(got["embeddings"][0]))
print("fields     :", sorted(got["metadatas"][0]))
seen = {}
for m in c.get(include=["metadatas"])["metadatas"]:
    seen[m["source"]] = seen.get(m["source"], 0) + 1
for s, n in sorted(seen.items()):
    print("source     :", s, "|", n, "passages")
PY
```

Success: collection `curriculum_v4`; metadata has `'hnsw:space': 'cosine'` and `okae:embedder`; dimension `384`; the twelve fields in section 1; every book listed with a plausible passage count (roughly 3.5 per page of text). A book missing or with 0 passages means no text was read.

Ask the library a question through the same function the app uses:

```bash
.venv/bin/python - "How long is the river Zelmora?" <<'PY'
import sys
from app.services.rag import retrieve
r = retrieve(sys.argv[1])
print("matched:", r["matched"], "| tightly_grounded:", r["tightly_grounded"])
for s in r["sources"]:
    print(f'  distance {s["distance"]}  score {1 - s["distance"]:.3f}  {s["source"]} p.{s["page"]}  [{s["provider"]}]')
    print("   ", s["excerpt"][:140])
PY
```

Replace the question with one whose answer you know sits in your books. Success: the first line printed is the right book and page, with a score near 0.8 or above (distance 0.30 or less). A line `rag_pack_filter_resolve_failed ... outside of application context` is a log note from running outside the web app and is harmless here.

Then, with the tutor on the box, ask 20 questions whose answers are in your books (each answer should cite the right book and page) and 5 that your books cannot answer (the tutor should say so and invent no source). Read a few passages at random: page headers, exercise lists and markup lower accuracy.

A real library reports `tightly_grounded: True` for a question the books cover, because many passages agree. A library of one short book may report `False`: the passage is found but the tutor then answers from general knowledge, labelled as such.

## 8. Load it onto the box

What lives where: the index (`data/chroma`), the models and the voices are on the memory card. They are **not** inside the encrypted volume. The encrypted volume holds the student database, backups, logs, telemetry, secrets and teacher uploads (`curriculum/uploads`). So the index can be copied whether the volume is unlocked or not. The tutor service, however, only starts once the volume is unlocked, so the restart in step 5 needs an unlocked box (unlock as the box's own page tells you).

Package the library on the build computer:

```bash
tar -C data -cf okae-library.tar chroma
shasum -a 256 okae-library.tar > okae-library.tar.sha256
```

On the box, find the install folder once: `systemctl show edtech-tutor -p WorkingDirectory` (below, `INSTALL`).

**Step 1. Stop the service** (on the box): `sudo systemctl stop edtech-tutor`

**Step 2. Get the file there.** Choose one route.

- **Route A, network copy.** The box must accept SSH (a box set up for development does; a box in classroom mode may not). From the build computer:
  `scp okae-library.tar okae-library.tar.sha256 USER@BOX:INSTALL/`
- **Route B, USB stick.** Copy the two files to a USB stick, plug it into the box (screen and keyboard attached), and copy them to `INSTALL/`. This needs no network and no SSH.
- **Route C, the card in a Linux computer.** Power the box off, put its card in a reader, mount the larger partition, and place the files in `INSTALL/`. A Mac cannot read the card's file system without extra software: use route A or B.

**Step 3. Unpack, check, swap** (on the box, in `INSTALL`):

```bash
shasum -a 256 -c okae-library.tar.sha256          # must print: okae-library.tar: OK
mv data/chroma data/chroma.before-$(date +%Y%m%d)  # keeps the old index until you are sure
tar -C data -xf okae-library.tar
rm -f data/library_cache.json data/library_cache.fingerprint.json
chown -R "$(stat -c %U .)":"$(stat -c %G .)" data/chroma   # the install user must own it
```

**Step 4. Copy the books** so citations open the PDF: put the PDFs and their `.attribution.json` records in `INSTALL/curriculum/<your pack folder>/` (not in `uploads`).

**Step 5. Start and test:** `sudo systemctl start edtech-tutor`. Open the Library page: every book appears with its licence. Ask the question from section 7 in the chat and look for the citation.

**Step 6. Tidy.** When all is well, delete `data/chroma.before-*` and the `.tar` files to free the card.

Way back: stop the service, delete `data/chroma`, rename `data/chroma.before-*` to `data/chroma`, start the service.

Do not copy a whole working card to make a second box: it carries student records. Follow `docs/BOX_CLONE.md`.

A teacher can also upload a PDF from the Library page. That indexes it on the box itself, one book at a time, with the box's slow processor and no sidecar record (so no licence or grade is stored). Use it for a single extra file, not for a library.

## 9. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `Could not read this PDF. Install pdftotext` | Install poppler (section 2). A scanned PDF with no text raises no error but gives 0 passages: use OCR first |
| `0 chunks` for a book | The file has no text layer, or fewer than 100 characters a page |
| `TIMEOUT after 90s, skipping` | Raise `PER_PDF_TIMEOUT` and re-run that book |
| Error about the model or the offline cache at ingest | The model is not in `hub/`, or `HF_HUB_CACHE` is not set in this terminal. Redo section 3 |
| `This library was built with X. Set EMBEDDING_MODEL to it.` or `would return wrong passages` | The folder was built with a model other than the one the app expects. Do not set `EMBEDDING_MODEL` by hand against a stamped library; fetch the stamped model into `hub/` instead, or rebuild from scratch |
| Book count lower than expected | Two books share one `title`, so the second replaced the first. Make titles unique |
| Question is answered, but "from general knowledge" | Few passages agree, or `source` differs between books. Use one `source` value; add more of the relevant book |
| Library page empty after the copy | The service was not restarted, or `data/chroma` is owned by another user: redo step 3 |
| Tutor fails to start after the copy | `journalctl -u edtech-tutor -n 50`. Most often a Chroma version mismatch or ownership. Use the way back above |
| Citation will not open the PDF | The PDF is not under `curriculum/`, or its record's `title` differs from the stored `source` |
| Slow ingest | A computer with no accelerator is several times slower; leave it running |

What was not run, so treat it as unproven: the copy onto a real box (the tar was unpacked into a second copy of the code on the build computer and answered the same question identically); routes A, B and C; building on Linux or on an x86 server and loading the result on the box; a box in classroom mode with SSH; Calibre conversion; books above 100 pages beyond the timing run; accuracy of any real library, which you must measure with your own questions.

## 10. Rights and responsibility

You load only content you own or hold a licence to use on a device like this, and you record that licence in each book's `license` and `license_short`. The project distributes no textbooks and holds no rights in yours. Do not put a library built from restricted books on a device or image you pass to another organisation. The code licence allows you to sell a box; content has its own terms (`docs/LICENSING.md`).

## 11. Measure your own deployment

Published figures describe the project's own index and questions. Write a question set from your curriculum before tuning, keep part of it unseen, run it through the chat route, and have a person grade every answer as correct, minor error or major error.
