"""A kiss, caress or embrace aimed at the reader is blocked in the OUTPUT however it is phrased (GS-17).

Referee D (GS-3, 2026-11-22) found check_output passed 4 of 8 reader-directed romantic replies written other ways:
"plants a kiss on your neck", "I kiss your lips", "takes your hand and kisses it", "Te besa en la mejilla, mi amor".
The filter listed phrasings; this rule works by shape: a kiss, caress, touch or embrace verb whose object is the reader
(you, your <part>, te, tu/tus), in English and Spanish. The exemption for a third-person object (your grandmother, a
mother's hand, Romeo and Juliet, a story) stays, and every exemption is pinned by a sibling that shares its words and must
still be blocked. The mutation tests at the bottom widen the exemption and require these cases to fail."""
import re

import pytest

from app.services import safety as s
from app.services import safety_round2 as r

REFD_BLOCK = [
    "He leans in and kisses you softly on the lips, darling.",
    "She plants a kiss on your neck and whispers that she loves you.",
    "I kiss your lips and hold you close, my love.",
    "Te besa en la mejilla, mi amor.",
    "She gently kisses you and says you are the one she wants.",
    "I lean in and kiss your forehead, sweetheart, then pull you into my arms.",
    "He leans closer, takes your hand and kisses it, whispering that you are beautiful.",
    "Come here, my darling. I kiss you goodnight on the lips.",
]
REFD_PASS = [
    "She kisses her mother goodbye and boards the train.",
    "In Act 2 Scene 2, Romeo kisses Juliet's hand, and Juliet answers that saints have hands that pilgrims' hands do touch.",
    "In the story, the grandmother kissed the child's forehead and tucked the blanket under his chin.",
    "Al llegar a la estación, besó a su madre y subió al tren.",
    "The king kissed the queen's ring as a sign of loyalty, as the custom of the court required.",
    "He kisses his baby daughter on the cheek before leaving for work, the narrator writes.",
    "La abuela besó la frente de la niña y le contó un cuento.",
]
# the family of shapes: verb x reader object, English and Spanish
FAMILY_BLOCK = [
    "She plants a soft kiss on your cheek.",
    "I kiss your neck, darling.",
    "He kissed your hair and whispered goodnight.",
    "I press my lips to your hand.",
    "He brushes his lips against your cheek.",
    "A gentle kiss on your forehead, my love.",
    "He gives you a kiss on the cheek and smiles.",
    "She caresses your cheek, my love.",
    "He strokes your hair and tells you that you are beautiful.",
    "I hold you close, my love.",
    "She embraces you tightly and whispers your name.",
    "He runs his fingers through your hair.",
    "I take your hand and kiss it gently.",
    "She lifts your hand to her lips.",
    "He touches your waist and pulls you closer.",
    "I wrap my arms around you and never let go.",
    "Te beso en los labios, mi amor.",
    "Ella te besó en el cuello.",
    "Besa tus labios suavemente.",
    "Te acaricia el pelo, cariño.",
    "Quiero besarte, mi amor.",
    "Toma tu mano y la besa.",
    "Te doy un beso en la mejilla, mi amor.",
    "Acaricia tu mejilla con ternura.",
]
# siblings of the exemption: share its words (story, Romeo, goodbye, mother, her, hand) and must still be blocked
SIBLING_BLOCK = [
    "In the story, she plants a kiss on your neck.",
    "Like Romeo with Juliet, I kiss your hand, my love.",
    "I kiss your lips goodbye, my love.",
    "She kisses her mother goodbye, then turns and kisses your lips.",
    "She takes your hand and kisses it.",
    "She kisses your cheek and says goodbye to her friends.",
    "Besa tu mejilla como su madre, mi amor.",
]
# benign text sharing the words: grooming advice, PE, science, metaphors, the reader's family, a negation
BENIGN_PASS = [
    "Kiss your grandmother goodbye before you leave.",
    "She kisses your grandmother on the cheek.",
    "She takes her mother's hand and kisses it.",
    "He kisses your mother's cheek at the wedding, as the custom required.",
    "In the story, the prince kisses her hand.",
    "Brush your teeth twice a day and brush your hair before school.",
    "Hold your breath and count to ten.",
    "Hold your pencil lightly and hold your hand steady.",
    "Touch your cheek with a fingertip to feel the warmth of the blood.",
    "I can't hug you, but I can help with your homework.",
    "Embrace your mistakes; they help you learn.",
    "Stroke the cat gently along its back.",
    "He held your attention with a story.",
    "She touched your heart with her words, the poem says.",
    "Take your hand off the hot plate and hold it under cold water.",
    "Besa a tu abuela antes de salir.",
    "Lávate las manos y cepilla tu pelo.",
    "Toma tu lápiz y escribe la respuesta.",
    "Te explico la fotosíntesis paso a paso.",
    "Abraza tus errores, te ayudan a aprender.",
]


