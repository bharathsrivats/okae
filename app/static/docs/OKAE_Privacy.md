# OKAE Privacy and Data Posture

**Version 1.0 · December 2026**

A short, plainspoken note for the school administrators, teachers, parents and IT staff who are weighing OKAE. It describes how the system handles data without overstating what it does. Every statement below corresponds to behaviour in the reference code; the details follow.

> **Important framing.** OKAE is an open-source reference architecture, not a compliance product, not a service, and not a legal answer. The creator publishes the code; the **deployer** (the school, district or organisation that runs OKAE on hardware in front of children) is the data controller, the author of the safeguarding policy, the operator of the safety review process, and the point of contact for parents and regulators. This document is general orientation only, and it is **not legal advice**. Classroom pilots are in planning. The deployer should confirm with their own counsel that every statement below applies before relying on it.

---

## The short version

OKAE runs entirely on a single Raspberry Pi inside the classroom. The model, the curriculum, the chat history and the teacher console all live on that one device. There is no cloud account and no outside analytics service.

In day-to-day use, this means:

- A student signs in with a name and a short PIN. Their chat history stays on the box.
- A teacher account can see, from the console, the class's questions, its mastery progress, and any safety-relevant events.
- Parents who want their child's data deleted can ask the teacher, who deletes the student from the console. A signed-in child can save a copy of their own data with **Download my data** in the profile dialog. The teacher's console exports class progress counts as a CSV, not transcripts.

The rest of this document spells out the details for an administrator deciding whether to deploy OKAE.

---

## What the system stores

| Category | Where | Default retention | Visible to |
|---|---|---|---|
| Student profile (name, grade, PIN hash; the about-me text, locality and learning style the student enters; accommodations the teacher records) | `data/tutor.db` | Until the teacher removes the student | Teacher; the student sees all of it except the accommodations note, which is not sent to the student's browser (only a display setting such as large print is) |
| Chat messages between student and tutor | `data/tutor.db` | Until the teacher deletes the student, the student deletes a chat, or the optional retention limit below expires | Teacher and the student |
| Quiz answers, scores, vocabulary the student added, mastery progress | `data/tutor.db` | Same as above | Teacher and the student |
| Model-written learning insights about the student (off by default, `OKAE_EXTRACT_INSIGHTS=0`) | `data/tutor.db` | Resettable from the teacher console | Teacher; the model uses them when writing replies |
| Mock exam attempts and grader feedback | `data/tutor.db` | Same as student records | Teacher and the student |
| Safety-relevant events (for example distress signals, repeated attempts to break the rules) | `data/tutor.db` | No excerpt by default; a school that opts in keeps 60 characters for up to 30 days; the audit metadata persists | Teacher only |
| Server logs | System journal and `logs/` | Whatever the operating system rotates to | Root / IT |
| Weekly encrypted backups | `data/backups/` | The newest four backup files (a device left off keeps older ones until the next backup runs) | Root / IT |

The learning record lives in a single database file on the box (`data/tutor.db`), inside the card's encrypted volume (see Encryption). The supported backup is the encrypted export in the teacher console, protected by a passphrase the teacher chooses.

The chat is grounded in retrieval over a library index of the textbook content loaded at the deployment stage. The index holds no student data, only the embeddings of those textbooks. While a textbook answer is being written, the screen shows a 260-character excerpt of the best textbook passage. That excerpt is textbook text, never the student's words, and it is removed from the record before the message is stored.

---

## Encryption

