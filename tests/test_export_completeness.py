"""A student's own data export (GDPR Art. 15 / DPDP s.11) covers every table that holds data
about them, or the table is listed here with the reason it is not exported. A new table with a
user column fails this test until someone decides."""
import json

from app.models.database import get_db

EXPORT_KEYS = {"messages": "messages", "quiz_results": "quiz_results", "vocab": "vocab",
               "mastery_map": "mastery_map", "mock_exam_attempts": "mock_exam_attempts", "projects": "projects",
               "student_insights": "insights", "sessions": "sessions", "scheduled_reviews": "scheduled_reviews",
               "learner_profile_versions": "learning_profile_versions",
               "learner_profile_suggestions": "learning_profile_suggestions"}
NOT_EXPORTED = {
    "safety_log": "teacher-only safety record; names the disclosure category (documented policy)",
    "teacher_notes": "the teacher's private notes, kept on the teacher's side like the safety record",
    "teacher_assignments": "roster mapping of teacher to student, not data about learning",
    "admin_audit": "operational audit log of staff actions",
    "export_audit": "operational audit log of exports",
    "deletion_audit": "operational audit log of deletion requests",
}
USER_COLS = ("user_id", "student_id", "target_user_id", "actor_id")


def test_every_user_table_is_exported_or_excused(app_ctx):
    db = get_db()
    tables = [t for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    with_users = {t for t in tables if {r[1] for r in db.execute(f"PRAGMA table_info({t})")} & set(USER_COLS)}
    undecided = with_users - set(EXPORT_KEYS) - set(NOT_EXPORTED)
    assert not undecided, f"tables holding student data with no export decision: {sorted(undecided)}"


def test_export_carries_the_learning_profile(client, app_ctx):
    from app.services import learner_profile as lp
    db = get_db()
    db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, created_at) VALUES ('exp_student', 'x', 'student', datetime('now'))")
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name='exp_student'").fetchone()[0]
    lp.save(uid, {"pace": "steady", "interests": "space"}, "teacher")
    with client.session_transaction() as s:
        s["user_id"] = uid
    bundle = json.loads(client.get("/api/me/export.json").get_data(as_text=True))
    for key in EXPORT_KEYS.values():
        assert key in bundle, key
    assert bundle["learning_profile_versions"][0]["version"] == 1
    assert "space" in bundle["learning_profile_versions"][0]["profile"]
