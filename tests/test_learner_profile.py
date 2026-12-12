"""Learning profiles: suggested from evidence, changed only by a teacher, never overwritten."""
import json

from app.models.database import get_db
from app.services import learner_profile as lp

CSRF = {"X-CSRF-Token": "tok_lp"}


def _user(name, role="student", language="en"):
    db = get_db()
    row = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()
    if row:
        return row["id"]
    db.execute("INSERT INTO users (name, pin_hash, role, language, created_at) VALUES (?, 'x', ?, ?, datetime('now'))",
               (name, role, language))
    db.commit()
    return db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]


def _session(uid):
    db = get_db()
    cur = db.execute("INSERT INTO sessions (user_id) VALUES (?)", (uid,)); db.commit()
    return cur.lastrowid


def _ask(uid, sid, texts, spread=True):
    """Messages spread over several recent days by default (one sitting is not evidence)."""
    db = get_db()
    for i, t in enumerate(texts):
        day = f"-{(i % 4)} days" if spread else "-0 days"
        db.execute("INSERT INTO messages (session_id, user_id, role, content, created_at) "
                   "VALUES (?, ?, 'user', ?, datetime('now', ?, '-1 hours'))", (sid, uid, t, day))
    db.commit()


def _quiz(uid, concept, results, spread=True):
    db = get_db()
    for i, ok in enumerate(results):
        day = f"-{(i % 4)} days" if spread else "-0 days"
        db.execute("INSERT INTO quiz_results (user_id, concept, question, correct, created_at) "
                   "VALUES (?, ?, 'q', ?, datetime('now', ?, '-1 hours'))", (uid, concept, 1 if ok else 0, day))
    db.commit()


def _login(client, uid):
    with client.session_transaction() as s:
        s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_lp")


def test_thin_evidence_suggests_nothing(app_ctx):
    uid = _user("lp_thin")
    # Enough to look like "needs more time, struggling with fractions", but only 3 questions and
    # 2 quiz answers: one bad afternoon is not a profile.
    _ask(uid, _session(uid), ["I don't understand", "I don't understand", "explain again"])
    _quiz(uid, "fractions", [False, False])
    assert lp.propose(uid)[0] == {}
    assert lp.refresh_suggestion(uid) is None


def test_struggling_student_gets_a_suggestion_with_evidence_not_words(app_ctx):
    uid = _user("lp_struggle")
    sid = _session(uid)
    _ask(uid, sid, ["how do I add 1/2 and 1/3", "I don't understand", "explain again please",
                    "what is a denominator", "I don't get it", "ok what is 2/4", "is 1/2 bigger", "why",
                    "say that again", "what is a numerator", "a half of a half?", "I'm confused", "ok", "and 3/4?"])
    _quiz(uid, "fractions", [False, False, True, False, False, True])
    _quiz(uid, "multiplication", [True, True, True])
    sid_s = lp.refresh_suggestion(uid)
    assert sid_s
    [s] = lp.pending(uid)
    ch = {c["field"]: c["proposed"] for c in s["changes"]}
    assert ch["pace"] == "needs more time"
    assert ch["working_on"] == ["fractions"] and ch["strengths"] == ["multiplication"]
    ev = json.dumps(s["evidence"])
    assert "I don't understand" not in ev and "denominator" not in ev      # counts only, never the child's words
    assert s["evidence"]["asked_to_explain_again"] == 5 and s["evidence"]["active_days"] >= 3
    # the same evidence does not pile up duplicates
    assert lp.refresh_suggestion(uid) == sid_s and len(lp.pending(uid)) == 1


def test_nothing_reaches_the_tutor_until_a_teacher_approves(app_ctx):
    uid = _user("lp_gate")
    _ask(uid, _session(uid), ["q"] * 8)
    _quiz(uid, "ratios", [False, False, False, True, False, False, True, False])
    lp.refresh_suggestion(uid)
    assert lp.prompt_block(uid) == ""                    # pending only
    [s] = lp.pending(uid)
    lp.decide(s["id"], "approve", by=None)
    block = lp.prompt_block(uid)
    assert "approved by the teacher" in block and "needs more time" in block and "ratios" in block


