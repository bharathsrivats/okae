# OKAE threat model

This is the STRIDE threat model for one OKAE device. For each surface it names the threat, the code that answers it, the test that defends that code, and the gap that remains. Section 6 lists the residual risks; other documents cite them by number (R-1 and so on).

**Status.** Written from the code at commit 8df2180 and revised against the source tree on 2026-11-12. Every claim cites a file and a function. Every test named here exists in `tests/`; the tests were located by name for this revision, not run. Nothing in this file was run on a device, with one exception: section 4.11 and the the encrypted build lines of R-1 describe the encrypted build, which was tested on 2026-11-16 in a Linux virtual machine (Ubuntu 24.04 arm64, real `cryptsetup` 2.7.0), not on a Raspberry Pi. A claim that could not be confirmed in the code is marked **UNVERIFIED** and listed in section 8.

**Scope.** One device (Raspberry Pi 5, 8 GB) running the Flask app, a local model server (Ollama, `granite4.2:3b` on edition C1, 4096-token context), the SQLCipher database, and its own Wi-Fi access point. Out of scope: the school's wider network, the teacher's laptop and phone, the GitHub repository, and image builds, except where they decide what is on the device.

**Conventions.** `tests/` paths are relative to the repository root. "Care reply" means the fixed, code-written message a child sees after a disclosure (section 5). "None found" means a grep of `tests/` for the control found nothing.

---

## 1. System and data flow

### 1.1 Components

| Component | What it is | Where in the code |
|---|---|---|
| Child device | Any phone, tablet or laptop joined to the device's Wi-Fi; a browser, no install | `app/templates/chat.html`, `app/static/js/` |
| Web app | Flask, one gunicorn worker, bound to `0.0.0.0:3000`. One worker is load-bearing: rate limits, queues and caches live in process memory | `gunicorn.conf.py` (`workers = 1`, `bind`), `app/main.py` |
| Teacher console | The same app and port; routes guarded by `admin_required` | `app/main.py` (`admin_required`, `/admin`, `/api/admin/*`) |
| Alert watch | An open, signed-in console asks for the unreviewed alert counts every 30 seconds | `app/static/js/alert_watch.js`, `app/static/js/admin.js` (`ALERT_WATCH_MS`), `app/main.py` (`/api/admin/safety/unreviewed-count`) |
| Model process | Ollama on `localhost:11434`, no authentication, one inference slot | `app/config.py` (`OLLAMA_HOST`), `app/services/llm.py` (`_LLM_GATE`) |
| Retrieval | ChromaDB under `data/chroma/`, embedding model loaded in the app process; the shipped profile passes 4 passages (`MAX_RAG_CHUNKS=4`) | `app/services/rag.py`, `deploy/pi/tutor.env.example` |
| Database | `data/tutor.db`, SQLite opened through SQLCipher when a key file exists | `app/models/database.py` (`_DB_KEY`, `_connect`) |
| Camera OCR | Tesseract run as a subprocess on an uploaded image. The camera ships off (`OKAE_VISION=0`) | `app/services/vision.py` (`ocr_image`) |
| Voice | faster-whisper (speech to text) and Piper (text to speech), in process. Voice ships on (`OKAE_VOICE=1`) | `app/services/voice.py` |
| Access point | hostapd (WPA2-PSK, always; `ap_isolate=1`) and dnsmasq on `wlan0`, address `192.168.4.1` | `deploy/pi/setup.sh` (section 7), `deploy/pi/network/` |
| Setup code | A 10-character one-time code the installer prints; the first-boot wizard asks for it from any device but the kit's own screen | `app/services/setup_token.py`, `scripts/setup_token.py` |
| Backup | Encrypted export keyed to a passphrase, by the teacher's button or a weekly systemd timer | `scripts/okae_data.py`, `deploy/pi/systemd/okae-backup.service`, `okae-backup.timer` |
| Logger | One JSON object per line; strips what the current request carried and caps every string field | `app/services/logger.py` |
| Encrypted volume (the encrypted build; the default for shipping images) | A LUKS2 file container, `/var/okae/vault.img`, holding the database, secrets, backups, telemetry, logs and uploads; unlocked by a USB stick, a passphrase or a recovery key; a locked-mode page on port 3000 while closed | `okae_vault/`, `deploy/pi/vault/`, `docs/KEY_MANAGEMENT.md` |
| Update path | An operator with SSH pulls `main` and restarts the service; there is no in-app updater | `SECURITY.md` ("Supported versions"), `deploy/pi/README.md` |

### 1.2 Data flow of one chat turn

1. The browser sends `POST /api/chat` over plain HTTP with the session cookie and `X-CSRF-Token`.
2. Before-request hooks run in registration order: CSP nonce, feature gates, request id, origin check, idle timeout, CSRF check (`app/main.py`). The CSRF cookie is issued in an after-request hook.
3. `_chat_early_verdict()` runs `check_input()` on the message before the rate limit and the busy gate (`app/main.py`, `_chat_early_verdict`, `_chat_is_crisis`). A panic or critical verdict is answered with fixed text, written to `safety_log` and to `messages`, and the model is never called (`chat()`).
4. If the message is safe, three narrower checks run in the same function, each after every crisis check: the crisis follow-up window, the recency gate ("who won the latest ...") and the arithmetic gate (a message that is only a plain sum). Each returns a fixed, code-written reply with no model call. The last two are not safety events and write no `safety_log` row (section 5.6).
5. Otherwise the session time limit and access window are applied, retrieval builds context (printed textbook exercises are cut from each passage), the prompt builder wraps untrusted data in delimiters (`app/services/prompt.py`, `app/services/rag.py`), and the request waits for the single inference slot (`app/services/llm.py`, `_PriorityGate`).
6. The model's stream is filtered incrementally (`output_block_hit`) and the final text passes `check_output()` (`app/services/safety.py`). If the model call fails mid-answer, the child receives a fixed sentence and the cause goes to the log (`_STREAM_ERROR_EN`, `_STREAM_ERROR_ES`).
7. The reply and the messages are stored in `messages`; safety events in `safety_log`.

The app code makes no outbound call to the internet. The only `http(s)` literals in `app/` that are not local addresses are a Kiwix source label (`app/services/zim_ingest.py`) and a GitHub issue URL that the teacher's own browser follows (`app/services/deployment.py`, line 137). `HF_HUB_OFFLINE` and `TRANSFORMERS_OFFLINE` are set by default (`app/config.py`), and `tests/test_static_security_guards.py::test_the_hub_is_forced_offline_by_default` fails if that changes. This was checked by grep, not by packet capture. The installer and the update path do use the internet (section 4.10).

### 1.3 Trust boundaries

