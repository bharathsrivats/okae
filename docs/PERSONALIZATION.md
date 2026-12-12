# Personalization under teacher control

OKAE adapts every answer to the student in front of it. The teacher decides what it adapts to.
This document lists every lever, who holds it, what the tutor does with it, and what the device
remembers about each student between sessions. It describes the Pi 5 profile (`OKAE_LEAN_PROMPT=1`); where the classroom-host profile differs, the
difference is stated.

## 1. Three layers, one rule

| Layer | Who sets it | Scope | Examples |
|---|---|---|---|
| Device | the installer, once | every class on the device | screen language, default answer language, Wi-Fi country, curriculum packs |
| Class | the teacher | every student on the device | the class brief, which textbook packs the tutor may cite |
| Student | the teacher | one child | grade, language support, accommodations, learning profile, objectives |

The rule across all three: **the device may suggest, only a person decides.** A student's
learning profile changes only when a teacher saves or approves it.

Two things reach the tutor without a teacher's approval, and both are stated here so the rule
is not read as wider than it is:

- **Learning records.** Quiz results update each concept's mastery status, and the mastery
  snapshot is sent with textbook answers (section 3).
- **Extracted insights, where enabled.** With `OKAE_EXTRACT_INSIGHTS=1` the model writes a short
  list of learning observations every five student turns, and the latest list is sent to the
  tutor. The code default is `1`; the Pi 5 profile sets `0`, so a Pi 5 device does not produce
  them. A teacher can clear a student's insights from the console.

The product is general-purpose. Local context, for example a rural class learning in a second language, enters only
through these levers: the student's country and town, the class brief, the language support a
teacher approves, and suggested questions tagged for that country. Nothing about one country is
built into the tutor itself.

## 2. Every lever, and what the tutor does with it

| Lever | Level | Where the teacher sets it | What the tutor does |
|---|---|---|---|
| Class brief | class | Teacher console, class brief. The model drafts it from the teacher's description; nothing is saved until the teacher saves it; words the draft dropped are flagged. Up to 700 characters | uses it for examples, local facts, vocabulary and language level. It does not choose the reply language |
| Curriculum packs | class | Library, switch a pack off | retrieval ignores that publisher from the next question |
| Grade | student | Profile tab | pitches vocabulary and examples to the age; quizzes draw on books for the student's grade or below, plus one grade above |
| Language | student | Profile tab | sets the student's home language |
| Language support | student | Learning tab (the student can also change the translation setting) | for a student whose language is not English: answers in English, in English with home-language words, or wholly in the home language |
| Country, region or city | student | Profile tab (the student can also set these) | local examples: food, crops, weather, money, places |
| About me, learning style | student | Profile tab (the student can also set these) | adapts the explanation style: balanced, step by step, or real-life examples |
| Accommodations (IEP) | student | Access tab, up to 600 characters. An AI draft can turn notes into clear teaching rules; the teacher saves | follows them on every textbook and general-knowledge answer. A student cannot edit them. They are not sent on a `#fast` answer (section 6) |
| Learning profile | student | **Learning tab** (section 4) | pace, what helps, what to practice, strengths, interests |
| Today's lesson plan | student | Notes tab, up to 2,000 characters; the first 1,500 reach the tutor | orients every textbook answer to the plan |
| Private teacher notes | student | Notes tab, up to 1,000 characters. An AI draft can tidy a note into an instruction; the teacher saves | follows them as instructions, after giving the correct answer |
| Weekly objective | student | Notes tab, up to 200 characters | steers toward it when it fits |
| Subject lock | student | Access tab | keeps the current chat session on one subject and ignores the student's choice of teaching style; clears when the session ends |
| Access window | student | Access tab: permitted hours (`HH:MM-HH:MM`) and a weekend switch | enforced in code, not by the model: a question outside the hours gets a fixed "come back during your hours" reply |

Which answers carry each lever is in section 6.

The student never sees the teacher's fields. The student's own panel shows their name, grade,
country, learning style and mastery, and the latest extracted insight where extraction is on.

## 3. The memory the device keeps

| Record | Written when | Used for | Who sees it |
|---|---|---|---|
| Chats | every question and answer | history, the student's own chat list | student, teacher |
| Mastery per concept | after quiz answers | the mastery snapshot in textbook answers (up to three concepts, and only those the question is about); evidence for the learning profile | student (own), teacher |
| Quiz results | after grading | spaced review; evidence for the learning profile | student (own), teacher |
| Vocabulary | when the student taps a word; an opt-in scan can also add words | review | student |
| Session bridge | after sign-out, by the idle worker when the classroom is quiet (`OKAE_SESSION_BRIDGE=1`) | "pick up where you left off" in textbook answers and on the welcome card | student (own), tutor |
| Learning profile, all versions | when a teacher saves, approves or restores | what the tutor is told about the student | teacher; included in the student's own data export |
| Suggested profile updates | at the end of each session, and every 10 questions | the teacher's review queue | teacher; included in the student's own data export |
| Extracted insights | every five student turns, only with `OKAE_EXTRACT_INSIGHTS=1` (off on the Pi 5 profile) | sent to the tutor | student (own), teacher, who can clear them |

