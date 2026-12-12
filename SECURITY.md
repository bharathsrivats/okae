# Security policy

OKAE runs in classrooms, on a device a child uses. A report that a student's data could reach another student, a third party or the internet is the most serious kind we receive.

## Reporting a vulnerability

Use GitHub's private route: **Security → Report a vulnerability** on this repository. Please do not open a public issue for a vulnerability, and never include real student data in a report. A description or a synthetic reproduction is enough.

What helps: the version or commit, the steps, what you expected, what happened, and whether a student's records, the teacher console or the device itself is affected.

## In scope

- Any path by which one student can read or change another student's records.
- Any path by which student data, voice, photos or recovery material leaves the device.
- Sign-in, PIN lockout, idle sign-out, the setup wizard and teacher-console authorization.
- Anything that writes through a GET request or bypasses the anti-forgery check.
- The safety layer: what is refused, what the crisis listener recognizes, and what reaches the teacher.
- The installer and the classroom network: open ports, default credentials, published secrets.

## What the code guarantees, and the test that defends it

A guarantee without a failing-first test is an intention. Each line below names its test.

| Guarantee | Defended by |
|---|---|
| Student data stays on the device; the model stack is forced offline | `tests/test_static_security_guards.py` |
| A child's disclosure is answered and reaches the teacher before the rate limit, the busy queue or any other gate | `tests/test_crisis_before_every_gate.py` |
| The crisis listener runs on every free-text surface | `tests/test_panic_every_surface.py` |
| A full student context can never push the safety rules out of the model's window | `tests/test_prompt_budget.py` |
| No student can reach another's records | `tests/test_cross_student_isolation.py` |
| No GET request writes | `tests/test_get_has_no_side_effects.py` |
| The first teacher account needs the installer's one-time code from any device but the kit's own screen | `tests/test_setup_code.py` |
| A teacher can reset a student's PIN; the PIN is never logged or echoed | `tests/test_teacher_pin_reset.py` |
| An open console learns of a new alert without a reload, and the check never keeps an idle session alive | `tests/test_alert_watch.py` |
| Log lines do not carry what a request contained | `tests/test_log_privacy.py` |
| A failed answer shows the child a plain sentence, never internal error text | `tests/test_chat_stream_error.py` |
| Every table has a decision for backup and for the student's own export | `tests/test_backup_covers_every_table.py`, `tests/test_export_completeness.py` |
| A classroom of simulated students and a teacher holds these properties together | `tests/test_classroom_twin_smoke.py` |

**Fail closed** is the rule throughout: when a check cannot run, the request is refused.

What is *not* guaranteed is written down too: [`docs/THREAT_MODEL.md`](docs/THREAT_MODEL.md) lists each residual risk and each claim that has not been verified on a device, and [`deploy/pi/SECURITY_BEFORE_PILOT.md`](deploy/pi/SECURITY_BEFORE_PILOT.md) lists the decisions left to the deployer.

## Stolen devices

In the standard build the student database is encrypted with a key that sits on the same card, so this protects a copied database file, not a copied card. The encrypted build: student data in a LUKS2 volume whose key is kept off the memory card (a school USB stick every day, a teacher passphrase when the stick is absent, a recovery key held by the deploying team; the project holds no key). Since 2026-12-11 the encrypted build is the default for shipping images (`deploy/pi/build_image.sh`; `--no-encrypt` builds an unencrypted image for development and testing only). Tested on a Linux virtual machine with the real encryption tools, on the reference device's hardware (encryption operations, 17 of 17), and end to end on a real Raspberry Pi 5 on 2026-12-11: a card flashed from the encrypted C1 image booted, made its own keys and passwords, showed the red starter-key banner and kept the console locked until activation (passphrase twice, acknowledgement, the 69-character recovery key, its last four), forced the teacher password change, answered test questions, and after a power cycle showed the locked page and unlocked with the passphrase in about 19 seconds with student data intact. Unlocking with the recovery key was proven on rehearsal cards, not yet on the Pi. Design: [`docs/KEY_MANAGEMENT.md`](docs/KEY_MANAGEMENT.md).