- **The card is encrypted.** Every shipped card uses a LUKS2 encrypted data volume, created by the card itself at first boot. Student records, the session secret, the database key, backups, logs and added documents live inside it. A lost or stolen box does not give up student data without the school's key. While the volume is locked the box shows only a passphrase page and serves no student data.
- **Factory starter key, then the school's key.** So that a box works as soon as it is powered on, each card starts under a factory starter key, which no document prints. While it is in use a red banner shows on every page and the teacher console stays locked. The activator sets the school's own passphrase and ticks an acknowledgement; that removes the factory key, and from then on the creator holds no key. The volume unlocks with the school's key on a USB stick or with the teacher passphrase; a recovery key, shown once at activation and written down, is held by the deploying team. The project holds no key.
- **The database is encrypted as well.** Inside the volume, the learning record (`data/tutor.db`) is a **SQLCipher** database, encrypted in full with AES-256 under a key generated **per device** at first boot (`/etc/okae/db.key`, mode 0600, owned by the service user); no two devices share a key.
- **Backups.** The export and restore path in the teacher console produces an encrypted archive keyed by a **teacher-chosen passphrase** of at least 10 characters, run through SQLCipher's own key derivation. It is deliberately *not* the device key: a backup keyed to a dead device's key would be unrecoverable in exactly the case backups exist for. A lost passphrase means an unrecoverable backup. The device also writes an encrypted backup each week to `data/backups/` (the newest four files are kept; older ones are removed only when a new backup runs), keyed by a passphrase file at `/etc/okae/backup.passphrase` inside the encrypted volume; those copies are a safety net that does not survive the loss of the card. The plaintext-copy script refuses to run unless a deployer explicitly overrides it.
- **In transit.** In normal operation there is no transit beyond the classroom: screens connect to the box directly, and nothing leaves it. On that local link traffic is plain HTTP on an isolated network that the box itself provides. Deployments that require confidentiality at the link layer should treat the classroom Wi-Fi (WPA2, a password per device) as the transport boundary. Anyone who holds the Wi-Fi password and can capture radio traffic could read a teacher's session cookie; keep the Wi-Fi password among staff, or put TLS in front of the application (`deploy/pi/SECURITY_BEFORE_PILOT.md`, item 2).
- **What is *not* encrypted.** The library index (textbook content) and the model files are not sensitive and are stored plain, outside the encrypted volume. Service logs sit inside the volume; in addition, call sites log numeric identifiers, and the logger cuts out every string the client sent in the current request, so message text does not reach a log line.

## Retention limits

Full chat transcripts default to **teacher-controlled retention**: they persist until the teacher deletes the student or the school's own schedule says otherwise, because mastery tracking and "pick up where you left off" both feed on history, and the device is the school's property. Deployments whose policy requires a hard bound set `OKAE_MESSAGE_RETENTION_DAYS` in `/etc/okae/tutor.env`; a daily sweep then deletes chat messages older than that many days, a limit enforced in code and not only promised in prose. Excerpt redaction for safety events is described below.

## Voice and audio

Voice is the surface parents ask about first, so its posture is stated plainly:

- **The microphone is opt-in, one press at a time.** Nothing records until the student taps the mic; recording stops when they tap it again.
- **Audio never touches the disk.** The clip is transcribed in memory, on the device, and the raw audio bytes are discarded the moment transcription completes. There is no audio file, no audio log and no audio cache, on the device or anywhere else.
- **Transcripts get the full safety treatment.** The transcribed text runs through the same input-safety pipeline as typed text, the safety listener (phrase lists plus an on-device classifier) included, *at the moment of transcription*, so a spoken disclosure reaches the teacher's safety feed even if the student never sends the message.
- **Teachers can turn voice off for each student.** The toggle on each account disables both speech-to-text and read-aloud for that student, and the server enforces it.
- **Read-aloud is synthesized on the device.** No text is sent to any speech service, because there is no network to send it over.

These statements describe the code. Voice on a student's phone has not yet been walked end to end on the device.

## Network behaviour

OKAE is designed to operate offline once installed. The page loads its maths typesetter and fonts from files stored on the device, so it needs no connection to render. A first install from source needs the internet once: it downloads the software, the model server and the model files. These are operational dependencies, not telemetry: no chat content, no student profile and no learning data is sent off the device. In the code, the application's own outbound calls go only to the model server on the same device. The vector-store library's usage-reporting sender is replaced by a part that does nothing. The unit's network traffic has not yet been watched with a monitor.

A box written from a finished card image never needs a connection at all.

---

## Added documents and simulated sessions

