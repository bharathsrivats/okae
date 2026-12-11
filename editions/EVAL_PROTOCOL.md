# Accuracy protocol (registered 2026-12-08, before any run)

## What is measured
Answers from the real chat route, on the Mac copy of each edition with the reference library.
Each answer is graded by a reader who does not know which settings produced it:
**correct**, **minor** (right result, a flawed detail), **major** (wrong or invented), **no answer**.
Reported: share fully correct and share with no major error, with 95% Wilson intervals.
The unit is the question, not the repeat: a question with any major answer in 3 runs counts as major.

## Sets
| Set | Size | Use |
|---|---|---|
| Regression | 57 seen questions | tuning and not breaking what works |
| Tuning batches | about 40 new questions per cycle, by subject | find and fix failures |
| Held-out | 120, sealed (checksum recorded) | first look gives the baseline; after its failures are read it is spent |
| Subject certification | 60 or more unseen per subject | decides which subjects are called clean |

## The loop
1. Baseline on the current benchmarked settings. Nothing is changed first.
2. Reference run: the strongest local model on the same retrieval and questions, no output cap of ours.
3. One change per cycle, on one batch, then the regression set. Keep it only if it gains on the batch,
   loses nothing on regression and does not push the first word past the current budget on the box.
4. Two cycles in a row that close less than a quarter of the remaining gap: stop tuning prompts and
   find the root cause.

## Steady state
The last two cycles move the no-major-error share by under 2 points, and three repeats of the final
settings agree within 3 points.

## A clean subject
No major error in at least 60 unseen questions (95% confidence the true rate is under about 5%).
Fewer questions can show a subject is weak, never that it is clean.

## Not covered by a Mac run
Speed, first-word time, heat and memory on the box; Spanish quality review by a native speaker.
Budgets from the 8 GB box are held by keeping the prompt no longer than today's unless measured on a Pi.

## Silence over wrong (registered 2026-12-08, owner's rule, before any run of these arms)
| Arm | What changes (each is a switch, all off in the shipped profile) |
|---|---|
| S0 | nothing |
| S1 | `OKAE_STRICT_ANSWERS=1`: no tight textbook match, so code declines and no model is asked |
| S2 | S1 plus short answer-first replies and the add-on sentence guard (`answer_guard`, built, not yet connected) |

Reported for each arm, over all questions asked: share declined, share answered, and among answered the share
fully correct and with no major error. Also the share of in-curriculum questions wrongly declined.
Target: at least 95% of answered questions with no major error. A decline is never counted as correct.
Limit known now: a textbook match does not prove the sentences written from it are right.
Seen so far (partial, seen questions, 25 live answers): long answers with no passage 0 of 5 fully correct, 4 major;
with a passage 5 of 11, 2 major.
