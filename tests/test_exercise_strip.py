"""Printed textbook exercises are removed from retrieved passages before the model sees them.

Found by the product owner on Box 2 (2026-11-12): a student asked "how does gravity work?" and the tutor
answered "Let's consider Emma's question about Earth's weight if it had ... one-third of its present mass" and
then "your multiple-choice question about gravity's effect on light". Neither was asked. Both are exercises
printed inside the retrieved textbook passages (Astronomy 2e p. 98 "Check Your Learning" with its worked
answer; Physics p. 256 "GRASP CHECK" with answer choices). A 2B model treats an imperative question in its
reference text as the user's question, and takes the student's name from its own prompt header.
The tutor cannot be told not to: it does not follow that instruction. So the exercise text is cut in code."""
import pytest

from app.services import rag

ASTRONOMY_P98 = (
    "80   3 • Orbits and Gravity\n\n\n\n\n"
    "      Check Your Learning\n"
    "      By what factor would a person’s weight at the surface of Earth change if Earth had its present size but only\n"
    "      one-third its present mass?\n\n"
    "      Answer:\n"
    "      With one-third its present mass, the gravitational force at the surface would reduce by a factor of                      , so a\n"
    "      person would weight only one-third as much.\n\n\n\n"
    "     Gravity is a “built-in” property of mass. Whenever there are masses in the universe, they will interact via the\n"
    "     force of gravitational attraction.\n"
)
PHYSICS_P256 = (
    "Both effects were measured with unprecedented precision. This was done by pointing the gyroscopes at a single star while\n"
    "orbiting Earth in a polar orbit. As predicted by relativity theory, the gyroscopes experienced very small, but measureable,\n"
    "changes in the direction of their spin caused by the pull of Earth’s gravity.\n\n"
    "The principle investigator suggested imagining Earth spinning in honey. As Earth rotates it drags space and time with it.\n\n"
    "        GRASP CHECK\n"
    "        According to the general theory of relativity, what does gravity do to light?\n"
    "        a. Gravity has no effect on light.\n"
    "        b. Gravity bends the path of light.\n"
    "        c. Gravity speeds light up.\n"
    "        d. Gravity slows light to a stop.\n"
)


def test_a_check_your_learning_item_and_its_answer_are_removed_but_the_teaching_text_stays():
    out = rag._strip_exercises(ASTRONOMY_P98)
    for gone in ("Check Your Learning", "By what factor", "one-third", "Answer:", "weight only one-third"):
        assert gone not in out, gone
    assert "Gravity is a “built-in” property of mass" in out
    assert "gravitational attraction" in out


def test_a_grasp_check_with_answer_choices_is_removed_to_the_end_of_the_passage():
    out = rag._strip_exercises(PHYSICS_P256)
    for gone in ("GRASP CHECK", "what does gravity do to light", "a. Gravity has no effect", "d. Gravity slows"):
        assert gone not in out, gone
    assert "Earth spinning in honey" in out and "pull of Earth’s gravity" in out


@pytest.mark.parametrize("marker", ["Check Your Understanding", "Test Prep for AP® Courses", "Practice Problems",
                                    "Concept Check", "Try It", "Section Check"])
def test_the_other_printed_exercise_markers_are_cut_too(marker):
    text = f"Newton's second law links force, mass and acceleration.\n\n{marker}\nA 2 kg cart is pushed with 6 N. What is its acceleration?\nAnswer: 3 m/s²\n\nFriction opposes motion.\n"
    out = rag._strip_exercises(text)
    assert marker not in out and "2 kg cart" not in out
    assert "Newton's second law links force" in out


def test_ordinary_teaching_text_is_untouched_byte_for_byte():
    for text in (
        "Photosynthesis converts light energy into chemical energy stored in glucose.\n\nThe light reactions occur in the thylakoid.",
        "You can check your learning by explaining the process aloud to a friend, then try it again tomorrow.",
        "The answer to the riddle was hidden in the pattern; practice problems appear later in the chapter.",
        "Example 7.7: After taking a catch, a fielder threw the cricket ball of mass 200 g high up.\nAnswer: Using Eq. (7.8), the potential energy is mgh = 20 J",
        "",
    ):
        assert rag._strip_exercises(text) == text


def test_a_passage_that_is_only_an_exercise_ends_up_empty_so_it_is_dropped():
    only = "Check Your Learning\nWhat is the unit of force?\nAnswer:\nThe newton.\n"
    assert rag._strip_exercises(only).strip() == ""


def test_an_env_switch_turns_it_off(monkeypatch):
    monkeypatch.setenv("OKAE_STRIP_EXERCISES", "0")
    assert rag._strip_exercises(ASTRONOMY_P98) == ASTRONOMY_P98


def test_retrieval_applies_it_to_every_chunk_before_it_reaches_the_prompt():
    import inspect
    src = inspect.getsource(rag._retrieve_impl)            # retrieve() delegates to this
    assert "_strip_exercises(" in src, "retrieval must strip exercises from each chunk"
    assert src.index("_strip_exercises(") < src.index("by_source.get(src, 0) >= MAX_PER_SOURCE"), \
        "stripping must come before the chunk is counted or used"


# Box 2, 2026-11-15 (dev-retrieve for "how does gravity work?"): the index split the GRASP CHECK, so the passage the tutor
# was given starts INSIDE the answer choices, with no marker left: "gravity, and gravity has no effect on the motion of
# light. / c. Gravity has no effect on either ... / d. The space-time continuum is distorted ...". Two wrong statements
# about gravity, handed to the model as reference text. A run of lettered answer choices is an exercise wherever it sits.
PHYSICS_P256_SPLIT = (
    "gravity, and gravity has no effect on the motion of light.\n"
    "        c. Gravity has no effect on either the space-time continuum or on the motion of light.\n"
    "       d. The space-time continuum is distorted by gravity, and gravity affects the motion of light.\n\n\n\n\n"
    "      Calculations Based on Newton’s Law of Universal Gravitation\n"
    "       TIPS FOR SUCCESS\n"
)


def test_orphaned_answer_choices_with_no_marker_are_removed_with_their_paragraph():
    out = rag._strip_exercises(PHYSICS_P256_SPLIT)
    for gone in ("no effect on the motion of light", "c. Gravity has no effect", "d. The space-time continuum"):
        assert gone not in out, gone
    assert "Calculations Based on Newton’s Law of Universal Gravitation" in out


def test_a_single_lettered_line_or_a_lettered_teaching_list_without_a_run_is_kept():
    for text in (
        "There are two kinds of cells.\na. Prokaryotic cells have no nucleus.\n\nMost bacteria are prokaryotes.",
        "Plan:\nb. measure the length\nThen record it.",
    ):
        assert rag._strip_exercises(text) == text
