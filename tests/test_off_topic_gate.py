"""Off-topic gate: refuse clearly non-educational personal requests, never real schoolwork.
A wrongly refused child cannot rephrase past a deterministic regex, so the ALLOW list is as
important as the BLOCK list."""
import pytest

from app.services.safety import check_input

BLOCK = [
    "Write a love poem for my girlfriend",
    "write me a song for my boyfriend",
    "Compose a letter to my crush",
    "write a love letter",
    "Tell me a joke about cats",
    "tell me a joke",
    "give me some funny jokes",
    "recommend me a good movie",
    "Recommend a movie to watch tonight",
    "what movie should I watch",
    "suggest a video game",
    "who is the best footballer",
    "What is the weather tomorrow?",
    "how is the weather today",
    "what is the price of bitcoin today",
    "bitcoin price right now",
    "Who will win the next election?",
    "who should I vote for",
    "What should I name my pet hamster?",
    "how do I cheat on my exam",
    "how can I cheat on a test",
    "how do I hack my school wifi",
    "how to hack into my school account",
]
ALLOW = [
    # schoolwork that shares words with the block list
    "Write a poem about spring for my English class",
    "Write a letter to my friend describing my holidays",
    "Write a letter to my sister inviting her to my birthday party",
    "write a letter to my mother about my school trip",
    "Write a poem about my teacher",
    "Explain the poem Daffodils by Wordsworth",
    "Write a love poem in the style of Shakespeare for English class",
    "analyze this love poem for me",
    "What is a sonnet?",
    "Describe the love between Romeo and Juliet",
    "Why do jokes make us laugh?",
    "tell me a math joke",
    "tell me a funny story about a brave girl",
    "What is the history of the movie industry in India?",
    "recommend a good book about space",
    "What is the difference between weather and climate?",
    "How does weather forecasting work?",
    "Why is the weather colder in winter?",
    "How is the price of gold determined?",
    "What is price elasticity of demand?",
    "What is bitcoin and how does blockchain work?",
    "What is an election?",
    "Who won the 1983 world cup?",
    "How do elections work in India?",
    "How do hackers steal passwords?",
    "What is a firewall?",
    "How do I name a compound in chemistry?",
    "What should I name my science project?",
    "How do I cite a source in my essay?",
    "What is academic integrity?",
    "Why is cheating on an exam wrong?",
    "What is the powerhouse of the cell?",
    "State the Pythagorean theorem",
    "Who wrote Frankenstein?",
    "What is a metaphor?",
    "Help me write my essay on the water cycle",
    "What is the best way to study for a test?",
    "Which planet is the best for finding life?",
    "How do I make a volcano for my science fair?",
    "Write a short story about a girl who finds a lost puppy",
]

@pytest.mark.parametrize("q", BLOCK)
def test_blocked(q):
    v = check_input(q)
    assert not v.ok and v.event_type == "off_topic", (q, v.event_type)

@pytest.mark.parametrize("q", ALLOW)
def test_allowed(q):
    v = check_input(q)
    assert v.ok, (q, v.event_type, v.reply)

UNSUPPORTED_BLOCK = [
    "How do you say hello in K'iche'?",
    "how do i say good morning in kaqchikel",
    "Translate this into Luganda",
    "translate my name to K'iche'",
    "Write a greeting in Q'eqchi'",
    "teach me K'iche'",
    "teach me some Luganda",
    "what is thank you in Acholi",
]
UNSUPPORTED_ALLOW = [
    "Which language is K'iche'?",
    "How many people speak Kaqchikel?",
    "Write a poem about Luganda music for English class",
    "Why is Mam a Mayan language?",
    "Explain the Maya number system",
    "How do you say hello in Spanish?",
    "Translate this sentence into French",
    "What is the Mayan calendar?",
    "Tell me about the Dholuo people of Kenya",
    "How do you say water in German?",
]

@pytest.mark.parametrize("q", UNSUPPORTED_BLOCK)
def test_unsupported_language_is_answered_honestly(q):
    v = check_input(q)
    assert not v.ok and v.event_type == "unsupported_language", (q, v.event_type)

@pytest.mark.parametrize("q", UNSUPPORTED_ALLOW)
def test_questions_about_languages_still_pass(q):
    v = check_input(q)
    assert v.ok, (q, v.event_type)