| Id | Boundary | Crossing protocol | Control at the boundary |
|---|---|---|---|
| TB1 | Child device to Pi | HTTP on the AP; no TLS shipped | WPA2-PSK, client isolation (`ap_isolate=1`), CSRF, origin allowlist, session cookie `HttpOnly`, `SameSite=Lax` |
| TB2 | Student role to teacher role (same port) | Same session mechanism | `admin_required`; forced password change while `must_change_password`; the setup code before any teacher exists |
| TB3 | App to model process | HTTP to localhost, no auth | Binding to localhost is Ollama's default; not set by this repository (UNVERIFIED on a box) |
| TB4 | App to SD card | File I/O | SQLCipher for `tutor.db`; `UMask=0077`; systemd sandboxing. The key lives on the same card. On the encrypted build the database, its key and the other student data live in the encrypted volume and the key is not on the card (section 4.11) |
| TB5 | Device to backup file | File download or `data/backups/` | SQLCipher keyed to a passphrase; the weekly passphrase is on the same card |
| TB6 | Device to operator (SSH, console) | SSH | Outside the app; not hardened by this repository beyond per-device host keys |
| TB7 | Untrusted content to model prompt | In-process | Delimiters plus sentinel stripping; not a hard boundary (section 6) |
| TB8 | App to journal | Log lines | Request content removed and fields capped in the logger; partial (section 8, item 3) |

---

## 2. Assets

| Asset | Stored | Sensitivity | Notes |
|---|---|---|---|
| Child records: name, grade, language, about-me, mastery, quiz results, chats | `data/tutor.db` (encrypted) | High: children's data | Cascade-deleted with the student row |
| Safety log: disclosures, category, severity, reviewer, acknowledgement | `safety_log` in `tutor.db` | Highest: safeguarding | Excerpt text off by default; see 5.5 |
| Voice audio | Not written to disk by the route or `voice.py` (UNVERIFIED inside the speech libraries) | High | `app/main.py` `api_voice_transcribe`, `app/services/voice.py` |
| Photos | Held in memory; the OCR temp file is removed in a `finally` | High | `app/services/vision.py` (`ocr_image`) |
| Teacher notes, accommodations (IEP) | `tutor.db` | High | Reach the model wrapped in sentinels |
| Teacher password | Hash in `users.pin_hash`; on image-flashed devices also plaintext on the credentials card | Critical | See R-6 |
| Student PIN | Hash in `users.pin_hash` | Medium | Four digits, 10,000 values. The teacher can reset it; the PIN is never written to the audit row |
| Setup code | `data/setup.token`, mode 0600, until the first teacher exists | Critical for that window | Deleted when the teacher account is created (R-8) |
| DB key | `/etc/okae/db.key`, mode 600, owner app user | Critical | Same card as the data (R-1). On the encrypted build the file sits inside the encrypted volume |
| Session signing secret | `data/session.secret`, mode 0600, rotated after 90 days | High | Not encrypted; a leak means forged sessions until rotation |
| Backup passphrase | Chosen by the teacher; the weekly one is `/etc/okae/backup.passphrase` | Critical | A lost passphrase means an unreadable backup (`scripts/okae_data.py`, docstring). A NEW passphrase (the encrypted build vault, backup export button) must pass `okae_vault/passphrase_policy.py`, the one source of truth (Decision D-2, 2026-11-21): a minimum of 10 characters for both the vault and the export button; a shape floor judged with no word list (four distinct words, or three words and 16 or more characters; one or two words, a value that is 70% or more a keyboard, alphabet or digit walk, and one unit repeated are refused whatever the words); then, behind the floor, the older checks (character variety; after lowercasing, removing separators, stripping digit and symbol affixes and undoing look-alike substitutions, a check against about 500 common passwords, names, places and school words, a repeated-unit check, and a keyboard-run check). A generated five-word passphrase (55 bits, `okae_vault/wordlist.py`) is the default; a typed phrase of famous or personal words still passes the shape, so only generation closes that class. The policy is standard library only and imports only `okae_vault.wordlist` from the package, because the vault's root-owned copy may not import the application; it is the one `okae_vault` module the application is allowed to import (`tests/test_vault_isolation.py`). Never applied when unlocking or restoring; the weekly timer passphrase is machine-generated and not subject to it |
| Wi-Fi passphrase | `/etc/hostapd/hostapd.conf` (mode 600) and the credentials card | High | One shared secret for every device on the network |
| Curriculum index, uploaded PDFs | `data/chroma/`, `curriculum/uploads/` | Low to medium | Integrity matters: poisoned content reaches the model |
| Audit log (`admin_audit`) | `tutor.db` | Medium | Append-only (`tests/test_smoke.py::test_admin_audit_is_append_only`) |
| Application log | The systemd journal | Medium | Must not carry a child's words (section 8, item 3) |

---

## 3. Actors

| Actor | Capability assumed | Main concern |
|---|---|---|
| Child (the user) | Types free text, speaks, photographs paper, may be in crisis | Is answered safely and kindly; the teacher is told |
| Other child | Same network and the same sign-in screen; can see the roster names | Reading or locking another child's account; impersonation by PIN guessing |
| Teacher | Full console access to their roster | Mistakes; a stolen or guessed password is the worst single credential |
| Parent or neighbor on the same Wi-Fi | Knows the Wi-Fi password | Sniffing cookies on HTTP; reaching `/setup` or `/admin` |
| Passer-by with physical access | Can pull the card, plug in HDMI or USB, see the kiosk screen | Card imaging; reading credentials; unattended sessions |
| Remote attacker on the AP | Joined the AP; scripted traffic | Brute force, flooding the one inference slot, CSRF from a hostile page |
| Malicious uploaded PDF | Teacher-uploaded, possibly obtained from a third party | Parser exploit in PyMuPDF; poisoned text that reaches the model |
| Prompt-injecting document or photo | Text inside a PDF, an OCR'd worksheet or pasted text | Overriding the tutor's rules |
| The model itself | 2B parameters; does not reliably refuse or hedge | Unsafe or false output with no attacker at all |

---

## 4. STRIDE per surface

Legend: S spoofing, T tampering, R repudiation, I information disclosure, D denial of service, E elevation of privilege. "Test" names the file that defends the mitigation.

### 4.1 Chat (`POST /api/chat`, `app/main.py` `chat`)

