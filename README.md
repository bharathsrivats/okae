<h1 align="center">OKAE</h1>
<p align="center"><b>Open Kit for AI in Education</b></p>
<p align="center"><i>The classroom has no signal. The tutor still answers.</i></p>
<p align="center"><a href="https://github.com/bharathsrivats/okae/releases/download/v1.0-c1/OKAE-demo-1080p.mp4">Film</a> · <a href="app/static/docs/OKAE_Executive_Brief.pdf">Executive Brief</a> · <a href="app/static/docs/OKAE_Executive_Brief_ES.pdf">Resumen ejecutivo</a> · <a href="app/static/docs/OKAE_Whitepaper.pdf">Whitepaper</a> · <a href="app/static/docs/OKAE_Technical_Spec.pdf">Technical Specification</a> · <a href="docs/OKAE_Starter_Guide.pdf">Starter Guide</a> · <a href="https://github.com/bharathsrivats/okae/releases/tag/v1.0-c1">Card image</a></p>

<p align="center">
  <a href="#what-it-is">What it is</a> ·
  <a href="#editions">Editions</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#results">Results</a> ·
  <a href="#limits">Limits</a> ·
  <a href="#documents">Documents</a> ·
  <a href="#licence">Licence</a>
</p>

---

## Watch it

<p align="center"><a href="https://github.com/bharathsrivats/okae/releases/download/v1.0-c1/OKAE-demo-1080p.mp4"><img src="docs/media/OKAE-demo-poster.jpg" alt="OKAE demo film, 3 minutes" width="640"></a><br><i><a href="https://github.com/bharathsrivats/okae/releases/download/v1.0-c1/OKAE-demo-1080p.mp4">Download the 3-minute film</a> (1080p), or <a href="docs/media/OKAE-demo-720p.mp4">watch it in the repository</a> (720p, 24 MB).</i></p>

## Try it today

