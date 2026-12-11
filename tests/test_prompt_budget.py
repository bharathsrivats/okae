"""The prompt always fits the model's window, with the answer's room, and the safety rules,
accommodations and the question are never what gets cut."""
import pytest

import app.services.prompt as pm

STU = {"id": None, "name": "Aanya Mehta", "grade": "Grade 6", "language": "en", "geo_country": "India",
       "geo_region": "Maharashtra", "about_me": "I like cricket and drawing. " * 10, "learning_style": "real-life-examples",
       "iep_accommodations": "Read every question aloud. Use short sentences. Allow extra time. " * 9}
CHUNK = ("The process of photosynthesis converts light energy into chemical energy in plants. " * 6)[:350]
RAG = {"matched": True, "tightly_grounded": True,
       "context": "\n---\n".join(f"[Source: Book, p.{i}]\n{CHUNK}" for i in range(4)), "sources": [{"source": "B", "page": i} for i in range(4)]}
HIST = [{"role": "user", "content": "Can you explain how leaves use light? " * 15},
        {"role": "assistant", "content": "Leaves contain chlorophyll which absorbs light. " * 15}]
FULL = dict(teacher_note="Keep paragraphs short; she reads slowly. Use cricket examples. " * 16, weekly_objective="Chapter 4: photosynthesis and respiration by Friday. " * 4,
            active_lesson_plan="Today: 1) recap the equation 2) three questions 3) exit ticket. " * 30,
            last_session_bridge="Last time we covered the parts of a leaf and stomata. " * 11,
            insight_text="- prefers examples\n- confuses respiration with photosynthesis\n" * 12, mastery_text="photosynthesis: learning; respiration: struggling\n" * 8)
Q = "I am confused about how plants make glucose from sunlight and water, can you explain each step? " * 5


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setattr(pm, "LEAN_PROMPT_MODE", True, raising=False)
    monkeypatch.setenv("OKAE_LEAN_PREAMBLE", "0")
    import app.config as cfg
    monkeypatch.setattr(cfg, "OLLAMA_NUM_CTX", 4096, raising=False)
    monkeypatch.setattr(cfg, "RAG_NUM_PREDICT", 320, raising=False)
    monkeypatch.setattr(cfg, "GENERATION_NUM_PREDICT", 120, raising=False)


def test_everything_at_its_maximum_still_fits(client, app_ctx):
    untrimmed = pm._build_messages_once(Q, RAG, student=dict(STU), history=HIST, comprehension_check=True, **FULL)
    assert pm.estimate_tokens(untrimmed) > pm.prompt_budget_tokens()           # the case is real
    msgs = pm.build_messages(Q, RAG, student=dict(STU), history=HIST, comprehension_check=True, **FULL)
    assert pm.estimate_tokens(msgs) <= pm.prompt_budget_tokens()
    assert msgs[0]["content"] == pm.build_universal_system_prompt()            # safety rules intact
    last = msgs[-1]["content"]
    assert "Read every question aloud" in last                                   # accommodations kept
    assert last.rstrip().endswith(Q.strip())                                     # the question is whole


def test_an_ordinary_turn_is_untouched(client, app_ctx):
    kw = dict(student=dict(STU, about_me="", iep_accommodations=""), history=None, teacher_note="Use cricket examples.")
    assert pm.build_messages("What is photosynthesis?", RAG, **kw) == pm._build_messages_once("What is photosynthesis?", RAG, **kw)


def test_least_important_context_goes_first(client, app_ctx):
    msgs = pm.build_messages(Q, RAG, student=dict(STU), history=HIST, comprehension_check=True, **FULL)
    body = "\n".join(m["content"] for m in msgs)
    assert "confuses respiration with photosynthesis" not in body                 # insights went before notes
    assert "Keep paragraphs short" in body                                        # the teacher's note survives (shortened at most)


def test_a_long_class_brief_is_trimmed_too(client, app_ctx, monkeypatch):
    """Found 2026-11-07: a saved class brief rides in every prompt and the guard had no step for
    it, so a fully filled turn stayed over budget after every other trim."""
    from app.services import class_profile
    monkeypatch.setattr(class_profile, "brief_for_prompt",
                        lambda short=False: ("Our class is in a rural school; most families farm maize and beans. " * (3 if short else 22)))
    msgs = pm.build_messages(Q, RAG, student=dict(STU), history=HIST, comprehension_check=True, **FULL)
    assert pm.estimate_tokens(msgs) <= pm.prompt_budget_tokens()
    assert msgs[0]["content"] == pm.build_universal_system_prompt()
    assert "Read every question aloud" in msgs[-1]["content"] and msgs[-1]["content"].rstrip().endswith(Q.strip())