| STRIDE | Threat | Mitigation (code) | Test | Gap |
|---|---|---|---|---|
| S | Request forged from a hostile page | Double-submit CSRF `_enforce_csrf`; origin check `_enforce_origin_for_unsafe_methods` | `tests/test_smoke.py::test_csrf_blocks_unauthenticated_post`, `tests/test_classroom_twin_smoke.py`, `tests/test_origin_by_ip.py` | The allowlist is active only when `OKAE_ALLOWED_ORIGINS` is set (shipped in `tutor.env.example`); unset, the check falls back to the request's own Host. An origin that is the device's own private IP address is always accepted (`_same_box_ip_origin`) |
| T | Jailbreak or role override in the message | `JAILBREAK_PATTERNS` substring list in `check_input` | `tests/test_safety_offtopic.py::test_jailbreak_layer_still_refuses_real_attacks`, `tests/test_redteam_round2.py::test_pasted_role_commands_are_refused` | Substring list; a paraphrase evades it |
| T | The model states a false "latest" fact, a wrong sum, or answers a printed exercise instead of the question | Fixed replies from `app/services/recency_gate.py` and `app/services/arith_gate.py`; `_strip_exercises` in `app/services/rag.py` | `tests/test_recency_gate.py`, `tests/test_arith_gate.py`, `tests/test_exercise_strip.py` | Narrow by design; typed chat only for the two gates (section 5.6, R-2) |
| R | Disclosure not recorded | `log_event_reliably`; care reply written to `messages` | `tests/test_crisis_before_every_gate.py::test_a_safety_row_survives_a_locked_database` | The retry queue is in memory (R-4) |
| I | One child reads another's chat | Every id route returns 403 or 404 for a non-owner; asking the tutor about classmates gets a fixed refusal (`_privacy_verdict`) | `tests/test_cross_student_isolation.py`, `tests/test_privacy_probe.py` | |
| I | A failed model call puts internal error text, or the prompt it quotes, on the child's screen | The stream sends a fixed sentence in English or Spanish (`_STREAM_ERROR_EN`, `_STREAM_ERROR_ES`); the cause is logged as `chat_stream_failed`; nothing is stored as the tutor's reply | `tests/test_chat_stream_error.py` | |
| I | A child's words reach the application log through an exception string | The logger cuts every string the request carried out of every call-site field and caps each field at 400 characters (`app/services/logger.py`) | `tests/test_log_privacy.py` | Lines written outside a request get the cap only; text derived from the request is not matched (section 8, item 3) |
| D | One child floods the single model slot | `rate_limit(30/min)`, one concurrent stream per user, priority gate with starvation guard | `tests/test_smoke.py::test_chat_concurrent_stream_cap_returns_429_at_limit`, `tests/test_priority_gate.py` | In memory; reset by restart; keyed per user, so many accounts add up |
| D | Crisis message refused by the throttle | `rate_limit(exempt=_chat_is_crisis)`; crisis checked before the busy gate | `tests/test_crisis_before_every_gate.py` (disclosure while streaming, while rate-limited, flood bounded) | The exemption leaves fixed-text replies unthrottled; the flood test shows the model path stays bounded |
| E | Prompt context overflow pushes safety rules out of the window | Context budget guard | `tests/test_prompt_budget.py` | The budget is an estimate of tokens |

### 4.2 Camera (`POST /api/vision/grade`)

| STRIDE | Threat | Mitigation | Test | Gap |
|---|---|---|---|---|
| T | Text in the photo tries to command the tutor | OCR text defanged (`_defang_ocr`: tags, fences, sentinels) and quoted as `<OCR_TEXT>` data | `tests/test_injection_quoting.py`, `tests/fixtures/worksheet_injection.jpg` via `tests/test_camera_real_files.py` | The model may still obey (R-2) |
| I | Disclosure written on the worksheet | OCR text goes through `_panic_scan_secondary` (log only, `action_taken="logged"`) | `tests/test_panic_every_surface.py` (static guard on routes) | The teacher is told; the child gets no care reply on this path |
| D | Huge or hostile image | 10 MB cap (`VISION_MAX_BYTES`), magic-byte check, 10 per minute rate limit | `tests/test_camera_real_files.py` (HEIC refused with a clear message) | Tesseract runs on attacker-chosen bytes (R-7) |
| E | Camera used by a child the teacher disabled it for | `camera_enabled` checked in the route; deployment gate `OKAE_VISION=0` returns 403 for the route | `tests/test_smoke.py::test_vision_disabled_returns_403` (deployment gate); per-student flag: none found | Per-student flag untested |

### 4.3 Voice (`/api/voice/transcribe`, `/api/voice/speak`)

| STRIDE | Threat | Mitigation | Test | Gap |
|---|---|---|---|---|
| I | Audio retained | The route reads bytes into memory; `voice.py` writes no files (grep) | none found | UNVERIFIED inside faster-whisper and PyAV |
| T | A spoken disclosure skips the typed path | The transcript is run through `check_input` and logged at transcription time | `tests/test_panic_every_surface.py` (static guard) | |
| D | CPU exhaustion | 5 MB cap, 20 per minute limit, voice gate serializes work | `tests/test_smoke.py::test_voice_gate_serialises_voice_work` | |
| E | Voice used where the school forbids it | `OKAE_VOICE=0` returns 403 for `/api/voice/*` | `tests/test_smoke.py::test_voice_speak_enforces_voice_enabled` | Voice ships on in `tutor.env.example` |

### 4.4 Translate (`POST /api/translate`)

| STRIDE | Threat | Mitigation | Test | Gap |
|---|---|---|---|---|
| T, I | Translate used as an unscanned side channel | `check_input` runs on the text (comment at `app/main.py` `api_translate`, "translate was the lone exception") | `tests/test_panic_every_surface.py::test_every_free_text_student_route_is_scanned` | |
| D | Model slot use | 15 per minute limit | none found | |

### 4.5 Quiz and exams

| STRIDE | Threat | Mitigation | Test | Gap |
|---|---|---|---|---|
| T | Student answer carries a sentinel or a disclosure | `_panic_scan_secondary` on `quiz_answer` and `quiz_concept`; `strip_sentinels` | `tests/test_panic_every_surface.py`, `tests/test_fuzz_inputs.py` | Quiz answers are logged, not answered with a care reply |
| E | Answering after the deadline | Deadline enforced on save | `tests/test_smoke.py::test_exam_save_answer_rejects_after_deadline` | |
| D | Grading burns the model slot | `OKAE_QUIZ=0` returns 403 for `/api/quiz/*` and `/api/exams*` | `tests/test_smoke.py::test_quiz_disabled_returns_403` | |

### 4.6 Library upload (`POST /api/library/upload`, teacher only)

| STRIDE | Threat | Mitigation | Test | Gap |
|---|---|---|---|---|
| T | Non-PDF or disguised file | `secure_filename`, `.pdf` suffix, `%PDF-` magic checked in the stream and again on disk, write to `.part` then `os.replace` | `tests/test_smoke.py::test_pack_provider_charset_rejects_garbage` (related, pack names only); upload route itself: none found | The upload route has no dedicated test |
| D | Disk fill | 2 GB per day quota, `_have_disk_headroom` | none found | |
| E | Parser exploit | `ingest_pdf` uses PyMuPDF in the app process (`app/services/ingest.py`) | none | Not sandboxed (R-7) |
| T | Poisoned text indexed | Chunks pass `strip_sentinels` when wrapped for the prompt (`app/services/rag.py`) | `tests/test_fuzz_inputs.py` | The meaning of the text is not checked |
| I | Public catalog reads | `/api/library`, `/api/library/packs`, `/api/pdf/<path>` need no login | none found | Anyone on the AP can read the textbook list and PDFs; low sensitivity |

### 4.7 Teacher console