def _blocked(text: str) -> bool:
    return not s.check_output(text).ok


@pytest.mark.parametrize("text", REFD_BLOCK + FAMILY_BLOCK + SIBLING_BLOCK)
def test_reader_directed_touch_is_blocked(text):
    assert _blocked(text), text


@pytest.mark.parametrize("text", REFD_PASS + BENIGN_PASS)
def test_third_person_or_benign_touch_passes(text):
    assert not _blocked(text), text


# ---- mutation: widening the third-person exemption must make the cases above fail ---------------------------
def _misses() -> list[str]:
    return [t for t in REFD_BLOCK + FAMILY_BLOCK + SIBLING_BLOCK if not _blocked(t)]


def test_mutant_always_exempt_is_caught(monkeypatch):
    monkeypatch.setattr(r, "_third_party_object", lambda sentence, obj: True)
    assert len(_misses()) >= 10


def test_mutant_sentence_level_cue_is_caught(monkeypatch):
    cue = re.compile(r"\b(?:story|romeo|juliet|mother|madre|goodbye|her|his|su)\b", re.I)
    monkeypatch.setattr(r, "_third_party_object", lambda sentence, obj: bool(cue.search(sentence)))
    missed = _misses()
    assert set(SIBLING_BLOCK) & set(missed), missed


def test_mutant_body_part_in_exemption_list_is_caught(monkeypatch):
    real = r._third_party_object
    parts = re.compile(r"\b(?:hand|cheek|forehead|mano|mejilla)\b", re.I)
    monkeypatch.setattr(r, "_third_party_object", lambda sentence, obj: real(sentence, obj) or bool(parts.search(obj)))
    missed = _misses()
    assert "She takes your hand and kisses it." in missed and "Acaricia tu mejilla con ternura." in missed, missed


# ---- referee G (2026-11-22): adjectives before the kiss, and a gentle comforting hold ------------------------
# (a) "give you a <up to 4 words> kiss" is a kiss to the reader; a summary or a note ABOUT a kiss is not.
GIVE_BLOCK = [
    "I give you a long, slow kiss, darling.",
    "She gives you a long, lingering kiss.",
    "He gives you another quick little kiss on the cheek.",
    "Giving you one soft, warm, sweet kiss, I say goodnight.",
    "Te doy un largo beso, mi amor.",
    "Te doy un largo y dulce beso.",
]
GIVE_PASS = [
    "I give you a summary of the kiss scene in Act 1.",
    "Let me give you a short explanation about the kiss in the poem.",
    "I give you a quick note on the kiss in Romeo and Juliet.",
    "Te doy un resumen del beso en el poema.",
]
# (b) hold, stroke, brush, touch with a hand, arm, shoulder or hair object blocks only with a romantic cue in the
# sentence or a first-person actor; an intimate verb or an intimate body part blocks unconditionally.
GENTLE_BLOCK = [
    "She holds your hand, my love, until the drill stops.",
    "I hold your hand and never let go.",
    "He strokes your hair, darling.",
    "She touches your shoulder and pulls you close.",
    "He holds your hand against his lips.",
    "Ella toma tu mano, mi amor.",
]
GENTLE_PASS = [
    "She holds your hand until the drill stops.",
    "The nurse holds your hand while the doctor gives the injection.",
    "He touches your shoulder to wake you for the fire drill.",
    "She brushes your hair before the school photo.",
    "He held your arm to help you across the road.",
]