Everything is stored on the device, in a database encrypted with SQLCipher when the device key
is present. Nothing is sent anywhere. In the standard build the key sits on the same card, so this
protects a copied database file, not a copied card. The encrypted build: student data in a
LUKS2 volume whose key is kept off the memory card (a school USB stick every day, a teacher
passphrase when the stick is absent, a recovery key held by the deploying team; the project holds
no key). The default for shipping images (`deploy/pi/build_image.sh`), tested on a Linux virtual
machine with the real encryption tools and, on 2026-12-11, through a full first boot, activation,
power cycle and passphrase unlock on a real Raspberry Pi 5. Design: [`KEY_MANAGEMENT.md`](KEY_MANAGEMENT.md).

One signal is used and not kept as a profile: each question is checked for plain signs of
frustration or confidence, and that answer's tone is softened or stretched accordingly. It
applies to that answer only.

## 4. The learning profile: suggested from evidence, approved by the teacher

**Fields.** Pace (needs more time, steady, ready for more challenge), works best with, working on,
strong in, language support, interests. Interests are never suggested; only a teacher writes them.

**When the device looks again.** Whenever a session closes (sign-out, "New chat", resuming
another chat, the session time limit) and after every 10 questions (`OKAE_PROFILE_EVERY`). The
check is plain arithmetic over the student's learning records. It calls no model, so it costs a
waiting child nothing and never takes the single answer slot.

**What it reads.** Over the last 30 days:
- quiz accuracy per concept;
- mastery status;
- how often the student asked for something to be explained again (a fixed list of English and
  Spanish phrases);
- how many questions were in the home language;
- how many questions used `#fast`;
- on how many separate days the student was active.

**What it keeps and what it never infers.** The check counts over the student's questions and
stores only the counts. The evidence the teacher sees is counts, accuracy and concept names,
never the child's words. A suggestion draws no conclusion about health, mood, family or home life.

**Minimum evidence.** At least 8 questions or 4 quiz answers in the window, on at least 3
separate days. One bad afternoon is not a profile.

**Rules.**

| Field | Suggested when |
|---|---|
| Pace: needs more time | at least 8 quiz answers and the upper end of an 80% confidence interval on accuracy is 60% or lower; or at least 12 questions and one in five or more asks to explain again |
| Pace: ready for more challenge | at least 8 quiz answers and 12 questions, the lower end of the interval is 70% or higher, and fewer than one question in ten asks to explain again |
| Pace: steady | at least 8 quiz answers and 12 questions, and neither rule above applies |
| Working on | concepts marked struggling, or at 50% or less over at least three attempts (up to six) |
| Strong in | concepts marked mastered, or at 80% or more over at least three attempts (up to six) |
| Language support | for a student whose language is not English: 60% or more of questions in the home language suggests whole answers in the home language; 20% or more suggests English with home-language words; otherwise English |
| Works best with | half or more of the questions used `#fast` and the field is empty: "short, direct answers first" |

Pace counts the last 14 days twice, so a student who has turned a corner is noticed within about
two weeks. Three guards keep it from flapping:
- no pace change is suggested within 10 days of any saved version;
- a change straight back to the previous pace is held for 21 days;
- a proposal the teacher rejected or revised is not shown again for 14 days.

A suggestion is queued only when pace, language support, works best with or working on would
change. A longer strengths list alone does not ask for a teacher's time.

**The teacher's queue.** The console lists "N learning profile updates to review". Each student's
Learning tab shows the suggestion beside the current profile, with the evidence in one line. The
teacher can:
- **Approve** it;
- **Edit before saving**, adjusting it and saving it as a revision;
- **Reject** it;
- edit the profile directly at any time.

A newer suggestion replaces an older one that is still waiting. The same proposal never queues
twice. Every save, restore and decision is written to the audit log.

**What reaches the tutor.** Only the approved profile, as a short block in the student's context:

```
LEARNING PROFILE (approved by the teacher):
Pace: needs more time. Go in small steps and check understanding after each one.
Working on: fractions.
Strong in: multiplication.
```

A suggestion never reaches the tutor. Saving a language support value also switches the answer
language setting of a student whose language is not English.