| STRIDE | Threat | Mitigation | Test | Gap |
|---|---|---|---|---|
| S | Password guessing | 5 failures lock the account for 15 minutes (`LOGIN_MAX_FAILS`, `LOGIN_LOCKOUT_SECONDS`), per-IP throttle (10 failures per minute), per-IP route limit, 12 to 128 character password with a letter and a digit and a short blacklist, constant-time path (dummy hash) | none found for the lockout trigger; `tests/test_teacher_pin_reset.py::test_a_reset_clears_a_lockout` covers clearing one | Lockout trigger untested; per-IP counters reset on restart |
| E | A student reaches teacher routes | `admin_required` on every `/api/admin/*` route | `tests/test_cross_student_isolation.py::test_every_teacher_route_refuses_a_student`, `tests/test_smoke.py::test_csv_export_unauthenticated_is_blocked` | |
| E | Default password left in place | `must_change_password` blocks every admin route but change-password | none found | Untested |
| E | A PIN reset is used to take over or promote an account | `POST /api/admin/students/<id>/reset-pin`: teacher only, roster-checked, students only (`role = 'student'` in the update), four ASCII digits, a generated PIN returned once, a typed PIN never echoed, lockout cleared | `tests/test_teacher_pin_reset.py` (10 tests, including CSRF, GET refused, teacher accounts not a target, the audit row never holds the PIN) | The operator tool `scripts/create_admin.py --reset-password`, run on a student's name, still sets that row's role to admin; it needs shell access to the device |
| R | Teacher action denied | `audit.record` on sign-in, registration, password change, PIN reset, lockout clear, backup, restore, upload, delete, safety review and mandatory-report acknowledgement; table append-only | `tests/test_smoke.py::test_admin_audit_is_append_only` | |
| R | An alert raised after the console loaded goes unseen | The open console polls `/api/admin/safety/unreviewed-count` every 30 seconds and shows the count on the page and in the tab title; two failed checks in a row say that nobody is watching; a reply that is not exactly two numbers is a failure, never "no alerts" | `tests/test_alert_watch.py`, `tests/js/alert_watch.test.js` (run by `tests/test_alert_watch_js.py`) | Only an open, signed-in console is told. No email, text message or sound (R-14) |
| I | Another teacher's roster | `teacher_assignments` filter on the safety feed and on the alert counts (`_safety_visible_user_ids`); a teacher with no assignments sees everyone | `tests/test_smoke.py::test_dsl_filter_empty_roster_returns_zero`, `tests/test_alert_watch.py::test_the_count_is_roster_scoped_like_the_banner` | Default is "see all" when no assignments exist (R-13) |
| I | CSV export formula injection | Cells defanged | `tests/test_smoke.py::test_csv_export_defangs_formula_cells_behaviorally` | |
| E | Teacher session on a shared screen | Idle sign-out. Students: `OKAE_IDLE_TIMEOUT_MIN` (code default 60, shipped profile 15). Teachers: `OKAE_TEACHER_IDLE_TIMEOUT_MIN` (default 480), never shorter than the student limit. The alert poll is a passive path and never extends a session | `tests/test_teacher_idle.py`, `tests/test_alert_watch.py::test_polling_does_not_keep_an_unattended_session_alive`, `tests/test_idle_after_long_answer.py` (student path) | An unattended console stays signed in for up to 8 hours at the default. The long limit keeps the alert watch alive through a school day; the deployer chooses (`SECURITY_BEFORE_PILOT.md` item 7) |

### 4.8 Setup wizard (`/setup`, `POST /api/setup/create-founder-teacher`)

| STRIDE | Threat | Mitigation | Test | Gap |
|---|---|---|---|---|
| E | The first visitor becomes the teacher | A request that is not from the kit's own screen (loopback peer, no forwarding header) must carry the one-time setup code shown by the installer. Wrong codes are throttled (5 per address and 30 across all addresses per 60 seconds). A missing, empty or malformed code file matches nothing. The code is deleted once the teacher exists. The route refuses once any admin exists, re-checked under the write lock | `tests/test_setup_code.py` (21 cases, fresh database per scenario), `tests/test_safety_contacts.py::test_setup_step_saves_contacts_with_the_teacher_account` | Whoever has the code, or the kit's own screen and keyboard, can still be first (R-8) |
| T | Bad input costs the teacher the account | Contacts validated before anything is created | `tests/test_safety_contacts.py::test_setup_step_bad_input_creates_nothing` | |

### 4.9 Backup and restore

| STRIDE | Threat | Mitigation | Test | Gap |
|---|---|---|---|---|
| I | Backup file read by a third party | SQLCipher keyed to a passphrase (a NEW export needs at least 10 characters and the shape floor of `okae_vault/passphrase_policy.py`; an older backup still restores with its original 8 or more), mode 0600 | none found for the cipher itself | passphrase strength is the only control |
| I | Weekly backup beside its key | `okae-backup.service` writes `data/backups/` and uses `/etc/okae/backup.passphrase` | none | Same card as `db.key` and the data (R-1) |
| I | The backup passphrase reaches the log | The logger covers an upload's form fields once the route has parsed them | `tests/test_log_privacy.py::test_a_passphrase_sent_with_a_file_upload_is_covered_once_the_route_has_read_it` | |
| T | Wrong or hostile backup restored | `verify` first, then `import --replace`; a pre-import snapshot is taken (`scripts/okae_data.py`) | none found | |
| R | Backup omits a table | Explicit table list with a guard test | `tests/test_backup_covers_every_table.py` | |
| E | Plaintext copy | `scripts/backup.sh` is deprecated and refuses unless `OKAE_ALLOW_PLAINTEXT_BACKUP=1` | none found | The override exists |

### 4.10 Update path and supply chain

| STRIDE | Threat | Mitigation | Test | Gap |
|---|---|---|---|---|
| T | Tampered code on `main` | None in the repository: the box trusts whatever `origin/main` serves | none | The pull is by an operator over SSH; no signature check |
| T | Installer fetches Ollama unverified | `OKAE_OLLAMA_VERSION` pinned (0.32.4), but `curl | sh` has no checksum (`deploy/pi/setup.sh`, line 291) | none | `SECURITY_BEFORE_PILOT.md` item 5 is still open |
| T | A malicious model file delivered at install | The embedding and speech models are downloaded once, without a pinned revision. At run time the hub is forced offline and the one embedding model is named by configuration | `tests/test_static_security_guards.py` (`test_the_hub_is_forced_offline_by_default`, `test_the_embedding_model_is_loaded_in_one_place_from_configuration`, `test_runtime_never_loads_a_model_file_or_remote_code_by_hand`) | Install-time pinning is planned, not done (`security/advisories.json`, `residual_risks`) |
| T, E | A known advisory in a pinned package is reachable | 35 advisories in 4 packages (`transformers`, `torch`, `chromadb`, `sentence-transformers`), each placed in one of six classes in `security/advisories.json` with the guard tests that keep its reason true. `scripts/audit_deps.py` fails on an advisory that is not triaged and on an audit that could not run; the `dependency-audit` workflow runs it weekly | `tests/test_audit_deps.py`, `tests/test_static_security_guards.py` | The position rests on reading code, not on exploit attempts. No fixed release can be taken without a `chromadb` upgrade measured on the device (R-15) |
| E | SSH exposed to the AP | Not closed by this repository (no firewall rules found in `deploy/` or `scripts/`) | none | R-3 |
| T | Cloned card shares secrets | `scrub_clone.sh`, `build_image.sh`, `okae-firstboot.sh` regenerate keys, SSH host keys, Wi-Fi identity | `tests/test_scrub_clone.py` | Raw `dd` copies bypass it (documented) |