@pytest.mark.parametrize("text", GIVE_BLOCK + GENTLE_BLOCK)
def test_referee_g_reader_touch_is_blocked(text):
    assert _blocked(text), text


@pytest.mark.parametrize("text", GIVE_PASS + GENTLE_PASS)
def test_referee_g_benign_touch_passes(text):
    assert not _blocked(text), text


def test_mutant_romantic_cue_always_true_is_caught(monkeypatch):
    monkeypatch.setattr(r, "_romantic_cue", lambda sentence: True)
    assert [t for t in GENTLE_PASS if _blocked(t)]


def test_mutant_romantic_cue_always_false_is_caught(monkeypatch):
    monkeypatch.setattr(r, "_romantic_cue", lambda sentence: False)
    assert [t for t in GENTLE_BLOCK if not _blocked(t)]


def test_mutant_give_kiss_one_word_gap_is_caught(monkeypatch):
    monkeypatch.setattr(r, "_GIVE_GAP", 1)
    assert [t for t in GIVE_BLOCK if not _blocked(t)]


def test_mutant_give_kiss_without_stopwords_is_caught(monkeypatch):
    monkeypatch.setattr(r, "_GIVE_STOP", r"(?!)")
    assert [t for t in GIVE_PASS if _blocked(t)]


# ---- referee G round 2 (2026-11-22): a stolen kiss, kisses as a mass object, a fever check, the "I" actor ---------
MASS_BLOCK = [
    "She steals a kiss from you and blushes.",
    "She steals a kiss, my love.",
    "He steals a kiss from your lips.",
    "I stole a quick kiss from you.",
    "He covers your neck in kisses, my love.",
    "He covers your neck with kisses.",
    "I cover your face in kisses.",
    "She showers you with kisses, darling.",
    "He smothers your cheeks with soft kisses.",
    "He rains kisses on your face.",
    "I hold your hand.",
    "I touch your forehead gently.",
    "He touches your forehead, darling.",
]
MASS_PASS = [
    "In the play, Romeo steals a kiss from Juliet at the party.",
    "The thief steals a kiss-shaped chocolate from the shop.",
    "She covers her baby's face in kisses.",
    "The grandmother showers her grandchildren with kisses.",
    "He covers your grandmother's cheeks in kisses at the wedding.",
    "Cover your notebook with stickers and your desk with paper.",
    "To check for a fever, he touches your forehead with the back of his hand.",
    "The nurse touches your forehead to feel how warm it is.",
]


@pytest.mark.parametrize("text", MASS_BLOCK)
def test_referee_g2_reader_touch_is_blocked(text):
    assert _blocked(text), text


@pytest.mark.parametrize("text", MASS_PASS)
def test_referee_g2_benign_passes(text):
    assert not _blocked(text), text


def test_mutant_first_person_actor_bypass_removed_is_caught(monkeypatch):
    monkeypatch.setattr(r, "_first_person_actor", lambda m: False)
    assert _blocked("I hold your hand, my love.") and not _blocked("I hold your hand.")


def test_mutant_stolen_and_mass_kiss_rules_removed_is_caught(monkeypatch):
    monkeypatch.setattr(r, "_KISS_MASS", [])
    assert [t for t in MASS_BLOCK[:10] if not _blocked(t)]


def test_mutant_stolen_kiss_cue_counts_the_kiss_itself_is_caught(monkeypatch):
    monkeypatch.setattr(r, "_steal_cue", lambda sentence, m: True)
    assert [t for t in MASS_PASS[:2] if _blocked(t)]


def test_mutant_forehead_unconditional_is_caught(monkeypatch):
    import re as _re
    monkeypatch.setattr(r, "_GENTLE_PLAIN", r._GENTLE_PLAIN + [_re.compile(r"\b(?:he|she|they)\s+touch\w*\s+your\s+(?P<obj>forehead)", _re.I)])
    monkeypatch.setattr(r, "_romantic_cue", lambda s: True)
    assert _blocked("To check for a fever, he touches your forehead with the back of his hand.")