The block is built on the Pi 5 profile's prompt path (`OKAE_LEAN_PROMPT=1`). On the
classroom-host path (`OKAE_LEAN_PROMPT=0`) the profile is stored, suggested and versioned in the
same way, and `app/services/prompt.py` does not place it in the prompt.

## 5. Nothing is overwritten

Every save is a new version: a teacher edit, an approved suggestion, a revision, a restore. The
earlier versions stay. The Learning tab lists the most recent 20 with their source and date, and
**Restore** brings any of them back as a new version.

The versions live in the encrypted database, so the weekly encrypted backup
(`okae-backup.timer`) and the console's encrypted export both carry the whole history. Restoring
a backup on a new card restores every version. No plaintext copy of a profile is written to
disk, because a profile describes a child. Deleting a student deletes their profile, its
versions and their suggestions with them; backups made earlier still hold them
(`docs/RUNBOOK.md`, section 17.2).

## 6. Two modes: personal by default, fast on request

A question is answered from the textbooks with the full student context. A student who types
`#fast` anywhere in a question asks for speed instead. When the textbooks have nothing on a
question, the tutor answers from general knowledge and leaves the teacher's agenda out, so a
general question is not turned into the week's lesson plan.

| Sent to the tutor | Textbook answer | No textbook match | `#fast` |
|---|---|---|---|
| Name, language, language support, country and town | yes | yes | yes |
| Class brief | yes | yes | shortened to 260 characters |
| Grade, about me, learning style | yes | yes | no |
| Accommodations | yes | yes | no |
| Approved learning profile | yes | yes | no |
| Extracted insights, where enabled | yes | yes | no |
| Tone signal for this question | yes | yes | no |
| Teacher notes, weekly objective, lesson plan | yes | no | no |
| Subject lock, the student's chosen teaching style | yes | no | no |
| Mastery snapshot, last-session bridge | yes | no | no |
| Textbook passages | yes | none found | no |

Every safety check runs in all three.

**When the context does not fit.** The model reads at most 4,096 tokens. If a turn would exceed
that, the least important context is removed first, in this order: chat history, insights,
bridge, mastery snapshot, a shorter lesson plan, a shorter teacher note, the short class brief,
fewer passages, a shorter about me, the lesson plan, the class brief, and last the notes and
objective. The system prompt, the accommodations, the approved learning profile and the
student's question are never trimmed.

### Measured on a Pi 5

The same five textbook questions were asked for one student whose teacher note read "use
cricket examples, keep paragraphs short". Each row is one setting:

| Setting | First word (median) | Note followed | Paragraph length | Key facts |
|---|---|---|---|---|
| Notes not sent | 49.6 s | no | 36 words | 4 of 5 |
| Notes sent as "teacher notes" | 49.4 s | 0 of 5 used cricket | 44 words | 4 of 5 |
| Notes sent as instructions | 50.6 s | 3 of 5 | 28 words | 4 of 5 |
| Instructions, correct answer first (shipped) | 50.3 s | 3 of 5 | 34 words | 5 of 5 |

Three findings:
- **Cost.** Sending the notes cost nothing measurable: they added about 49 tokens, and the device
  served them from its cache.
- **Wording.** The small model followed the note only once it was written as instructions.
- **Correct answer first.** Without the "correct answer first" clause, a forced example could
  push the answer past its length limit before the key fact. The shipped wording asks for the
  correct answer first, then the teacher's style wherever it fits.

## 7. Configuration

| Setting | Default | Effect |
|---|---|---|
| `OKAE_LEARNER_PROFILE` | 1 | 0 turns off suggestions and keeps profiles out of the prompt |
| `OKAE_PROFILE_EVERY` | 10 | questions between checks (each session end is always checked) |
| `OKAE_LEAN_PREAMBLE` | 0 | 1 drops notes, objective, bridge and insights from textbook answers (section 6) |
| `OKAE_EXTRACT_INSIGHTS` | 1 in code, 0 on the Pi 5 profile | 1 lets the model write learning insights every five student turns (section 1) |
| `OKAE_AUTO_L1_MODE` | `enhanced` | language support for a student with no setting of their own: `enhanced` (English with home-language words) or `full` (whole answers in the home language) |
| `OKAE_REGION` | none | install-time defaults for a region (screen language, answer language, Wi-Fi country). Known value: `guatemala` |

Code: `app/services/learner_profile.py` (profile, evidence, suggestions, versions);
`app/services/class_profile.py` (class brief and AI drafts); `app/services/prompt.py` (what the
tutor is told); `app/services/insights.py` (extracted insights); `app/services/quiz.py`
(mastery); teacher console `app/templates/admin.html`, `app/static/js/admin.js`.
Tests: `tests/test_learner_profile.py`, `tests/test_class_profile.py`,
`tests/test_prompt_budget.py`.