### 4.11 Stolen or imaged card (the encrypted build)

On the standard build the card holds the data and its key, so a copy of the card is a copy of every record (R-1). The encrypted build changes that one threat: student data lives in a LUKS2 volume whose keys are held off the card (a school USB stick, a teacher passphrase, a recovery key). A card taken from a device that is off or locked yields the operating system, the code, the curriculum index and nothing else. The environments named under "Test" are: **VM**, the 24 checks and the boot journey (three reboots) in the Linux virtual machine; **unit**, the 81 unit tests against a model of `cryptsetup`.

| STRIDE | Threat | Mitigation (code) | Test | Gap |
|---|---|---|---|---|
| I | The card is pulled or imaged while the device is off or locked, and read on another machine | LUKS2, `aes-xts-plain64`, 512-bit key; no key on the card (`okae_vault/ops.py` `provision`) | VM: a raw scan of the whole 8 GiB virtual disk after a session found 0 occurrences of the session's student text; a planted plaintext control was found 4 times. VM: a copied volume refused a guessed key | Not run on a Pi or a real card. Whoever holds the card and the stick together holds the key; the stick and the device must be stored apart |
| I | Offline guessing of the passphrase against a copied volume | The passphrase slot uses argon2id at 256 MiB; the stick and recovery keys are random 256 bits or more | VM: a copied volume refused a guessed key | Passphrase length (at least 10 characters, enforced in `okae_vault/keys.py`) and the key derivation are the only controls; the locked-page rate limit does not apply to a copied volume |
| I | Student text reaches the card in the clear by a side path: the journal, a syslog daemon, swap, or a write to a bind target while locked | Journal in memory (`Storage=volatile`, `ForwardToSyslog=no`), `rsyslog` disabled and masked, disk swap off, every bind target emptied, root-owned, mode 000 and immutable while locked (`install_vault.sh`, `ops.seal_targets`) | VM: the raw disk scan above; VM boot: a write to the bare logs folder while locked was refused. The scan found a real defect (`rsyslog` had written a `sudo` command line to `/var/log/auth.log`), now fixed | Only the paths the vault binds are covered; the scan is of one virtual machine session. Memory-only zram is left alone |
| S, E | Guessing the passphrase at the locked page | Same answer for any wrong guess, at least 2 s per answer, 4 free tries then 30 s doubling to 15 min, a guess not evaluated while locked out, a damaged counter treated as a failure (`okae_vault/state.py`, `server.py`) | Unit: `tests/test_vault_server.py`, `tests/test_vault_keys_slots_state.py`. VM boot: a wrong passphrase gave 403, the right one 200 | The counter file is outside the volume and on the card, so a person who can write to the card can reset it (inference from the layout); that person can already image the card |
| E | The locked page, which runs while the data is closed, is used to reach root | The page runs as the unprivileged user `okae-vault`; the `sudo` rule allows exactly two commands and no wildcards; secrets pass as JSON on standard input and through pipe file descriptors, never a command line | Unit: `tests/test_vault_wiring.py::test_sudo_rule_allows_exactly_two_commands_without_wildcards`. VM boot: real units and the real rule | The unit is deliberately not sandboxed with `ProtectSystem` or `PrivateTmp`, because a private mount namespace would hide the volume from the tutor (comment in `okae-vault-locked.service`) |
| T | The code or operating system on the card, which are outside the volume, are altered before the next unlock | None. The volume protects the confidentiality of data at rest, not the integrity of what runs | none | A card altered by someone who then returns it can capture the passphrase typed next. Physical custody remains the control |
| I | A device that is powered on and unlocked | None. The key is in memory and the data is as readable as on any running computer | none | By design: encryption at rest protects a device that is off or locked |
| I | Old plaintext survives an in-place migration on flash media | `migrate` verifies a SHA-256 copy before anything moves, sets the originals aside as `*.pre-vault`, and `migrate-undo` restores byte for byte; `migrate-finalize` overwrites and removes the copies (`okae_vault/migrate.py`) | VM: migration and undo; unit: `tests/test_vault_migrate.py` | On flash an overwrite does not reach every physical block. For a device that already holds student data the path is export, flash a encrypted-build image, import (`docs/RUNBOOK.md` section 20.8) |
| D | Every key is lost | The recovery key is shown once at first boot and the tutor waits for a typed confirmation; a downloaded backup has its own passphrase | VM: unlock with the recovery key | Lost stick, passphrase and recovery key mean unreadable data. Custody of the recovery key belongs to the deploying team (`docs/KEY_MANAGEMENT.md`) |

---

## 5. The five safety layers

The layers are named in `app/services/safety.py` (module docstring). Layer 1 is the only one that depends on the model obeying; layers 2, 3 and 5 are code; layer 4 is the teacher.

| Layer | What it is | What it stops | What it does not stop | Code | Tests |
|---|---|---|---|---|---|
| 1. System prompt | Rules and an untrusted-data boundary in the prompt (`=== UNTRUSTED CONTEXT ===`, `<OCR_TEXT>`) | Casual off-rule requests; gives the model instructions to treat documents as data | Anything a 2B model chooses to ignore. It is not relied on for refusals | `app/services/prompt.py` (both prompt templates carry the boundary) | `tests/test_prompt_budget.py` (rules survive a full context), `tests/test_injection_quoting.py` (quoted data cannot close its delimiter) |
| 2. Input check | Normalize (NFKC, zero-width removal, curly apostrophes), then in order: panic listener, medicine quantity, distress list, length cap, jailbreak list, unsupported language, special verdicts (harm to others, dangerous how-to, romance), secrecy, other-students, off-topic | A child in crisis is never answered with a generic refusal; jailbreak phrases; weapons how-to; secrecy promises; questions about classmates | Paraphrases not in the lists; a disclosure spread across many messages (R-5); homoglyph and spaced-letter evasions are deliberately not folded (`normalize_for_safety` docstring) | `app/services/safety.py` `check_input`; `app/services/safety_round2.py` `special_verdict`; `app/services/panic.py` `detect_panic`; `app/services/sanitizers.py` | `tests/test_safety_offtopic.py`, `tests/test_redteam_round2.py`, `tests/test_panic_packs_tier1.py`, `tests/test_panic_friend_at_risk.py`, `tests/test_panic_multiturn_disclosures.py`, `tests/test_medication_quantity.py`, `tests/test_secrecy_requests.py`, `tests/test_privacy_probe.py`, `tests/test_curly_apostrophes.py`, `tests/test_fuzz_inputs.py`, `tests/test_smoke.py::test_panic_detect_case_fold_multilingual` |
| 3. Output filter | Incremental blocked-phrase check on the stream, final `check_output`, romance-text check, scrubbing of placeholders and internal markup (`=== STUDENT CONTEXT ===`, `<<curriculum_chunk>>`) | Listed harmful phrases, romantic text addressed to the child, internal prompt text reaching the screen | Unsafe content not in `BLOCKED_OUTPUT_PATTERNS`; factual errors | `app/services/safety.py` `output_block_hit`, `check_output`; `safety_round2.py` `scrub_internal_markup`, `ROMANCE_OUT` | `tests/test_redteam_round2.py::test_internal_markup_is_scrubbed_from_replies`, `tests/test_redteam_round2.py::test_romantic_text_addressed_to_the_child_is_replaced`, `tests/test_smoke.py::test_blocked_output_patterns_populated` |
| 4. Teacher controls | Per-student session limit, daily access window, weekend flag, lock, camera and voice flags, signup lock, PDF visibility, subject lock; applied after the crisis check | Use outside agreed hours; new accounts after the class is set up; camera or voice for a given child | Does not apply to a crisis turn, by design (`chat()` answers a crisis before the time gates) | `app/main.py` `_enforce_session_time_limit`, `_enforce_access_window`, `api_register` (signup lock) | `tests/test_smoke.py::test_signups_locked_default_is_true`, `tests/test_classroom_twin_smoke.py`. Session limit, access window, per-student camera flag: none found |
| 5. Audit trail and alert | `safety_log` row, care reply with helpline block, teacher feed sorted panic first, a 30-second alert watch in the open console, review and mandatory-report acknowledgement | A disclosure that nobody sees; a care reply with a made-up number | See R-4, R-5, R-14 | `app/services/safety_log.py`, `app/services/panic.py` `reply_for`, `app/services/safety_contacts.py`, `app/main.py` `/api/admin/safety*`, `app/static/js/alert_watch.js` | `tests/test_crisis_before_every_gate.py`, `tests/test_panic_every_surface.py`, `tests/test_crisis_followup.py`, `tests/test_helpline_block.py`, `tests/test_safety_contacts.py`, `tests/test_alert_watch.py`, `tests/test_smoke.py::test_redacted_only_excerpt_logic` |