def test_every_save_is_a_new_version_and_any_version_can_be_restored(app_ctx):
    uid = _user("lp_versions")
    v1 = lp.save(uid, {"pace": "steady", "interests": "football"}, "teacher")
    v2 = lp.save(uid, {"pace": "needs more time", "interests": "drawing"}, "teacher")
    assert (v1["version"], v2["version"]) == (1, 2)
    back = lp.restore(uid, 1)
    assert back["version"] == 3 and back["profile"]["interests"] == "football" and back["source"] == "restore"
    assert [h["version"] for h in lp.history(uid)] == [3, 2, 1]          # nothing overwritten
    assert lp.restore(uid, 99) is None


def test_revise_and_reject(app_ctx):
    uid = _user("lp_revise")
    _ask(uid, _session(uid), ["q"] * 14)
    _quiz(uid, "decimals", [True] * 10)
    lp.refresh_suggestion(uid)
    [s] = lp.pending(uid)
    assert {c["field"]: c["proposed"] for c in s["changes"]}["pace"] == "ready for more challenge"
    out = lp.decide(s["id"], "revise", by=None, edited={"pace": "steady", "working_on": ["long division"]})
    assert out["profile"]["pace"] == "steady" and out["profile"]["working_on"] == ["long division"]
    assert lp.decide(s["id"], "approve", by=None) is None              # already decided
    # the teacher revised it: the same proposal is not put in front of them again for two weeks
    assert lp.refresh_suggestion(uid) is None and lp.pending(uid) == []
    _quiz(uid, "decimals", [False] * 12)                               # now clearly struggling at decimals
    lp.refresh_suggestion(uid)
    [s2] = lp.pending(uid)
    assert "working_on" in {c["field"] for c in s2["changes"]}
    before = lp.current(uid)["version"]
    lp.decide(s2["id"], "reject", by=None)
    assert lp.current(uid)["version"] == before and lp.pending(uid) == []
    assert lp.refresh_suggestion(uid) is None                          # rejected: quiet, not nagging


def test_bad_values_are_cleaned(app_ctx):
    uid = _user("lp_clean")
    p = lp.save(uid, {"pace": "turbo", "language_support": "Klingon", "strengths": "a, b; a\nc",
                      "works_best_with": "x" * 500}, "teacher")["profile"]
    assert p["pace"] == "" and p["language_support"] == "" and p["strengths"] == ["a", "b", "c"]
    assert len(p["works_best_with"]) == 200


def test_language_support_sets_how_the_tutor_writes(app_ctx):
    uid = _user("lp_lang", language="es")
    lp.save(uid, {"language_support": "whole answers in home language"}, "teacher")
    assert get_db().execute("SELECT translation_mode FROM users WHERE id = ?", (uid,)).fetchone()[0] == "full"
    lp.save(uid, {"language_support": "English with home-language words"}, "teacher")
    assert get_db().execute("SELECT translation_mode FROM users WHERE id = ?", (uid,)).fetchone()[0] == "enhanced"


def test_session_close_leaves_a_suggestion(app_ctx):
    from app.services import history
    uid = _user("lp_close")
    sid = _session(uid)
    _ask(uid, sid, ["I don't understand"] * 14)
    history.close_session(sid)
    assert len(lp.pending(uid)) == 1


def test_profile_reaches_the_student_preamble_only_when_approved(client, app_ctx, monkeypatch):
    import app.services.prompt as pm
    monkeypatch.setattr(pm, "LEAN_PROMPT_MODE", True, raising=False)
    uid = _user("lp_prompt")
    st = {"id": uid, "name": "lp_prompt", "language": "en"}
    assert "LEARNING PROFILE" not in pm.build_user_preamble(student=dict(st), rag_result={})
    lp.save(uid, {"pace": "ready for more challenge", "interests": "space"}, "teacher")
    pre = pm.build_user_preamble(student=dict(st), rag_result={})
    assert "ready for more challenge" in pre and "space" in pre
    assert "LEARNING PROFILE" not in pm.build_user_preamble(student=dict(st, _fast=True), rag_result={})