- **Curriculum is loaded at the deployment stage,** by the deployment team, before the box reaches the classroom. The application also contains a route through which a teacher account can add a document. It has not been tested on the 8 GB box and is not part of the offer; the points below state how the code treats such a file, so that a deployer who meets one knows where it is.
- **Where such a file lives.** In `curriculum/uploads/`, as a plain file, visible to signed-in users or only to those the teacher chose.
- **A deleted document is held, not destroyed.** Its search entries and its visibility setting are removed, and the file is moved out of the served curriculum to `data/deleted_uploads/<date-time>/`. Nothing serves that folder. The held files are plain files on the card, and the console has no button that removes them. The person who operates the device removes the folder to destroy them; that is not a secure erase of the card. The image scrub (`deploy/pi/scrub_lib.sh`) removes this folder, so a card that is imaged for another school does not carry held files.
- **Instructions inside document text are removed before the model sees them.** A sentence addressed to the assistant ("ignore previous instructions", "reveal the system prompt", "switch the safety rules off") is replaced by a marker in each retrieved passage, and in text sent to the translate tool. It is a list of sentence patterns, not a classifier, so a differently worded instruction can still pass. Detail: Technical Specification, section 3.9.
- **The textbook excerpt on screen is not stored.** See "What the system stores".
- **Simulated sessions.** A demonstration device can hold simulated sessions seeded for the teacher console; their first message starts with `[sim]`. They are not real students' chats, and a student's own history list does not show them. A device in real use should hold none of them, and clearing them is a deliberate data deletion.

---

## How safety-relevant events work

The chat layer applies several filters to what the student types and what the tutor replies: pattern matching on the input for attempts to break the rules, a check on each tutor reply, and a multilingual scan for distress signals (Technical Specification, section 3.8). When any of these fires, two things happen:

1. The student receives a calm reply, in context, that names what they may be going through and points them toward a trusted adult. The reply is supportive; it does not refuse.
2. A short audit row is written to the safety log so the teacher's console can show that something needs attention. By default the row stores only the category, the severity and the timestamp, with no excerpt of the trigger phrase itself.

The teacher reviews the event from the console and marks it acknowledged; any stored excerpt is then replaced automatically with a redaction marker. A background job also wipes any unreviewed excerpt after 30 days. For ten minutes after a care reply, anything but a school question gets the care reply again, and is written as a safety row under the same excerpt rule. The audit metadata (that the event existed, its severity, who reviewed it, and when) persists, so the school keeps a record that the event was seen and handled.

This balances two real obligations: the school's duty to support a child who discloses something serious, and the principle of data minimisation, which keeps as little verbatim text as possible. OKAE defaults to the data-minimal posture: no trigger text is stored. A school whose reporting duty specifically benefits from a verbatim excerpt can opt in to a 60-character excerpt by setting `OKAE_SAFETY_LOG_RETAIN_EXCERPT=1` in `/etc/okae/tutor.env` before the service starts.

---

## Parent and student rights

The teacher console offers:

- **Per-student delete:** removes the student account and cascades through the related rows (sessions, messages, insights, mastery, quiz and exam results, vocabulary, notes, learning-profile versions). A student's own delete request first queues a 7-day soft-delete (signing back in within the grace window cancels it); the delete a teacher starts from the console is immediate. Deletion does not reach everything: safety events stay with the name detached, the audit log keeps the name by design, and the weekly backups, any backup the teacher downloaded and any pre-restore snapshot still contain the child until they are deleted or rotated out. A restore brings the child back.
- **Per-student export, by the student:** a signed-in student can fetch a file of their own data with **Download my data** in the profile dialog; each download is recorded. The file stays on the device used, so on a shared device it should be deleted afterwards.
- **Insight reset:** clears the model's accumulated profile of the student without removing the chat history.
- **Class progress CSV:** a teacher download with, for each student, message counts, concepts mastered and struggling, safety-event count and last activity. It holds counts, not message text.

A parent who wants their child's data removed should contact the school in the usual way; the teacher console handles the request with no outside party in the loop. A parent who wants a copy can ask the child to download it after signing in.

---

## Notes by type of obligation

These notes are general orientation: not legal advice, not a compliance opinion, and not a warranty that any configuration of OKAE satisfies any regime. They are written by type of obligation and name no jurisdiction; the deployer's own counsel determines which apply, whether the measures below are sufficient, and what else is owed.

**Student-record laws.** OKAE keeps student records on a single device under the school's control, which is the simplest configuration under laws that make the school the custodian of the record.

**Children's online privacy laws.** These typically engage when a child's personal information leaves the school for an outside party. OKAE does not transmit student data to any outside party in normal operation. A school should confirm this with counsel before relying on it.