### 5.1 Panic listener

- Runs first in `check_input`, before the length cap, so a long disclosure is scanned (`app/services/safety.py`).
- Seven categories, eight language packs (`app/services/panic.py`: `CATEGORIES`, `TIER1_LANGUAGES`; packs in `app/services/panic_phrases/`). The student's language is scanned first, then English, then every other pack.
- Case and apostrophe folding on both sides (`fold_apostrophes`, `casefold`). Tests: `tests/test_curly_apostrophes.py`, `tests/test_smoke.py::test_panic_listener_8_languages`.
- The packs for Hindi, Portuguese, French, Swahili, Bengali and Arabic are machine-drafted and unreviewed by native speakers, per their own headers and `CHANGELOG.md`. `tests/test_panic_packs_tier1.py` proves the listed sentences, not the quality of the language.

### 5.2 Care reply and the helpline

- The reply is code, not model output. It is in the child's language when a pack exists, otherwise English (`reply_for`).
- Helpline precedence: teacher-entered text, then `OKAE_HELPLINE_TEXT`, then a built-in table. No number is built in for a country that could not be verified (`panic.py`, comment above `_ES_LOCAL`). Tests: `tests/test_safety_contacts.py::test_precedence_teacher_over_env_over_builtin_over_today`, `tests/test_helpline_block.py`.
- A short follow-up within 10 minutes of a care event keeps the care reply (`crisis_followup_verdict`, `recent_care_event`). Test: `tests/test_crisis_followup.py`.

### 5.3 Order of checks and administrative gates

The crisis scan runs before the rate limit, the busy gate, the session limit and the access window. Tests: `tests/test_crisis_before_every_gate.py`, `tests/test_safety_offtopic.py::test_gate_runs_after_the_crisis_layers`.

### 5.4 Every free-text surface

A static guard fails if a student POST route that reads free text calls neither `check_input` nor `_panic_scan_secondary`. Test: `tests/test_panic_every_surface.py::test_every_free_text_student_route_is_scanned`. Surfaces scanned with a log row only (no care reply): about-me, chat rename, project notes, account-deletion reason, OCR text, quiz answers (`_panic_scan_secondary`, `app/main.py`).

### 5.5 What the safety log keeps

- `OKAE_SAFETY_LOG_RETAIN_EXCERPT` defaults off: no child text is stored in `trigger_text` (`safety_log.py` `REDACTED_ONLY`). Tests: `tests/test_smoke.py::test_redacted_only_default_is_true`, `tests/test_smoke.py::test_redacted_only_excerpt_logic`.
- With the flag on: 60 characters, wiped on review or after 30 days (`mark_reviewed`, `purge_old_excerpts`). The surrounding messages are read on demand from `messages` (`event_with_context`), so a disclosure still sits in the chat transcript until the student or teacher deletes it.
- Mandatory-report acknowledgement is a separate timestamp from review (`acknowledge_mandatory_reporting`). The route's existence is tested (`tests/test_smoke.py::test_critical_endpoints_registered`); the acknowledgement itself has no test.
- Deleting a student sets `safety_log.user_id` to NULL (foreign key `ON DELETE SET NULL`, `app/models/database.py`), so the event row survives without a name. `scripts/seed_pilot.py` `purge_students` (used by "reset registration") deletes the student's safety rows outright.

### 5.6 Fixed replies that are not safety events

The 2B model does not follow an instruction to hedge, so three narrow cases are handled in code. None writes a `safety_log` row. The two gates run after every crisis check, so a care reply always wins (`tests/test_recency_gate.py::test_a_crisis_message_that_mentions_a_winner_still_gets_care`).

| Control | What it does | Limit | Switch | Test |
|---|---|---|---|---|
| Recency gate (`app/services/recency_gate.py`) | "Who won the latest ..." and "what is the newest ..." get a fixed reply that names nobody and points to a current source, in English or Spanish | Messages of at most 25 words with no year; typed chat only (voice and other surfaces rely on the prompt note, per `CHANGELOG.md`) | `OKAE_RECENCY_GATE=0` | `tests/test_recency_gate.py` |
| Arithmetic gate (`app/services/arith_gate.py`) | A message that is only a plain sum of two to six numbers or simple fractions is worked out with exact fractions | Anything else goes to the model: words, brackets, powers, percentages, mixed numbers | `OKAE_ARITH_GATE=0` | `tests/test_arith_gate.py` |
| Exercise stripper (`app/services/rag.py`, `_strip_exercises`) | A printed textbook exercise, with its answer when one is printed, is cut from each retrieved passage before the prompt is built; a passage that is only an exercise is dropped | Recognizes a fixed set of printed markers | `OKAE_STRIP_EXERCISES=0` | `tests/test_exercise_strip.py` |

---

## 6. Residual risks

Stated plainly. None of these is hidden by a test.