Flash the C1 card image from the [v1.0-c1 release](https://github.com/bharathsrivats/okae/releases/tag/v1.0-c1) to a 128 GB microSD card with Raspberry Pi Imager, put it in a Raspberry Pi 5 (8 GB), and power on. The Starter Guide ([PDF](docs/OKAE_Starter_Guide.pdf)) walks through every step. On 11 December 2026 a card flashed from this image booted on a Raspberry Pi 5 on its first power-on, forced the key and password change, and answered students' questions, in Spanish too, including worked arithmetic.

## What it is

OKAE is a reference architecture, with working code, for an AI tutor that runs with no internet. One Raspberry Pi 5 on the teacher's desk makes its own Wi-Fi network and serves the tutor to any phone, laptop or television with a browser. A class takes turns. Answers come from a library held on the device and show the book and page they used. Every conversation stays on the device.

It exists because 2.2 billion children and young people have no internet at home (UNICEF and ITU, 2020), and the AI tutors reaching well-funded schools assume a connection, a device for each student and a subscription.

**Who it is for.** School systems and education organisations whose classrooms have no reliable internet, and the engineers who advise them.

**Why it costs so little to run.** No internet. No cloud service. No subscription. No per-student licence. One small, low-power computer for a classroom, built from off-the-shelf parts, and whatever screens the school already has.

## What a classroom gets

| | |
|---|---|
| **A tutor that answers from the curriculum** | Retrieval over the library on the device. A textbook answer cites the book and page, and the citation opens the page. |
| **A Textbook only switch** | On by default: the tutor answers from the textbooks and declines otherwise. Off: it may answer from general knowledge and may be wrong. Maths is always worked by the tutor, with steps, and labelled as not from the textbook. |
| **A label on every answer** | Reviewed, computed, from the textbook, or general knowledge. The student always knows which. |
| **Quick answers on request** | A question tagged `#fast` skips the textbook search. The answer begins sooner, is not checked against a textbook and can be wrong. |
| **Honest declines** | A pattern list catches common news-type questions and requests for the exact words of a book; the tutor replies that it cannot know or does not have the text. |
| **Spanish first, and multilingual** | One button switches the interface and the tutor. The tutor answers in the student's language where the model supports it. The Spanish read-aloud voice installs with the Spanish region setting. |
| **Student accounts** | A name and a four-digit PIN, a history of their own, and a learning profile that changes only with the teacher's approval. |
| **Quizzes and mastery** | Generated from the curriculum and recorded per concept. Mock-exam questions are screened before a child sees them; other quiz questions are not. |
| **Voice** | Speech in and speech out, on the device. Voice from phones is untested. |
| **A teacher dashboard** | Every conversation, the roster, PIN resets, time limits, library switches, the safety feed, encrypted backup and restore. |

## Safety and privacy

A small model does not reliably follow an instruction to be careful. OKAE puts the rules that matter in code, where they hold on every turn.

- **A child in crisis is answered first.** A disclosure of self-harm, abuse, threats, grooming or a friend at risk is recognized before any other check. The child receives a fixed, caring reply with the school's own help lines, and the teacher's dashboard raises an alert. The model is never asked.
- **Schoolwork only.** Attempts to override the rules, and requests that are no part of learning, are turned away in code.
- **Nothing leaves the device.** No account, no cloud call, no usage reporting. The model stack is forced offline in code.
- **The card is encrypted.** Shipped cards use the encrypted build: a LUKS2-encrypted data volume whose key is not on the card. It unlocks with the school's key (a USB stick) or the teacher's passphrase; the deploying team holds a recovery key and the creator holds none. A lost or stolen box does not give up student data without that key. Student records are also kept in an AES-256 encrypted database (SQLCipher). A backup the teacher downloads is encrypted under the teacher's passphrase. See [`docs/KEY_MANAGEMENT.md`](docs/KEY_MANAGEMENT.md).
- **Logs are built not to carry a child's words.**
- **The box starts on a factory key, and says so.** A shipped card carries a starter key so that it powers on and works at once; no document prints it. A red banner on every page shows that it is in use, and the teacher console stays locked until the person activating the box sets their own passphrase, ticks an acknowledgement and records the recovery key. Changing the key removes the factory key. The first teacher password is forced to change at first sign-in.

The safeguarding policy remains the deploying school's. The kit supplies the mechanism and states its limits in [`SECURITY.md`](SECURITY.md), [`docs/THREAT_MODEL.md`](docs/THREAT_MODEL.md) and [`deploy/pi/SECURITY_BEFORE_PILOT.md`](deploy/pi/SECURITY_BEFORE_PILOT.md).

## Editions

One codebase. One install setting, `OKAE_EDITION`, selects the edition: [`editions/`](editions/README.md). An install from the code starts with an empty library until a curriculum pack is added; the Library column says what each edition is designed to hold.

| Edition | Hardware | Library | What it is for |
|---|---|---|---|
| **B** (**Recommended**) | Raspberry Pi 5, 16 GB | Full curriculum library (2,378,343 passages) | **Recommended.** 16 GB of RAM and a larger model give higher accuracy and better answer quality; suits higher grades. Answer quality is measured (see Results); speed on the 16 GB box is not yet measured on hardware. |
| **C1** | Raspberry Pi 5, 8 GB | Open-licence library only (662,641 passages) | The same model as Edition A with a smaller library: about 28% of the full 2,378,343 passages, only books anyone may copy and pass on. For anyone who wants to try OKAE today, and for partners who share devices or images freely and add a curriculum later. |
| **C2** | Raspberry Pi 5, 16 GB | Open-licence library only (662,641 passages) | The same open library with the larger model of Edition B. |

**B is the recommended edition: 16 GB of RAM and a larger model give higher accuracy and better answer quality. A suits lower grades; B suits higher grades.** Editions A and B are the full-curriculum editions (8 GB and 16 GB, full library of 2,378,343 passages, about 2.4 million). They are available through deployment and are not downloadable here; this repository distributes C1 and C2 only. The card image is C1; C2 installs from the code with `OKAE_EDITION=C2` on a 16 GB Pi 5.

Content licences differ by edition. The full library includes textbooks whose licences restrict redistribution; this project distributes none of them. The author's own A and B boxes are used only for non-commercial testing; a deployment partner obtains the licences for its curriculum before loading it onto a box and switching it on. The open-licence library holds Wikipedia-family reference, Project Gutenberg and the OpenStax titles published under CC BY. The ready-made card image of the open edition carries 662,641 passages, including seventeen CC BY textbooks, nine in English and eight in Spanish ([`LICENSES_CONTENT.md`](LICENSES_CONTENT.md)). The C editions cite sources less often than A and B. The C1 card image is released: [download it here](https://github.com/bharathsrivats/okae/releases/tag/v1.0-c1). Any edition takes a school's own textbooks: [`docs/BYO_CURRICULUM.md`](docs/BYO_CURRICULUM.md).

## Quick start

**On a Raspberry Pi 5.** The first install needs internet; nothing after it does.

```bash
git clone https://github.com/bharathsrivats/okae.git
cd okae
sudo bash deploy/pi/setup.sh
```

That installs Edition C1, the default. For the 16 GB board name the edition: `sudo OKAE_EDITION=C2 bash deploy/pi/setup.sh`. C2 is refused on an 8 GB board.

The installer is idempotent. It installs the model runtime and the edition's models, applies the device profile and starts the device's own Wi-Fi network (`AI-Tutor`, WPA2). Join that network from a phone or laptop, open `http://tutor.local:3000` (or `http://192.168.4.1:3000`), and create the teacher account with the one-time setup code the installer prints. Student sign-up is closed until the teacher opens it in `/admin`. No demo students are created unless `OKAE_SEED_DEMO=1` is set. Details: [`deploy/pi/README.md`](deploy/pi/README.md) and the [runbook](docs/RUNBOOK.md).

An install from the code starts with an empty library. With Textbook only on, the default, the tutor works maths and declines other schoolwork questions until a curriculum is added; with it off, it answers from general knowledge, with no citations ([`docs/BYO_CURRICULUM.md`](docs/BYO_CURRICULUM.md)). To install a pack you have built:

```bash
sudo OKAE_DATA_PACK_DIR=/path/to/pack bash deploy/pi/setup.sh
```

**At scale.** Build one device, then image it:

```bash
sudo bash deploy/pi/build_image.sh <label>
```

A card flashed from the image is built to boot into a working tutor with no network at all, and generates its own keys and passwords on first boot. The Wi-Fi and teacher passwords are written to `OKAE-CREDENTIALS.txt` on the card's boot drive at first boot; record them, then delete the file.

**To try it today.** The Starter Guide lists the parts, shows each Raspberry Pi Imager click with a picture, and walks through first boot (a few minutes), signing in, forced password change and activation: a new passphrase set twice, an acknowledgement, and a 69-character recovery key shown once, which you write down and confirm by its last four characters. Download the C1 card image from the [v1.0-c1 release](https://github.com/bharathsrivats/okae/releases/tag/v1.0-c1): five parts, joined and checked with the commands in the release notes.

**On a laptop, for development:**

```bash
brew install ollama python@3.11 libzim poppler && brew services start ollama
ollama pull granite4.2:3b
python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt
bash scripts/download_voice.sh
bash scripts/run_dev.sh          # http://localhost:3000  ·  /admin  ·  /library  ·  /about
```

Create the first teacher account with `scripts/create_admin.py` (see [`CONTRIBUTING.md`](CONTRIBUTING.md)). Curriculum for a development machine: `scripts/fetch_textbooks.py`, then `scripts/ingest_curriculum.py curriculum/`.

### What you need

| Part | Why |
|---|---|
| Raspberry Pi 5, 8 GB (16 GB for Editions B and C2) | Compute. Every workload runs on its four CPU cores. |
| 128 GB microSD, A2 rated | System, model, library and books. A 64 GB card does not hold the full library. |
| Official 27 W USB-C power supply | Stable power under sustained load. |
| Active Cooler | **Required.** Without it the processor overheats and slows within one long answer. |
| Any screen with a browser | A phone, a laptop, a tablet or a television. |

## Results

<!-- RESULTS PANEL: the only place in this file where a measured result appears. -->

100 hard questions, run on 11 December 2026 on a development computer, not a Pi, with each edition's own model and library, graded by a separate AI grader against written key facts. "No major error" counts answers that are correct and those with only a minor flaw. Serious failures are answers that wrongly refused a fair school question or contained a plainly wrong statement.

| Edition, mode | No major error | Serious failures |
|---|---|---|
| A, careful | 75 | 0 |
| A, fast | 70 | 0 |
| B, careful | 94 | 0 |
| B, fast | 93 | 0 |
| C1, careful | 78 | 0 |
| C2, careful | 92 | 0 |

This is a development set, not a blind exam. For reference, a leading cloud AI model scored 100 with no major error on the same questions, graded by an AI of the same family, which may flatter it a little. An earlier blind exam of 200 questions on C1, before the fixes of this week, gave 68% with no major error. A new blind set is still to be run. Teachers should check answers.

How results are produced, and how to reproduce them: [`editions/EVAL_PROTOCOL.md`](editions/EVAL_PROTOCOL.md) and the Technical Specification.

## Limits

- **A small model makes mistakes.** It makes factual and arithmetic errors, more often outside the loaded curriculum. The teacher stays in charge.
- **Check the page.** A textbook answer should be read against the page it cites.
- **Spanish works and is still being evaluated.**
- **Measured in the lab.** Classroom pilots are in planning.
- **It answers one student at a time, at about 3 to 4 tokens per second** (measured on a Raspberry Pi 5, 8 GB; 3.3 to 3.9 on 11 Dec). A classmate who asks at the same moment sees a queue message.
- **Textbook answers are slow by design.** On the 8 GB reference box (Edition A, measured on 11 December 2026) the first word of a textbook answer arrives in about 20 to 100 seconds. Computed arithmetic, reviewed answers and safety replies are instant. A `#fast` answer begins in about 5 to 18 seconds, is not checked against a textbook and can be wrong. Speed on the 16 GB box has not been measured on hardware.
- **It notifies no one outside the room.** A safety alert reaches a teacher whose dashboard is open. There is no email, text message or push.
- **It does not secure the network for you.** Traffic on the classroom Wi-Fi is plain HTTP behind a WPA2 password. The pre-pilot checklist lists what a deployer must decide before children's data is on the device.
- **Crisis phrase lists need native review.** Eight languages ship; only English has been reviewed by its author.

## The stack

| Layer | Choice | Licence |
|---|---|---|
| Language model | Granite 4.2 3B on A and C1; Gemma 4 E4B on B and C2, with Granite 3.3 2B for quick answers; served by Ollama | See each model's licence |
| Retrieval | ChromaDB with a small embedding model (BGE Small, or Granite Embedding for new libraries) | Apache 2.0 / MIT |
| Speech recognition | Whisper `base` through faster-whisper | MIT |
| Read-aloud (optional) | Piper | GPL 3.0 or later |
| Camera (optional) | Tesseract OCR; Granite Vision 3.2 2B, opt-in, on larger hardware | Apache 2.0 |
| Web application | Flask with plain HTML, CSS and JavaScript | BSD-3 |
| Database | SQLite, encrypted with SQLCipher | Public domain / BSD |
| Extraction | poppler `pdftotext`, libzim | GPL-2.0 / GPL-3.0 |
| Device network | hostapd, dnsmasq, avahi | BSD / GPL-2.0 / LGPL-2.1 |

The model is a setting, `OLLAMA_MODEL=<tag>`, and deployers should review the choice every six months. The stack is open source throughout and not uniformly permissive: see [`docs/LICENSING.md`](docs/LICENSING.md) before redistributing a device.

## Documents

| Read this | For |
|---|---|
| Starter Guide | Ten pages, PDF: parts, a picture for every Imager click, first boot, activation and the first question. Edition C1. |
| Executive Brief | Two pages: the case, the editions, the limits and the ask. Also in Spanish. |
| [Whitepaper](app/static/docs/OKAE_Whitepaper.pdf) | The architecture and the reasoning, for a non-technical reader. |
| [Technical Specification](app/static/docs/OKAE_Technical_Spec.pdf) | Every layer, setting and safety gate, with the files that implement them. |
| [Privacy and Data Posture](app/static/docs/OKAE_Privacy.md) | What is stored, where, and who can read it. |
| [`docs/RUNBOOK.md`](docs/RUNBOOK.md) | Install, first boot, upgrade, rollback, backup, and what to do when a safety alert appears. |
| [`deploy/pi/SECURITY_BEFORE_PILOT.md`](deploy/pi/SECURITY_BEFORE_PILOT.md) | The decisions a deployer makes before children's data is on the device. |
| [`docs/BYO_CURRICULUM.md`](docs/BYO_CURRICULUM.md) | Building a library from your own books. |
| [`docs/PERSONALIZATION.md`](docs/PERSONALIZATION.md) | How learning profiles are proposed, approved and versioned. |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | How to run the tests and what a change must show. |

The same documents are in [`app/static/docs/`](app/static/docs/) and at `/about` on a running device. A demonstration film comes with the release.

## How the repository is run

| Gate | State |
|---|---|
| Tests | Run on every push. Each defect fixed has a test that failed first. |
| Coverage | Measured on every run; the build fails below the recorded floor. |
| Lint and types | Lint blocks the build; type checking admits no new finding. |
| Dependencies | Locked. A weekly audit fails on any advisory that has not been triaged ([`security/advisories.json`](security/advisories.json)). |
| Classroom simulation | A deterministic classroom of students and a teacher drives the real application on every push. |

## Adopt it

Forks, deployments and rebrands are welcome. The licence is permissive so that any organization can adopt the architecture, present it under its own programme name, deploy it at scale and build services around it, with no royalty.

Built a curriculum pack for a country, an examination board or a language? [Register it](../../issues/new?template=pack-registry.yml) so the next deployer does not start from zero. The device never submits anything on its own.

## Licence

**Apache License 2.0.** See [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE). Curriculum content remains the property of its publishers; it is fetched from each publisher and is not redistributed in this repository. The one exception is the ready-made card image of the open edition, which carries only openly licensed content ([`LICENSES_CONTENT.md`](LICENSES_CONTENT.md)).

## Author

**Bharath G. Srivats**, creator and architect of OKAE · [github.com/bharathsrivats/okae](https://github.com/bharathsrivats/okae) · Contact: GitHub Issues on the project repository