## Static analysis

`bandit` 1.9.4 over `app/` and `scripts/`, 30,635 lines, measured 2026-11-10. This is a scan, not an audit. The result is no high and no medium finding, and 161 low findings that are not triaged one by one.

Every high and medium finding was read in context. The 44 accepted in place each carry a one-line reason and a test id on the line: SQL assembled only from fixed names with every value bound (34), the development bind address (1), fixed local addresses in benchmark scripts (6) and developer file paths (3). `tests/test_static_security_guards.py` fails on any suppression that lacks a reason.

## Dependencies

**Policy.** `requirements.txt` holds ranges, plus the pins that carry a written reason (`av`, `torch`, `chromadb`, `sentence-transformers`). `requirements.lock` is the exact resolution: 122 runtime packages, no development tools. `scripts/make_sbom.py` turns the lock into a CycloneDX 1.5 bill of materials for the release workflow. Dependabot proposes updates weekly. An update is taken as a patch or minor bump with the full suite green; a pinned package or a major bump is recorded here instead, and a bump that touches the device runtime is tried on a device first.

**The audit is not clean, and this is why.** `pip-audit` against the lock reports **35 advisories in 4 packages** (2026-11-11). All four are the pinned machine-learning packages.

| Package (locked) | Advisories | Fixed in | Why it is not upgraded |
|---|---|---|---|
| `transformers` 4.46.3 | 26 | 4.48 to 5.10 | Held by the `chromadb` pin, which caps `tokenizers` |
| `torch` 2.9.1 | 5 | 2.10.0, 2.13.0 | Capped below 2.10 for wheels on the device's processor |
| `chromadb` 0.5.23 | 3 | none listed | Pinned by the benchmarked profile; an upgrade touches the on-disk index |
| `sentence-transformers` 3.3.1 | 1 | 5.6.0 | A major bump on a pinned package |

Each of the 35 was read and placed in a class in [`security/advisories.json`](security/advisories.json):

| Class | Count | Why the running service does not reach it |
|---|---|---|
| An attacker-supplied model, checkpoint or configuration runs code when loaded | 18 | One embedding model, named by configuration, read from the device's own cache with the hub offline. No hand-rolled model loading anywhere in `app/` |
| Regular-expression denial of service in tokenizers and utilities | 10 | They belong to model families the tutor does not use |
| The vector store's HTTP server: authorization and a model-repository API | 3 | The store runs in-process; no server is started |
| Memory corruption in two specific tensor functions | 2 | Neither is called |
| Image loading from a URL | 1 | That code is not used |
| Path traversal when saving a model | 1 | Only a developer script saves a model |

That position is held by three mechanisms, not by this page:

1. The triage file names, for each class, the tests that keep its reason true.
2. Those guard tests fail if the service starts loading model files by hand, names its model from anything but configuration, runs the vector store as a server, or stops forcing the hub offline. Each was broken on purpose once to prove it fails.
3. The `dependency-audit` workflow re-runs the audit every week and whenever the lock or the triage changes. It fails on an advisory that has not been triaged, and on an audit that could not run.

**What remains.** The reasoning is from reading code, not from attempting exploits. The installer downloads the embedding and speech models once without pinning a revision, so a compromised source at install time could deliver a malicious model to a library that would run it. Pinning changes both the installer and the loader and needs a fresh-install test on a device. It is planned, not done. The upgrade that would clear most of the list begins with `chromadb` and needs a measured comparison on the device.

## Supported versions

Only the current `main` branch is supported. A device is updated by pulling `main` and restarting the service; see the [runbook](docs/RUNBOOK.md).

## Before a pilot

Read [`deploy/pi/SECURITY_BEFORE_PILOT.md`](deploy/pi/SECURITY_BEFORE_PILOT.md) and run `scripts/preflight.py`. Its readiness certificate is the checklist a deployment has to pass.