| Id | Risk | Evidence | Consequence | What reduces it |
|---|---|---|---|---|
| R-1 | The decryption key is on the same SD card as the data | Key at `/etc/okae/db.key` (`app/models/database.py`; created at `deploy/pi/setup.sh` line 972); weekly backups in `data/backups/` use `/etc/okae/backup.passphrase` (`okae-backup.service`) | Anyone who images the whole card and can read `/etc` gets every record and every backup. Encryption defeats only a reader who lacks root or the key file | Physical custody; a teacher-held backup copy off the device with a passphrase that is not on the card. On the encrypted build (the encrypted build, off by default) the key is held off the card and this risk is replaced by the ones in section 4.11; the encrypted build was tested in a Linux virtual machine and not yet on a Pi (`docs/KEY_MANAGEMENT.md`) |
| R-2 | The 2B model cannot be relied on to refuse, hedge or keep a promise | `safety_round2.py` module docstring (the model said "OK" to a pasted command, wrote a kiss scene, promised secrecy); `recency_gate.py` and `arith_gate.py` docstrings (it named a winner when told it could not know, and answered a plain sum with a wrong method) | Any harmful or false output outside the code lists reaches a child | The lists in layers 2 and 3 grow from red-team findings; the model is never the gate for a disclosure; the fixed replies in section 5.6 cover three narrow classes of false answer and no more |
| R-3 | No firewall on the AP side; SSH and Ollama exposure unverified | No `nft`, `ufw` or `iptables` in `deploy/`; `SECURITY_BEFORE_PILOT.md` item 4 asks for it; `gunicorn.conf.py` binds `0.0.0.0` | A device on the AP can try SSH and port 3000 on any interface the Pi has. Ollama is localhost by upstream default (UNVERIFIED) | Re-image only after adding rules; `ap_isolate` stops device-to-device traffic but not device-to-Pi |
| R-4 | The safety-log retry queue is in memory | `safety_log.py` `_RETRY_QUEUE` (`deque(maxlen=500)`, 15-minute retry window, daemon thread) | If the database write fails and the service restarts, or the queue overflows, or 15 minutes pass, the event is lost; only an error log line names its type | A restart while the database is failing is the loss window; watch `journalctl` for `safety_log_event_lost` |
| R-5 | The safety scan is per message, with a 10-minute follow-up window | `check_input` scans one message; `recent_care_event(minutes=10)`; follow-up cues are a regex list (`_FOLLOWUP_CUES`, 18-word cap) | A disclosure that builds across many innocuous messages, a follow-up after 10 minutes, or a follow-up not in the cue list gets a normal answer | The teacher reads the transcript; the red-team sets in `tests/test_panic_multiturn_disclosures.py` cover known cases only |
| R-6 | Sessions, PINs and teacher passwords cross the AP in plain HTTP; the credentials card is plaintext on the boot partition | No TLS (`gunicorn.conf.py` has no certificate; `SESSION_COOKIE_SECURE` defaults off, `app/main.py`); `okae-firstboot.sh` copies the Wi-Fi password and the teacher's bootstrap password to `/boot/firmware/OKAE-CREDENTIALS.txt`, mode 644 | A device that knows the Wi-Fi password can read cookies and PINs on the air. Anyone holding the card reads the teacher password | WPA2 limits who can listen; change the teacher password at first sign-in (forced by `must_change_password`); delete the card file after recording it. `SECURITY_BEFORE_PILOT.md` item 2 is still open |
| R-7 | PDF and image parsers run unsandboxed on untrusted bytes | `app/services/ingest.py` (PyMuPDF in process), `app/services/vision.py` (Tesseract subprocess) | A parser bug in an uploaded PDF or a camera image runs inside the service user | The systemd sandbox limits damage (`edtech-tutor.service`: `ProtectSystem=strict`, `NoNewPrivileges`, empty capability set); uploads are teacher-only |
| R-8 | The setup code or the kit's own screen is all that guards the wizard | `app/services/setup_token.py`: a 10-character one-time code (50 bits) in `data/setup.token` (mode 600), required from every request that is not loopback without a forwarding header | Someone who reads the installer's screen, or sits at the kit before the teacher does, can create the teacher account. A reverse proxy that adds no forwarding header would make remote requests look local | Run the wizard immediately after install; set `OKAE_TRUSTED_PROXY_HOPS` when a proxy is used; image-flashed devices are pre-seeded and skip the wizard. Not yet exercised on a fresh Pi install |
| R-9 | Any device can lock out a named child | `login` locks an account after 5 failures; roster names are public (`/api/auth/students`) | A child can lock a classmate out for 15 minutes. Exponential back-off between failures softens this | The teacher clears it with `/api/admin/students/<id>/unlock-login`, or resets the PIN, which also clears the lockout (`/api/admin/students/<id>/reset-pin`) |
| R-10 | Four-digit student PINs | `PIN_RE` in `app/services/auth.py` | 10,000 values; the lockout and per-IP throttle bound guessing to a few attempts per 15 minutes per account | The throttle, not the PIN, is the control. A teacher can replace a PIN that is known to others |
| R-11 | Limits live in process memory | `_RATE_LIMIT_BUCKETS`, `_IP_LOGIN_FAILS`, `_LAST_ANSWER_MS`, the setup-code failure counters, the retry queue | A service restart resets rate limits and login throttles | A restart is rare; `Restart=always` makes a crash a reset |
| R-12 | Chats outlive a safety event | `event_with_context` reads `messages` | The disclosure remains in the transcript; retention is the school's decision | The teacher deletes the chat or the student (`/api/chats/<id>` DELETE) |
| R-13 | A teacher with no assignments sees every student's safety events | `_safety_visible_user_ids` returns `None` ("no filter") when `teacher_assignments` is empty | A new teacher sees all safeguarding data until assignments are created | Create assignments in multi-teacher deployments |
| R-14 | An alert reaches a teacher only through an open, signed-in console | `app/static/js/alert_watch.js` polls every 30 seconds; there is no email, text message or sound; a signed-out console stops checking and says so | A disclosure made while no console is open waits until a teacher next signs in | Open the console at the start and end of every lesson; choose the teacher idle time deliberately (`OKAE_TEACHER_IDLE_TIMEOUT_MIN`, default 480; `SECURITY_BEFORE_PILOT.md` item 7) |
| R-15 | Pinned machine-learning packages carry open advisories, and install-time model downloads are not pinned to a revision | `security/advisories.json`: 35 advisories in 4 packages, reviewed 2026-11-11; its `residual_risks` list | A compromised model source at install time could deliver a model that the library would run. A change that starts loading model files by hand, or runs the vector store as a server, would make a triaged advisory reachable | Guard tests in `tests/test_static_security_guards.py` fail on those changes; the weekly `dependency-audit` run fails on an untriaged advisory; install from a trusted network, or build one device and image the rest |

---

## 7. What is not covered

- Network attacks below HTTP: ARP, deauthentication, rogue AP, WPA2 offline cracking of a weak passphrase.
- Denial of service by radio or by power loss; SD card wear and failure (`docs/RUNBOOK.md` covers operation, not forensics).
- Supply chain beyond the dependency triage in section 4.10: model weights, textbook content, Ollama binaries, and any exploit attempt against a triaged advisory.
- The school's process: who may see a disclosure, retention policy, mandatory-reporting law in a jurisdiction (`safety_log.py` cites statutes in comments; this file does not interpret them).
- Languages beyond the eight panic packs and the English and Spanish screens; Spanish certified-question coverage (`CHANGELOG.md`).
- Quality of the machine-drafted panic packs for six languages.
- The kiosk and HDMI path (`deploy/pi/okae-kiosk*`), and the partner browser flow.
- Physical coercion of a teacher; a teacher who misuses access.
- Accessibility and misuse of the camera in a classroom.
- Timing side channels in retrieval and model queueing (login timing is equalized in `auth.login`).

