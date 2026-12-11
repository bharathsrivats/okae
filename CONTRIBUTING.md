# Contributing

OKAE is a reference architecture for an offline classroom tutor on a Raspberry Pi 5.
Contributions are welcome when they keep it correct, private and fast on that hardware.

## Conduct and ownership

Everyone contributing is expected to follow [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md). `.github/CODEOWNERS`
names who reviews what; the safety, panic, deploy and workflow paths always get an owner review. The pull
request template lists the evidence a change must show.

## Run the tests

```bash
python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q
```

The full suite (more than 4,000 tests, about a minute on a laptop) must pass before a change is merged. CI runs the same
suite on Python 3.11 with the pinned speech packages, plus a syntax check of the
hand-written JavaScript.

## Pre-commit hooks

`pip install pre-commit && pre-commit install` runs the same ruff check CI blocks on, plus a private-key,
merge-conflict, YAML and large-file check, before every commit. Type errors are caught by
`tests/test_mypy_baseline.py` (nothing new is allowed; see its docstring).

## Run the classroom twin

`scripts/classroom_twin.py` drives the real Flask app with a deterministic fake model that can
add latency, fail, go down, cut a stream, return nothing or emit blocked text. It simulates
English and Spanish students across grades and a teacher, in sequential, six-student and
thirty-student shapes, and grades every turn: a delivered reply or an explicit refusal, the
deterministic care reply and a teacher-visible safety row for every disclosure, no canary token
of one student anywhere in another student's replies, history, exports or model prompts, and
CSRF and login enforced on every write route. It proves the application holds up. It does not
judge answer quality or real model speed; the report ends with an explicit NOT COVERED list.

```bash
.venv/bin/python scripts/classroom_twin.py --smoke --out /tmp/twin            # about 15 s
.venv/bin/python scripts/classroom_twin.py --students 48 --seed 1 --out /tmp/twin1   # about 1 minute
```

Output is `twin_report.json` and `twin_report.md` (full matrix, totals, app-side latency with the
fake model excluded). A small slice runs in CI as `tests/test_classroom_twin_smoke.py`; a known
defect is pinned there as a strict xfail until it is fixed.

## How we work

1. **One change at a time, behind a test that fails first.** Write the test, watch it
   fail for the right reason, make the change, watch it pass. A test that has never
   failed has not been shown to test anything.
2. **Test the path a person uses.** A function-level pass does not count if the real
   route (for example `/api/chat`) is broken. Grade the answer, not the return code.
3. **The benchmarked profile is the rule.** Model and retrieval settings (model,
   temperature, four 350-character passages, 4096-token window) change only with an
   A/B showing correctness and latency, and the maintainer's agreement. Experimental
   switches stay off in `deploy/pi/tutor.env.example` unless that A/B says otherwise.
4. **Privacy fails closed.** If a check cannot run, refuse. Do not add a code path that
   sends student data off the device, or writes on a GET.
5. **Every new table needs a decision** for backup (`scripts/okae_data.py`) and for the
   student's own export; the guard tests fail until you make it.
6. **No outside names in public text.** Docs and screens describe what the system does,
   not which companies it differs from.

## Practical notes

- `app/static/js/chat.js` contains intentional NUL bytes (markdown placeholders). Edit it
  with a byte-safe tool; many editors and `grep` treat it as binary.
- Spanish is supported but not certified; English is the primary language. Say so in any
  change that touches either.
- Load and behaviour tools live in `scripts/` (`classroom_sim.py`, `box_regression.py`,
  `simulate_month.py`, `preflight.py`). Point load tools only at a development device,
  never at one serving children.

## Reporting problems

Bugs: open an issue. Security problems: see `SECURITY.md` and do not open a public issue.
