# OKAE editions

One codebase, two public editions. An edition is a small overlay on `deploy/pi/tutor.env.example`.
No copied code, so a fix made once reaches both. `deploy/pi/setup.sh` installs one with
`OKAE_EDITION=C1|C2` (default C1), writes its overlay into `/etc/okae/tutor.env`, pulls its
models, and refuses C2 on a board with less than 16 GB.

| | C1 (default) | C2 |
|---|---|---|
| Hardware | Pi 5, 8 GB | Pi 5, 16 GB |
| Overlay | `c1-8gb.env` | `c2-16gb.env` |
| Model | `granite4.2:3b` | `gemma4:e4b-it-q4_K_M` (quick answers `granite3.3:2b`) |
| Passages x characters, context | 4 x 350, 4096 | 4 x 350, 4096, answer cap 600 |
| Library | open sources only | open sources only |
| Card image | published (release `v1.0-c1`) | none: install from the code |
| On Pi hardware | encrypted first boot, activation, restart and unlock run on a Pi 5, 8 GB (2026-12-11) | not yet measured |

C1 is published as a ready-to-flash card image with the open library (662,641 passages). C2 installs from the code with
`OKAE_EDITION=C2` on a 16 GB Pi 5; the card image is C1. An install from the code starts with an empty library; the installer says how to add one.

    python3 scripts/edition.py c1       # effective settings of an edition (also c2)

## What is not true yet
- On 2026-12-11 a card flashed from the C1 encrypted image booted on a real Raspberry Pi 5, made its own keys and passwords, showed the starter-key banner and locked the console until activation, forced the teacher password change, answered test questions, and after a power cycle unlocked with the passphrase in about 19 seconds with student data intact. Unlocking with the recovery key was proven on rehearsal cards, not yet on the Pi.
- Heat, memory pressure and Wi-Fi are not yet measured on a Pi for either edition, and every figure for C2 is still unmeasured.
- Which Ollama build the C1 image carries, against the pinned `OKAE_OLLAMA_VERSION` (0.32.4), is not yet recorded; `granite4.2:3b` itself ran on the Pi.
- C2 has no published card image.

## Rules
1. An edition's settings change only with a correctness and latency comparison through the real chat route.
2. No speed claim for an edition is public until it has run on a Pi 5 of its size. Mac numbers are labelled "simulated".
3. Each edition gets its own tag (`vX.Y-c1`, `vX.Y-c2`) from the same commit.
4. Textbooks, embeddings and the vector database never enter git.

## What a Mac simulation can and cannot prove
| Reproduces | Does not reproduce |
|---|---|
| App code, prompts, retrieval, gates, same model file and sampling settings | Speed, first-word time, heat, throttling, memory pressure, Wi-Fi |
| Answer quality, statistically (CPU and GPU runs can differ word for word) | Exact answers bit for bit |

Speed is projected from a calibration run on a real board, per model. No board, no speed claim.

## Showcase questions
`showcase.json` holds target answers written by hand. They are the bar and the grading rubric,
not model output. An entry becomes `captured` only with a record of the real run.