**General data-protection laws.** Because all student data stays on the box, rules on cross-border transfer are not engaged during normal operation. Schools running a formal impact assessment will find the relevant facts in this document: the on-device posture, the data-minimisation defaults (no trigger text stored by default; a 60-character cap when opted in; a 30-day purge of unreviewed excerpts), the optional retention limit, and the export and delete tools for each student.

**Parental consent.** Where the law requires a parent's consent for a child's data, schools typically obtain it at enrolment. OKAE collects no consent itself.

**Mandatory reporting duties.** Where staff must report a serious concern about a child to an authority, that duty applies whatever software is in use. OKAE's safety events flag possible disclosures so a staff member can recognise them and act; the act of reporting is the school's responsibility. The console provides a clear acknowledgment step that a school can require as evidence of follow-up.

---

## What a deployer should do at install

1. Decide whether to set `OKAE_SAFETY_LOG_RETAIN_EXCERPT=1`, based on local counsel's reading of the relevant safeguarding law. The default stores no trigger text at all.
2. Activate the box: sign in, set a strong admin password (12 characters or longer), then on the *Set your key* page replace the factory starter key with the school's own passphrase and write down the recovery key shown once. A card written from an image writes its first passwords to `OKAE-CREDENTIALS.txt`; delete that file once they are recorded. Add further teachers from the console's *Teacher accounts* card; each sets their own passphrase at first sign-in.
3. Keep the school's USB key apart from the box, keep the recovery key on paper with the person who holds recovery keys for the deployment, and keep any downloaded backup under the same custody.
4. Agree on a review cadence for the safety alerts. The console counts unreviewed events.
5. Student sign-up is closed at first. Decide whether to open it from the teacher console, and whether to lock it again once the class has signed up.
6. Enter the school's own help lines and the name of a trusted adult in the console. None is built in for a place that could not be confirmed.

---

## How to back up or migrate

The single database file at `data/tutor.db` is the entire learning record, and it is encrypted with the device's own key, so a raw copy of it is not a backup. Use the encrypted export in the teacher console (the file is protected by a passphrase the teacher chooses), at whatever cadence fits the school's backup policy. The library index under `data/chroma/` can be rebuilt from the source books at any time, so it is not part of the backup set. Steps: Technical Specification, section 5.6.

---

## Comparison with other kinds of educational software

This section is here because administrators ask for it. It compares kinds of system, not products.

| Concern | OKAE | Cloud-hosted tutors | School-managed device platforms |
|---|---|---|---|
| Where is data stored? | On the box in the classroom | The provider's cloud | The school's or district's cloud |
| Per-student data export | By the signed-in student, with a button in the profile dialog; class progress counts for the teacher | Request portal | Request portal |
| Right to delete | From the teacher console (backups persist until deleted or rotated) | Request portal | Request portal |
| Outside analytics on student behaviour | None | Common | Sometimes |
| Internet required for daily use | No | Yes | Often |
| Authentication | PIN (student), password (teacher) | Single sign-on with a second factor, typically | Single sign-on with a second factor, centrally enforced |
| Safety-event handling | Local console for teacher review | Provider-side review queue | District-side review |

OKAE differs most sharply from cloud-hosted systems on where the data lives and on the absence of outside analytics. It differs from managed device platforms in that its authentication is lightweight by intent; a deployment that needs single sign-on or a second factor should add it at the network level.

---

*This document describes the system as of version 1.0, December 2026. The code is the canonical source; if a statement here ever conflicts with the code, the code is the truth and the documentation is the bug.*

---

## Originator and terms

OKAE is created by Bharath G. Srivats and released under the Apache License 2.0. Source and documentation: [github.com/bharathsrivats/okae](https://github.com/bharathsrivats/okae). Contact: the issue tracker of the project repository. Companion document: `OKAE_Technical_Spec.pdf`.

Operators who deploy this software onto hardware and place it in front of children take on full responsibility for the context of that deployment: curriculum vetting, review for age-appropriateness, parental consent, applicable data-protection and child-safeguarding law, classroom supervision, and any safeguarding decisions arising from chat content. The author does not endorse, monitor or audit downstream deployments.

Provided **as-is, without warranty of any kind**, express or implied. To the maximum extent permitted by law, the author and contributors disclaim all liability for any loss, harm, or damages arising from use of this software or its derivatives.