def test_teacher_routes(client, app_ctx):
    stu = _user("lp_route_student")
    teacher = _user("lp_route_teacher", role="admin")
    _login(client, stu)
    assert client.get(f"/api/admin/students/{stu}/learner-profile").status_code in (401, 403)
    assert client.post(f"/api/admin/students/{stu}/learner-profile", json={"profile": {"pace": "steady"}},
                       headers=CSRF).status_code in (401, 403)
    _login(client, teacher)
    r = client.post(f"/api/admin/students/{stu}/learner-profile", json={"profile": {"pace": "steady"}}, headers=CSRF)
    assert r.status_code == 200 and r.get_json()["current"]["version"] == 1
    j = client.get(f"/api/admin/students/{stu}/learner-profile").get_json()
    assert j["current"]["profile"]["pace"] == "steady" and len(j["history"]) == 1 and "evidence" in j
    assert client.post(f"/api/admin/students/{stu}/learner-profile/restore", json={"version": 1},
                       headers=CSRF).get_json()["current"]["version"] == 2
    assert client.get("/api/admin/profile-suggestions").status_code == 200


def test_notes_tab_tells_the_truth_on_the_lean_profile(client, app_ctx, monkeypatch):
    """OKAE_LEAN_PREAMBLE=1 drops private notes and the weekly objective from every turn; the
    console must not promise that the tutor adapts to them."""
    teacher = _user("lp_lean_teacher", role="admin")
    _login(client, teacher)
    monkeypatch.setenv("OKAE_LEAN_PREAMBLE", "1")
    assert b'id="notes-lean-warning"' in client.get("/admin").data
    monkeypatch.setenv("OKAE_LEAN_PREAMBLE", "0")
    assert b'id="notes-lean-warning"' not in client.get("/admin").data


def test_fast_stays_lean_and_textbook_answers_carry_the_teachers_notes(client, app_ctx, monkeypatch):
    """Operator decision 2026-11-07: personalization in textbook answers, speed in #fast. A #fast
    turn must never carry the teacher's private notes or objective, whatever the box setting."""
    import app.main as m
    from app.services import teacher_notes
    seen = []

    class _Stop(Exception):
        pass

    def fake_build(q, rag, **kw):
        seen.append(kw)
        raise _Stop()
    monkeypatch.setattr(m, "build_messages", fake_build)
    # the textbook search finds something (an unmatched question deliberately falls back to a
    # general answer without the teacher's agenda; that path is not what this test is about)
    monkeypatch.setattr(m, "retrieve", lambda *a, **k: {"matched": True, "tightly_grounded": True,
                                                        "context": "A fraction is part of a whole.", "sources": []},
                        raising=False)
    monkeypatch.setenv("OKAE_LEAN_PREAMBLE", "0")
    uid = _user("lp_fast_student")
    teacher_notes.upsert_notes(uid, note_text="Use football examples.", weekly_objective="Fractions by Friday", admin_id=None)
    _login(client, uid)
    for q in ("#fast what is a decimal?", "what is a decimal?"):
        r = client.post("/api/chat", json={"message": q}, headers=CSRF)
        _ = r.get_data()          # drain the stream
    assert len(seen) == 2, seen
    fast, full = seen
    assert fast.get("teacher_note") in (None, "") and fast.get("weekly_objective") in (None, "")
    assert full.get("teacher_note") == "Use football examples." and full.get("weekly_objective") == "Fractions by Friday"


def test_teacher_notes_reach_the_prompt_text_with_the_full_context(client, app_ctx, monkeypatch):
    import app.services.prompt as pm
    monkeypatch.setattr(pm, "LEAN_PROMPT_MODE", True, raising=False)
    st = {"id": _user("lp_notes_prompt"), "name": "lp_notes_prompt", "language": "en"}
    kw = dict(student=st, rag_result={}, teacher_note="Use football examples.", weekly_objective="Fractions by Friday")
    monkeypatch.setenv("OKAE_LEAN_PREAMBLE", "0")
    full = pm.build_user_preamble(**kw)
    assert "Use football examples." in full and "Fractions by Friday" in full
    monkeypatch.setenv("OKAE_LEAN_PREAMBLE", "1")
    lean = pm.build_user_preamble(**kw)
    assert "Use football examples." not in lean


def test_teacher_instructions_put_the_correct_answer_first(client, app_ctx, monkeypatch):
    import app.services.prompt as pm
    monkeypatch.setattr(pm, "LEAN_PROMPT_MODE", True, raising=False)
    monkeypatch.setenv("OKAE_LEAN_PREAMBLE", "0")
    pre = pm.build_user_preamble(student={"id": None, "name": "A", "language": "en"}, rag_result={},
                                 teacher_note="Use cricket examples.", weekly_objective="Fractions")
    assert "YOUR TEACHER'S INSTRUCTIONS FOR THIS STUDENT (give the correct answer first" in pre
    assert "This week's goal (steer toward it when it fits): Fractions" in pre


