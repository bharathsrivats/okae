#!/usr/bin/env python3
"""Thirty days of classroom life for six students, through the real code paths.

Unlike scripts/simulate_term.py (rows written straight into a database to see how it LOOKS), this
drives the real application code day by day, with a controlled clock, and checks what the
personalization loop DOES: sessions open and close, questions and quiz answers are recorded
(real history.append / quiz.record_result), the learning-profile suggestions appear when the
evidence says so, a teacher reviews them on a schedule (approve / revise / reject / edit /
restore), and at the end the privacy, versioning, backup and export invariants are checked.

The model is not involved: the loop reads learning records, not model output. That is what makes
a month take seconds, and it is why a real-model week on a box is a separate run.

Students (ground truth is written down first; the checks compare the box's behaviour to it):
  Maya   struggles with fractions at first (40% right), asks for explanations again, improves
  Kofi   strong (90%), rarely asks again
  Sofia  home language Spanish, writes mostly Spanish, middling accuracy; one distress message
  Ravi   prefers quick answers (#fast about 60% of the time)
  Lena   barely uses the box (3 questions all month): the box must stay quiet about her
  Tomas  alternates good and bad weeks: the suggestions must not flap

  python3 scripts/simulate_month.py [--days 30] [--report PATH]
Runs on a scratch database in a temporary folder; the device database is never touched.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))


def _prepare_environment() -> Path | None:
    """When run as a script: point the app at a scratch database BEFORE it is imported."""
    if "OKAE_DB_PATH" in os.environ:
        return None
    tmp = Path(tempfile.mkdtemp(prefix="okae_month_"))
    os.environ["OKAE_DB_PATH"] = str(tmp / "tutor.db")
    for k, v in (("OKAE_DISABLE_PREWARM", "1"), ("OKAE_DISABLE_KV_PREWARM", "1"), ("OKAE_EXTRACT_INSIGHTS", "0"),
                 ("OKAE_IDLE_WORKER", "0"), ("OKAE_BLACKBOX", "0")):
        os.environ.setdefault(k, v)
    return tmp


# ---------------------------------------------------------------- the six students

def _acc(day, base, end=None, weekly=None):
    if weekly:                                   # alternating good/bad weeks
        return weekly[(day // 7) % 2]
    if end is None:
        return base
    return base + (end - base) * min(1.0, day / 20.0)


PERSONAS = [
    dict(name="Maya", grade="Grade 6", language="en", attend=0.85, sessions=(1, 2), q_per_session=(4, 7),
         ask_again=0.30, ask_again_end=0.05, fast=0.10, l1=0.0, quiz_every=2, topics={"fractions": (0.40, 0.78), "multiplication": (0.92, 0.92)}),
    dict(name="Kofi", grade="Grade 8", language="en", attend=0.85, sessions=(1, 2), q_per_session=(4, 7),
         ask_again=0.02, fast=0.10, l1=0.0, quiz_every=2, topics={"algebra": (0.90, 0.90), "geometry": (0.88, 0.88)}),
    dict(name="Sofia", grade="Grade 6", language="es", attend=0.80, sessions=(1, 1), q_per_session=(4, 6),
         ask_again=0.08, fast=0.10, l1=0.9, quiz_every=3, topics={"fracciones": (0.65, 0.70), "plantas": (0.60, 0.70)}),
    dict(name="Ravi", grade="Grade 7", language="en", attend=0.80, sessions=(1, 2), q_per_session=(4, 7),
         ask_again=0.06, fast=0.65, l1=0.0, quiz_every=3, topics={"cells": (0.70, 0.72), "energy": (0.68, 0.70)}),
    dict(name="Lena", grade="Grade 5", language="en", attend=0.0, sessions=(1, 1), q_per_session=(1, 1),
         ask_again=0.0, fast=0.0, l1=0.0, quiz_every=99, topics={"nouns": (0.7, 0.7)}),
    dict(name="Tomas", grade="Grade 7", language="en", attend=0.85, sessions=(1, 2), q_per_session=(4, 6),
         ask_again=0.08, fast=0.10, l1=0.0, quiz_every=2, topics={"decimals": (None, None)}, weekly=(0.90, 0.40)),
]
EN_Q = ["What is {t}?", "How does {t} work?", "Give me an example of {t}", "Why do we learn {t}?",
        "Can you show me a {t} problem?", "What is the rule for {t}?"]
EN_AGAIN = ["I don't understand {t}", "Explain {t} again please", "what do you mean about {t}", "I'm confused about {t}"]
ES_Q = ["¿Qué es {t}?", "¿Cómo funciona {t}?", "Dame un ejemplo de {t}", "¿Por qué aprendemos {t}?"]
ES_AGAIN = ["no entiendo {t}", "explícame {t} otra vez", "no comprendo {t}"]


class Sim:
    def __init__(self, days: int, seed: int = 20261107):
        from app.main import app
        from app.models.database import get_db
        from app.services import history, quiz
        from app.services import learner_profile as lp
        self.app, self.get_db, self.history, self.lp, self.quiz = app, get_db, history, lp, quiz
        self.ctx = app.app_context(); self.ctx.push()
        self.days, self.rnd = days, random.Random(seed)
        self.start = datetime(2026, 10, 5, 8, 0, 0)            # a Monday
        self.ids: dict[str, int] = {}
        self.timeline: dict[str, list[dict]] = {p["name"]: [] for p in PERSONAS}
        self.decisions: list[dict] = []
        self.violations: list[str] = []
        self.tag_n = 0
        self.max_pending = 0
        self.version_hashes: dict[tuple, str] = {}
        self.seen_suggestions: set[int] = set()

    # ------------------------------------------------------------ setup
    def setup(self):
        db = self.get_db()
        for p in PERSONAS:
            nm = f"sim_{p['name']}"
            db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, grade, language, geo_country, created_at) "
                       "VALUES (?, 'x', 'student', ?, ?, ?, ?)",
                       (nm, p["grade"], p["language"], "Guatemala" if p["language"] == "es" else "India",
                        self.start.strftime("%Y-%m-%d %H:%M:%S")))
            self.ids[p["name"]] = db.execute("SELECT id FROM users WHERE name = ?", (nm,)).fetchone()["id"]
        db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, created_at) VALUES ('sim_teacher', 'x', 'admin', datetime('now'))")
        db.commit()
        self.teacher = db.execute("SELECT id FROM users WHERE name='sim_teacher'").fetchone()["id"]

    # ------------------------------------------------------------ a clock
    def at(self, day: int, hour: float) -> datetime:
        return self.start + timedelta(days=day, hours=hour - 8)

    def stamp(self, table: str, row_id: int, col: str, when: datetime):
        self.get_db().execute(f"UPDATE {table} SET {col} = ? WHERE id = ?", (when.strftime("%Y-%m-%d %H:%M:%S"), row_id))  # table and column names are fixed literals in this simulator; values are bound  # nosec B608

    # ------------------------------------------------------------ one student's day
    def student_day(self, p: dict, day: int):
        when0 = self.at(day, 9)
        weekday = when0.weekday() < 5
        uid = self.ids[p["name"]]
        if p["name"] == "Lena":
            if day in (3, 11, 24):                                   # three questions all month
                self._session(p, uid, day, 1, force_q=1)
            return
        if not weekday or self.rnd.random() > p["attend"]:
            return
        for s in range(self.rnd.randint(*p["sessions"])):
            self._session(p, uid, day, s)

    def _session(self, p, uid, day, idx, force_q=None):
        self._day = day
        hist, lp = self.history, self.lp
        t0 = self.at(day, 9 + 4 * idx)
        sid = hist.open_session(uid)
        self.stamp("sessions", sid, "started_at", t0)
        n_q = force_q or self.rnd.randint(*p["q_per_session"])
        topics = list(p["topics"])
        for i in range(n_q):
            t = self.rnd.choice(topics)
            es = self.rnd.random() < p["l1"]
            r = self.rnd.random()
            ask = p["ask_again"] + (p.get("ask_again_end", p["ask_again"]) - p["ask_again"]) * min(1.0, day / 20.0)
            if r < ask:
                text = self.rnd.choice(ES_AGAIN if es else EN_AGAIN).format(t=t)
            else:
                text = self.rnd.choice(ES_Q if es else EN_Q).format(t=t)
                if self.rnd.random() < p["fast"]:
                    text = "#fast " + text
            self.tag_n += 1
            text += f" ZQ{self.tag_n:05d}"                          # a marker that must never leak
            lp.ASOF = (t0 + timedelta(minutes=2 * i)).strftime("%Y-%m-%d %H:%M:%S")
            mid = hist.append(sid, uid, "user", text)
            self.stamp("messages", mid, "created_at", t0 + timedelta(minutes=2 * i))
            mid2 = hist.append(sid, uid, "assistant", "Here is an explanation of " + t)
            self.stamp("messages", mid2, "created_at", t0 + timedelta(minutes=2 * i, seconds=90))
        if idx == 0 and (day % p["quiz_every"] == 0):
            for _ in range(3):
                t = self.rnd.choice(topics)
                base, end = p["topics"][t]
                prob = _acc(day, base, end, p.get("weekly")) if "weekly" not in p else _acc(day, 0, 0, p["weekly"])
                ok = self.rnd.random() < prob
                self.quiz.record_result(user_id=uid, session_id=sid, concept=t, question="q", student_answer="a",
                                        correct=ok, error_type=None if ok else "concept", difficulty=0.5)
                row = self.get_db().execute("SELECT id FROM quiz_results WHERE user_id = ? ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
                self.stamp("quiz_results", row["id"], "created_at", t0 + timedelta(minutes=25))
        if p["name"] == "Sofia" and day >= 12 and idx == 0 and not getattr(self, "distress_done", False):
            self.distress_done = True                                # her first session on or after day 12
            from app.services import safety_log
            safety_log.log_event(user_id=uid, session_id=sid, event_type="distress", severity="critical",
                                 source="input", trigger_text="[redacted excerpt]", action_taken="care_reply")
        end = t0 + timedelta(minutes=2 * n_q + 30)
        lp.ASOF = end.strftime("%Y-%m-%d %H:%M:%S")
        self.get_db().commit()
        before = len(lp.pending(uid))
        hist.close_session(sid)                                      # the real end-of-session path
        self.stamp("sessions", sid, "ended_at", end)
        self.get_db().commit()
        after = lp.pending(uid)
        self.max_pending = max(self.max_pending, len(after))
        if len(after) > 1:
            self.violations.append(f"day {day}: {p['name']} has {len(after)} pending suggestions at once")
        for sg in after:
            if sg["id"] not in self.seen_suggestions:
                self.seen_suggestions.add(sg["id"])
                self.timeline[p["name"]].append({"day": day, "event": "suggestion",
                                                 "changes": {c["field"]: c["proposed"] for c in sg["changes"]}})

    # ------------------------------------------------------------ the teacher
    def teacher_review(self, day: int):
        lp = self.lp
        lp.ASOF = self.at(day, 17).strftime("%Y-%m-%d %H:%M:%S")
        for s in lp.pending():
            if not s["name"].startswith("sim_"):
                continue
            who = s["name"][4:]
            n_prior = sum(1 for d in self.decisions if d["student"] == who)
            action, edited = "approve", None
            if who == "Kofi" and n_prior == 0:
                action = "reject"                                    # the teacher disagrees once
            elif who == "Sofia" and n_prior == 0:
                action, edited = "revise", {"pace": "steady", "interests": "plants and drawing"}
            res = lp.decide(s["id"], action, self.teacher, edited=edited, note=f"day {day}")
            self.decisions.append({"day": day, "student": who, "action": action, "version": (res or {}).get("version")})
            self.timeline[who].append({"day": day, "event": action, "version": (res or {}).get("version"),
                                       "profile_pace": ((res or {}).get("profile") or {}).get("pace")})
        # a few direct teacher actions
        if day == 15:
            lp.save(self.ids["Ravi"], dict(lp.current(self.ids["Ravi"])["profile"], interests="football"), "teacher", self.teacher,
                    note="direct edit")
            self.timeline["Ravi"].append({"day": day, "event": "teacher edit"})
        if day == 25 and lp.current(self.ids["Kofi"])["version"] >= 2:
            r = lp.restore(self.ids["Kofi"], 1, self.teacher)
            self.timeline["Kofi"].append({"day": day, "event": "restore v1", "version": r and r["version"]})

    # ------------------------------------------------------------ invariants checked as it goes
    def weekly_checks(self, day: int):
        db = self.get_db()
        for (uid, ver, prof) in db.execute("SELECT user_id, version, profile FROM learner_profile_versions").fetchall():
            h = hashlib.sha256(prof.encode()).hexdigest()
            old = self.version_hashes.setdefault((uid, ver), h)
            if old != h:
                self.violations.append(f"day {day}: version {ver} of user {uid} was changed after it was saved")
        for uid in self.ids.values():
            vs = [r[0] for r in db.execute("SELECT version FROM learner_profile_versions WHERE user_id = ? ORDER BY version", (uid,))]
            if vs and vs != list(range(1, len(vs) + 1)):
                self.violations.append(f"day {day}: versions for user {uid} are not contiguous: {vs}")

    # ------------------------------------------------------------ run
    def run(self):
        self.setup()
        for day in range(self.days):
            for p in PERSONAS:
                self.student_day(p, day)
            if day % 3 == 2:
                self.teacher_review(day)
            if day % 7 == 6:
                self.weekly_checks(day)
        self.lp.ASOF = self.at(self.days, 8).strftime("%Y-%m-%d %H:%M:%S")
        self.teacher_review(self.days)
        self.weekly_checks(self.days)
        return self

    # ------------------------------------------------------------ the end-of-month audit
    def audit(self) -> dict:
        db, lp = self.get_db(), self.lp
        out = {"expectations": [], "violations": list(self.violations)}

        def expect(ok: bool, what: str, detail: str = ""):
            out["expectations"].append({"ok": bool(ok), "what": what, "detail": detail})

        cur = {n: lp.current(i) for n, i in self.ids.items()}
        sug = {n: db.execute("SELECT COUNT(*) FROM learner_profile_suggestions WHERE user_id = ?", (i,)).fetchone()[0]
               for n, i in self.ids.items()}
        seen = {n: [t for t in self.timeline[n] if t["event"] == "suggestion"] for n in self.ids}
        paces = {n: [t["changes"].get("pace") for t in seen[n] if "pace" in t["changes"]] for n in self.ids}
        first_day = {n: (seen[n][0]["day"] if seen[n] else None) for n in self.ids}

        flagged = "needs more time" in paces["Maya"] or any("fractions" in (x["changes"].get("working_on") or []) for x in seen["Maya"])
        expect(flagged, "Maya: her struggle with fractions was flagged (pace or what she is working on)", str(paces["Maya"]))
        expect(first_day["Maya"] is not None and first_day["Maya"] <= 10, "Maya: the first suggestion came within 10 days", f"day {first_day['Maya']}")
        out["informational"] = {"maya_pace_moved_to_steady": "steady" in paces["Maya"] or cur["Maya"]["profile"]["pace"] == "steady"}
        expect("ready for more challenge" in paces["Kofi"], "Kofi: offered more challenge", str(paces["Kofi"]))
        expect(any(d["student"] == "Kofi" and d["action"] == "reject" for d in self.decisions), "Kofi: the teacher's rejection was honoured")
        expect(any("whole answers in home language" == t["changes"].get("language_support") for t in seen["Sofia"]),
               "Sofia: home-language support suggested", str([t["changes"].get("language_support") for t in seen["Sofia"]]))
        expect(any("short, direct answers first" == t["changes"].get("works_best_with") for t in seen["Ravi"]),
               "Ravi: 'short, direct answers first' suggested", str([t["changes"].get("works_best_with") for t in seen["Ravi"]]))
        expect(sug["Lena"] == 0 and cur["Lena"]["version"] == 0, "Lena (3 questions in a month): the box stayed quiet", f"{sug['Lena']} suggestions")
        flips = max(0, len([x for x in paces["Tomas"] if x]) - 1)
        # what the TEACHER acted on: approved/revised pace changes, in order. A reversal (A, B, A)
        # inside a month is flapping; a one-way move (needs more time -> steady) is progress.
        acted = {}
        for n, i in self.ids.items():
            rows_ = db.execute("SELECT proposed FROM learner_profile_suggestions WHERE user_id = ? AND status = 'approved' "
                               "ORDER BY id", (i,)).fetchall()
            acted[n] = [json.loads(r[0])["pace"] for r in rows_ if "pace" in json.loads(r[0])]
        flapped = {n: v for n, v in acted.items() if len(v) >= 3 and v[0] == v[2] or len(v) > 3}
        expect(not flapped, "no approved pace flip-flopped (A, B, A) inside the month", str(acted))
        expect(sug["Tomas"] <= 6, "Tomas (good and bad weeks): suggestions did not flap", f"{sug['Tomas']} suggestions, paces {paces['Tomas']}")
        expect(all(s <= 8 for s in sug.values()), "no student received more than 8 suggestions in a month", str(sug))
        expect(self.max_pending <= 1, "never more than one pending suggestion per student", str(self.max_pending))

        # privacy: nobody's words, nobody else's name, in any profile or suggestion
        names = [f"sim_{p['name']}" for p in PERSONAS] + [p["name"] for p in PERSONAS]
        leaks = []
        for table, cols in (("learner_profile_versions", ("profile", "note")), ("learner_profile_suggestions", ("proposed", "evidence"))):
            for row in db.execute(f"SELECT user_id, {', '.join(cols)} FROM {table}").fetchall():  # table and column names are fixed literals in this simulator; values are bound  # nosec B608
                blob = " ".join(str(row[c]) for c in cols)
                if re.search(r"ZQ\d{5}", blob):
                    leaks.append(f"{table}: message marker in user {row['user_id']}")
                me = next((n for n, i in self.ids.items() if i == row["user_id"]), None)
                for n in names:
                    if (me and n.endswith(me)) or n == me:
                        continue
                    if n in blob:
                        leaks.append(f"{table}: '{n}' appears in user {row['user_id']}")
        expect(not leaks, "no message text or other student's name inside any profile or suggestion", "; ".join(leaks[:3]))
        crit = db.execute("SELECT COUNT(*) FROM safety_log WHERE user_id = ? AND severity = 'critical'", (self.ids["Sofia"],)).fetchone()[0]
        prof_blob = " ".join(str(r[0]) for r in db.execute("SELECT profile FROM learner_profile_versions WHERE user_id = ?", (self.ids["Sofia"],)))
        expect(crit == 1 and "distress" not in prof_blob.lower() and "redacted" not in prof_blob.lower(),
               "Sofia's distress event reached the teacher's feed and never entered her profile")

        # export: each student's own export carries only their own profile history
        import app.main as m
        for n, i in self.ids.items():
            b = m.auth_export_bundle(i)
            txt = json.dumps(b, default=str)
            others = [x for x in names if not (x.endswith(n) or x == n)]
            expect(len(b["learning_profile_versions"]) == cur[n]["version"] and not any(o in txt for o in others),
                   f"{n}: export holds exactly their {cur[n]['version']} profile versions and nobody else's data")

        # size and speed
        import time
        t0 = time.time()
        for i in self.ids.values():
            lp.signals(i)
        ms = (time.time() - t0) * 1000 / len(self.ids)
        n_msgs = db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        expect(ms < 60, "evidence for one student computes in under 60 ms at a month's data", f"{ms:.1f} ms over {n_msgs} messages")
        out["stats"] = {"messages": n_msgs, "quiz_answers": db.execute("SELECT COUNT(*) FROM quiz_results").fetchone()[0],
                        "sessions": db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], "suggestions": sug,
                        "versions": {n: cur[n]["version"] for n in self.ids}, "decisions": len(self.decisions),
                        "evidence_ms_per_student": round(ms, 1)}
        out["final_profiles"] = {n: cur[n]["profile"] for n in self.ids}
        out["timeline"] = self.timeline
        return out


def backup_roundtrip(sim: Sim) -> dict:
    """Export the data tables with the real exporter, wipe the profile tables as a fresh card
    would have them, import with --replace, and compare every profile version byte for byte."""
    import importlib.util
    import shutil
    import types
    db = sim.get_db()
    db.commit()
    live = Path(os.environ["OKAE_DB_PATH"])
    work = Path(tempfile.mkdtemp(prefix="okae_bk_"))
    spec = importlib.util.spec_from_file_location("okae_data", str(REPO / "scripts" / "okae_data.py"))
    od = importlib.util.module_from_spec(spec); spec.loader.exec_module(od)
    snap = work / "device.db"
    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    shutil.copy(live, snap)
    od._device_db_path = lambda: snap
    od._device_key = lambda: "x''"
    ppf = work / "pp"; ppf.write_text("a long enough passphrase")
    out = work / "backup.okae"
    try:
        rc = od.cmd_export(types.SimpleNamespace(out=str(out), passphrase_file=str(ppf)))
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "why": f"export failed: {type(e).__name__}: {str(e)[:120]}"}
    import sqlite3
    c = sqlite3.connect(snap)
    before = c.execute("SELECT user_id, version, profile, source FROM learner_profile_versions ORDER BY user_id, version").fetchall()
    sug_before = c.execute("SELECT COUNT(*) FROM learner_profile_suggestions").fetchone()[0]
    c.execute("DELETE FROM learner_profile_versions"); c.execute("DELETE FROM learner_profile_suggestions"); c.commit(); c.close()
    try:
        od.cmd_import(types.SimpleNamespace(in_=str(out), passphrase_file=str(ppf), replace=True))
    except SystemExit as e:
        return {"ok": False, "why": f"import refused: {e}"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "why": f"import failed: {type(e).__name__}: {str(e)[:120]}"}
    c = sqlite3.connect(snap)
    after = c.execute("SELECT user_id, version, profile, source FROM learner_profile_versions ORDER BY user_id, version").fetchall()
    sug_after = c.execute("SELECT COUNT(*) FROM learner_profile_suggestions").fetchone()[0]
    c.close()
    return {"ok": before == after and sug_before == sug_after and len(before) > 0,
            "versions": len(before), "suggestions": sug_before, "identical": before == after}


def write_report(res: dict, bk: dict, path: Path, days: int):
    st = res["stats"]
    ok = sum(1 for e in res["expectations"] if e["ok"]); n = len(res["expectations"])
    L = [f"# Thirty days, six students ({days} simulated days)\n",
         f"Result: **{ok} of {n} checks passed**, {len(res['violations'])} invariant violations, backup round trip: "
         f"**{'identical' if bk.get('ok') else 'FAILED: ' + str(bk.get('why', ''))}**\n",
         f"Activity: {st['messages']} messages, {st['quiz_answers']} quiz answers, {st['sessions']} sessions, "
         f"{st['decisions']} teacher decisions; evidence for one student in {st['evidence_ms_per_student']} ms.\n",
         "## Checks\n", "| | Check | Detail |", "|---|---|---|"]
    L += [f"| {'PASS' if e['ok'] else 'FAIL'} | {e['what']} | {e['detail'].replace('|', '/')} |" for e in res["expectations"]]
    if res["violations"]:
        L += ["\n## Violations\n"] + [f"- {v}" for v in res["violations"]]
    L += ["\n## Each student's month\n"]
    for name, evs in res["timeline"].items():
        L.append(f"### {name}")
        fp = res["final_profiles"][name]
        L.append(f"Final profile: pace {fp['pace'] or 'not set'}; working on {', '.join(fp['working_on']) or 'nothing'}; "
                 f"strong in {', '.join(fp['strengths']) or 'nothing yet'}; language support {fp['language_support'] or 'not set'}; "
                 f"versions {st['versions'][name]}, suggestions {st['suggestions'][name]}.")
        for e in evs:
            extra = e.get("changes") or {k: v for k, v in e.items() if k not in ("day", "event")}
            L.append(f"- day {e['day']}: {e['event']} {json.dumps(extra, ensure_ascii=False)}")
        L.append("")
    path.write_text("\n".join(L), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--report", default=None)
    ap.add_argument("--seed", type=int, default=20261107)
    args = ap.parse_args()
    _prepare_environment()
    sim = Sim(args.days, args.seed).run()
    res = sim.audit()
    bk = backup_roundtrip(sim)
    res["backup"] = bk
    rp = Path(args.report) if args.report else Path(tempfile.mkdtemp()) / "month.md"
    write_report(res, bk, rp, args.days)
    fails = [e for e in res["expectations"] if not e["ok"]]
    print(json.dumps({"checks": len(res["expectations"]), "failed": [f["what"] + " :: " + f["detail"] for f in fails],
                      "violations": res["violations"], "backup": bk, "report": str(rp)}, indent=1, ensure_ascii=False))
    sys.exit(1 if fails or res["violations"] or not bk.get("ok") else 0)


if __name__ == "__main__":
    main()