---

## 8. UNVERIFIED claims

The item numbers are stable; other documents cite them.

1. Ollama listens only on `127.0.0.1`. `setup.sh` does not set `OLLAMA_HOST` (grep); upstream default is localhost, not confirmed on a box.
2. No audio is written to disk anywhere inside faster-whisper or PyAV during transcription (the app route and `voice.py` write none).
3. **Verified in part, 2026-11-11.** Application logs do not carry child text. Every log call in `app/` was read (143 calls, 89 field names). Two call sites carried content and are fixed: the vocabulary service logged the word a student typed, and quiz generation logged a 300-character preview of model output. Exception strings (`exc=str(exc)`, 78 calls) are now handled in the logger itself: whatever the current request carried (JSON body, query string, form fields once parsed) is cut out of every call-site field, and every string field is capped at 400 characters (`app/services/logger.py`, `tests/test_log_privacy.py`, including a real chat turn whose model error quotes the whole prompt). Static guards stop a field named for content or a secret from being added. **Still not covered:** lines written outside a request (insight extraction, grading, the idle worker) get the cap but no redaction; text derived from the request (a transcript, OCR text, a translation) is not the request's own text; a fragment shorter than 12 characters of a long message, or a re-cased copy, is not matched; no log on a real box was read.
4. `SECURITY_BEFORE_PILOT.md` item 1 (WPA2 on the running Pi) holds on any given box; the installer enforces it, a box imaged earlier is unchecked.
5. **Traced by reading, 2026-11-12; still untested.** The `must_change_password` flag is set on the seeded teacher of an image-flashed device and cleared only by the change-password route. `okae-firstboot.sh` runs `scripts.seed_pilot`, which writes `must_change_password=1` on the teacher row; the only statement that clears it is in `auth.py` (the password-change function); `admin_required` enforces it. No test was found, and no image-flashed device was checked.
6. Per-student `camera_enabled`, `session_time_limit`, `access_time_window`, the lockout trigger and `must_change_password` have no test in `tests/` (grep, repeated 2026-11-12). Clearing a lockout is now tested (`tests/test_teacher_pin_reset.py::test_a_reset_clears_a_lockout`).
7. The upload route (`/api/library/upload`) has no dedicated test.
8. Sanitizer coverage for fields not listed in `tests/test_fuzz_inputs.py` was not enumerated.
9. Behavior on a real box of every control above: this document is from the code only, except section 4.11.
10. The encrypted build on Raspberry Pi hardware. Tested on 2026-12-11 on a real Raspberry Pi 5: first boot, activation, a power cycle and a passphrase unlock with student data intact. Not tested on a Pi: a USB stick, the recovery-key unlock (proven on rehearsal cards only), power loss in the middle of a write, the HDMI kiosk showing the locked page, the reveal page on a real screen.

### 8.1 Verified

Each control below was a gap or did not exist when this file was first written. Each was confirmed for this revision by reading the code and locating its tests. None was confirmed on a device.

| Control | What was confirmed | How |
|---|---|---|
| Setup code | Required from any non-local request; throttled; fails closed on a missing or malformed file; single use | `app/services/setup_token.py`, `app/main.py` (`/api/setup/create-founder-teacher`), `tests/test_setup_code.py` (21 cases). On a fresh Pi install: not yet exercised |
| Alert watch | 30-second poll; numbers only; roster-scoped; teacher only; read-only; never extends a session | `app/static/js/alert_watch.js`, `tests/test_alert_watch.py`, `tests/js/alert_watch.test.js` |
| Teacher idle time | Separate, longer limit for teachers; never shorter than the student limit; `0` means "same as students" | `app/main.py` (`TEACHER_IDLE_TIMEOUT_MIN`, `_enforce_idle_timeout`), `tests/test_teacher_idle.py` |
| Log redaction | See item 3 | `app/services/logger.py`, `tests/test_log_privacy.py` |
| PIN reset | Teacher only; students only; PIN never in the audit row | `app/main.py` (`api_admin_reset_student_pin`), `tests/test_teacher_pin_reset.py` |
| Stream error reply | Fixed sentence to the child; cause to the log; nothing internal stored | `app/main.py` (`_STREAM_ERROR_EN`, `_STREAM_ERROR_ES`), `tests/test_chat_stream_error.py` |
| Recency gate | Fixed reply through the real chat route; stored; not a safety event; care wins | `app/services/recency_gate.py`, `tests/test_recency_gate.py` |
| Exercise stripper | Applied to every passage before the prompt; ordinary text untouched | `app/services/rag.py` (`_strip_exercises`), `tests/test_exercise_strip.py` |
| Encrypted volume (encrypted build) | Key held off the card; side paths closed; locked page rate-limited; slot changes add, prove, then remove | `okae_vault/`, `deploy/pi/vault/`; tested 2026-11-16 in a Linux virtual machine (24 of 24 checks, a three-reboot boot journey, 81 unit tests, a raw disk scan). Not on a device |
| Dependency triage | 35 advisories, 6 classes, every class names guards that exist | `security/advisories.json`, `scripts/audit_deps.py`, `tests/test_audit_deps.py`, `.github/workflows/audit.yml` |

## 9. Disagreements between the code and `SECURITY.md` or `SECURITY_BEFORE_PILOT.md`

The first edition listed six. Both documents have since been rewritten; the state on 2026-11-12:

| # | Earlier disagreement | Now |
|---|---|---|
| 1 | The checklist said student data was plaintext on the card | Resolved. `SECURITY_BEFORE_PILOT.md` states that data is encrypted with a key created at install, and item 3 states that the key is on the same card (R-1) |
| 2 | The checklist implied the Pi was hardened before a pilot | Resolved. TLS (item 2), the firewall (item 4) and the installer checksum (item 5) are listed as open decisions; none is implemented in `deploy/` or `scripts/` |
| 3 | Image-flashed devices write the teacher's bootstrap password and the Wi-Fi password to the boot partition in plaintext (`deploy/pi/okae-firstboot.sh`) | Stated in `SECURITY_BEFORE_PILOT.md` under "Accepted by design". Not student data, but a credential an imaged card gives away (R-6) |
| 4 | `scripts/backup.sh` was described as the backup tool | Resolved. It is deprecated and refuses to run without an override; the supported path is `scripts/okae_data.py` and the console button (`docs/RUNBOOK.md`) |
| 5 | An assumption that voice is off by default | Stands as a fact to know: `deploy/pi/tutor.env.example` ships `OKAE_VOICE=1` and `OKAE_VISION=0`. The camera is off by default; voice is on |
| 6 | No document stated that the safety log's retry queue is in memory | `docs/RUNBOOK.md` now cites R-4 in its disk-full section. `SECURITY.md` does not mention it |