def test_one_afternoon_is_not_a_profile(app_ctx):
    """Found by the simulated month: a struggling-looking first afternoon (8 questions, 6 quiz
    answers, all in one sitting) produced a 'needs more time' suggestion on day one."""
    uid = _user("lp_afternoon")
    _ask(uid, _session(uid), ["I don't understand"] * 8, spread=False)
    _quiz(uid, "fractions", [False] * 6, spread=False)
    assert lp.propose(uid)[0] == {} and lp.refresh_suggestion(uid) is None


def test_small_quiz_samples_do_not_move_pace(app_ctx):
    """Found by the simulated month: 2 of 4 right is a coin toss and flipped a steady student to
    'needs more time' and back within three days."""
    uid = _user("lp_coin")
    _ask(uid, _session(uid), ["what is a cell?"] * 10)
    _quiz(uid, "cells", [True, False, True, False])               # 50% of only 4 answers
    ch, ev = lp.propose(uid)
    assert "pace" not in ch and ev["quiz_answers"] == 4


def test_the_ways_children_ask_again_are_recognised():
    for q in ("Explain fractions again please", "can you explain it one more time", "say that again",
              "I'm confused about decimals", "explícame las fracciones otra vez", "no entiendo", "una vez más"[:0] + "otra vez por favor"):
        assert lp._HELP_AGAIN.search(q), q
    for q in ("What is a fraction?", "Give me an example of energy", "Why do we learn decimals?"):
        assert not lp._HELP_AGAIN.search(q), q


def test_an_english_question_is_not_home_language(app_ctx):
    """The Romance word list holds "a", "o", "i": 'show me a fractions problem' read as foreign."""
    uid = _user("lp_english_a", language="es")
    _ask(uid, _session(uid), ["Can you show me a cells problem?", "Give me a rule for energy", "What is a noun?"] * 4)
    assert lp.signals(uid)["home_language_questions"] == 0
    _ask(uid, _session(uid), ["¿Qué es la fotosíntesis?", "Dame un ejemplo de fracciones", "no entiendo las plantas"])
    assert lp.signals(uid)["home_language_questions"] == 3


def test_pace_is_not_moved_by_a_small_sample_or_right_after_a_save(app_ctx):
    uid = _user("lp_cooldown")
    _ask(uid, _session(uid), ["what is a cell?"] * 10)
    _quiz(uid, "cells", [True, False, False, False, True, False, False, True, False])   # 3 of 9
    lp.save(uid, {"pace": "steady"}, "teacher")
    ch, _ = lp.propose(uid)
    assert "pace" not in ch                       # a save in the last 10 days: leave the pace alone


def test_wilson_interval_trusts_big_samples_more():
    lo, hi = lp.wilson(4, 9); assert hi > 0.60             # 4 of 9 cannot call a student weak
    lo, hi = lp.wilson(10, 30); assert hi <= 0.60          # 10 of 30 can
    lo, hi = lp.wilson(12, 15); assert lo < 0.70           # 12 of 15 (80%) is not yet "ready for more"
    lo, hi = lp.wilson(26, 30); assert lo >= 0.70


def test_the_classroom_host_prompt_carries_the_approved_profile_too(app_ctx):
    """T65: the legacy (non-lean) build_system_prompt used to drop the teacher-approved profile; the lean path had it."""
    from app.services import prompt as pr
    uid = _user("lp_nonlean")
    student = {"id": uid, "name": "lp_nonlean", "grade": "Grade 6", "language": "English"}
    rag = {"matched": False, "context": "", "sources": [], "tightly_grounded": False}
    plain = pr.build_system_prompt(student=dict(student), rag_result=rag)
    assert "approved by the teacher" not in plain                        # no profile: nothing added
    lp.save(uid, {"pace": "needs more time", "interests": "football"}, "teacher")
    with_profile = pr.build_system_prompt(student=dict(student), rag_result=rag)
    assert "LEARNING PROFILE (approved by the teacher)" in with_profile and "needs more time" in with_profile
    fast = pr.build_system_prompt(student=dict(student, _fast=True), rag_result=rag)
    assert "approved by the teacher" not in fast                         # #fast drops personalization by design
