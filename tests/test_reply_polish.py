"""An opening sentence that describes the student in the third person is removed; everything else is untouched."""
import pytest

from app.services.reply_polish import fix_name_opener

NAKATO = ("Nakato Achieng, learning from real-life examples like the tomato plant you see in Kampala's markets or your own "
          "backyard, would be fascinated by how plants grow. Let's break down the main parts of a plant and their functions:"
          "\n\n1. **Roots**: These anchor the plant and absorb water.")


def test_box2_hand_test_opener_about_nakato_is_dropped():
    # The exact reply from the box: it says "you see" inside the opener and is still about her.
    out = fix_name_opener(NAKATO, "Nakato Achieng")
    assert out.startswith("Let's break down the main parts of a plant")
    assert "**Roots**" in out


def test_lets_consider_emmas_question_is_dropped():
    text = "Let's consider Emma's question about gravity. Gravity is the pull between any two masses, and it gets weaker with distance."
    assert fix_name_opener(text, "Emma Williams").startswith("Gravity is the pull between any two masses")


def test_a_greeting_keeps_the_answer_and_loses_only_the_name():
    text = "Emma, gravity is the pull between any two masses. It gets weaker with distance, by the square of the distance."
    assert fix_name_opener(text, "Emma Williams") == (
        "Gravity is the pull between any two masses. It gets weaker with distance, by the square of the distance.")


@pytest.mark.parametrize("text", [
    "Great question, Emma! You can think of gravity as a pull between masses. It weakens with distance.",
    "Nakato, you will love this: roots, stems, leaves and flowers each have a job. Roots drink water from the soil.",
    "Gravity is the pull between any two masses. It weakens with distance, by the square of the distance.",
    "",
])
def test_second_person_or_no_name_is_untouched(text):
    assert fix_name_opener(text, "Emma Williams") == text
    assert fix_name_opener(text, "Nakato Achieng") == text


def test_box2_live_full_name_greeting_keeps_only_the_first_name():
    # Box 2, build 8cc5229, 2026-11-15, the exact opening of the reply.
    text = ("Nakato Achieng, learning about plants is like exploring a colorful market in Kampala! Just as you'd notice "
            "different stalls selling various goods (parts), let's break down the main components of a plant.")
    out = fix_name_opener(text, "Nakato Achieng")
    assert out.startswith("Nakato, learning about plants is like exploring") and out.endswith("components of a plant.")
    assert fix_name_opener("Hi Emma Williams, gravity pulls masses together. It weakens with distance squared, always.",
                           "Emma Williams").startswith("Hi Emma, gravity pulls")


def test_nothing_changes_when_the_rest_would_be_too_short():
    text = "Emma would enjoy this. Yes."
    assert fix_name_opener(text, "Emma Williams") == text


def test_no_name_or_switch_off(monkeypatch):
    text = "Let's consider Emma's question about gravity. Gravity is the pull between any two masses, everywhere."
    assert fix_name_opener(text, None) == text
    monkeypatch.setenv("OKAE_POLISH_NAME_OPENER", "0")
    assert fix_name_opener(text, "Emma") == text


def test_through_the_chat_route_the_student_sees_and_stores_the_fixed_reply(client, app_ctx, monkeypatch):
    import json

    import app.main as m
    from app.models.database import get_db
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    monkeypatch.setattr(m, "retrieve", lambda q, **k: {"matched": False, "tightly_grounded": False, "context": "", "sources": []},
                        raising=False)
    monkeypatch.setattr(m, "stream_chat", lambda *a, **k: iter([NAKATO[:60], NAKATO[60:]]))
    db = get_db()
    db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, created_at) VALUES ('Nakato Achieng', 'x', 'student', datetime('now'))")
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name = 'Nakato Achieng'").fetchone()["id"]
    with client.session_transaction() as s:
        s.clear(); s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_rp")
    r = client.post("/api/chat", json={"message": "What are the main parts of a plant and what does each do?"},
                    headers={"X-CSRF-Token": "tok_rp"})
    assert r.status_code == 200
    frames = [json.loads(ln[6:]) for ln in r.get_data(as_text=True).splitlines() if ln.startswith("data: ")]
    replaced = [f["text"] for f in frames if f.get("type") == "replace"]
    assert replaced and replaced[-1].startswith("Let's break down the main parts of a plant"), frames[-3:]
    stored = db.execute("SELECT content FROM messages WHERE user_id = ? AND role = 'assistant' ORDER BY id DESC LIMIT 1",
                        (uid,)).fetchone()["content"]
    assert stored.startswith("Let's break down") and "would be fascinated" not in stored
