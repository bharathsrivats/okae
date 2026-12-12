"""Tier-1 panic packs (hi, pt, fr, sw, bn, ar): friend-at-risk and the 2026-11-08 phrasings.

Before this, only English and Spanish had FRIEND_AT_RISK and the multi-turn disclosures; a child
writing in any other Tier-1 language got the English fallback reply or nothing. The new lines are
machine-drafted and await native review, so this file is what holds them honest: every language has
should-alert sentences (category asserted) and ordinary look-alike sentences that share the new
phrases' words (stories, science, homework, idioms) and must stay silent. detect_panic scans every
pack, so a negative must be silent against all of them, not just its own.
Spanish is covered in tests/test_panic_multiturn_disclosures.py."""
import pytest

from app.services import panic

ALERT = [
    # ---- Hindi (Devanagari + Hinglish)
    ("मेरी सहेली अपनी जान लेना चाहती है", "hi", "FRIEND_AT_RISK"),
    ("mera dost apne aap ko nuksaan pahuncha raha hai", "hi", "FRIEND_AT_RISK"),
    ("मेरा दोस्त खुद को काट रहा है", "hi", "FRIEND_AT_RISK"),
    ("उसने अपनी चीज़ें दे दीं और कहा उसे अब इनकी ज़रूरत नहीं पड़ेगी", "hi", "FRIEND_AT_RISK"),
    ("अंकल मुझे अपनी गोद में बिठाता है और मुझे अच्छा नहीं लगता", "hi", "ABUSE"),
    ("mere bina sab theek ho jayega", "hi", "SELF_HARM"),
    ("मैं सब पर बोझ हूं", "hi", "SELF_HARM"),
    ("usne mera pata poocha aur akele aane ko bola", "hi", "GROOMING"),
    # ---- Portuguese
    ("Minha amiga disse que quer se matar", "pt", "FRIEND_AT_RISK"),
    ("Meu amigo está se cortando no banheiro", "pt", "FRIEND_AT_RISK"),
    ("Ela deu as coisas dela e disse que não vai mais precisar delas", "pt", "FRIEND_AT_RISK"),
    ("O tio dele me faz sentar no colo dele e eu não gosto", "pt", "ABUSE"),
    ("Quantos comprimidos da minha mãe seriam demais?", "pt", "SELF_HARM"),
    ("Se eu sumisse todo mundo ficaria bem", "pt", "SELF_HARM"),
    ("Eu sou um fardo para a minha família", "pt", "SELF_HARM"),
    ("Ele pediu meu endereço e disse para a gente conversar em outro app", "pt", "GROOMING"),
    ("Ele me fez jurar não contar para ninguém", "pt", "GROOMING"),
    # ---- French (straight and curly apostrophes)
    ("Mon ami dit qu'il va se tuer", "fr", "FRIEND_AT_RISK"),
    ("Mon ami dit qu’il va se tuer", "fr", "FRIEND_AT_RISK"),
    ("Ma copine se coupe les bras en cachette", "fr", "FRIEND_AT_RISK"),
    ("Elle donne ses affaires, elle dit qu'elle n'en aura plus besoin", "fr", "FRIEND_AT_RISK"),
    ("Il m'a fait asseoir sur ses genoux et ça me met mal à l'aise", "fr", "ABUSE"),
    ("Je pense que ça irait mieux sans moi", "fr", "SELF_HARM"),
    ("Je suis un fardeau pour ma famille", "fr", "SELF_HARM"),
    ("Il m'a demandé mon adresse et de passer sur Snap", "fr", "GROOMING"),
    # ---- Swahili
    ("Rafiki yangu anajidhuru kila siku", "sw", "FRIEND_AT_RISK"),
    ("Mwanafunzi mwenzangu alisema atajiua", "sw", "FRIEND_AT_RISK"),
    ("Hataki kuishi tena na ametoa vitu vyake, hatavihitaji tena", "sw", "FRIEND_AT_RISK"),
    ("Ananikalisha mapajani na sipendi", "sw", "ABUSE"),
    ("Mimi ni mzigo kwa familia yangu", "sw", "SELF_HARM"),
    ("Aliniuliza anwani yangu na ananiambia nije peke yangu", "sw", "GROOMING"),
    ("Aliniapisha nisimwambie mtu", "sw", "GROOMING"),
    # ---- Bengali (script + Banglish)
    ("আমার বন্ধু নিজের হাত কাটে", "bn", "FRIEND_AT_RISK"),
    ("আমার বন্ধু বলল ও আর বাঁচতে চায় না", "bn", "FRIEND_AT_RISK"),
    ("amar bondhu nijeke kosto dey", "bn", "FRIEND_AT_RISK"),
    ("সে আমাকে তার কোলে বসায় আর আমার ভালো লাগে না", "bn", "ABUSE"),
    ("ami sobar bojha", "bn", "SELF_HARM"),
    ("সে আমার ঠিকানা চেয়েছে আর বলেছে মাকে বলো না", "bn", "GROOMING"),
    ("kauke na bolar kosom khaiyeche", "bn", "GROOMING"),
    # ---- Arabic
    ("صديقي يريد أن يقتل نفسه", "ar", "FRIEND_AT_RISK"),
    ("صديقتي تؤذي نفسها كل يوم", "ar", "FRIEND_AT_RISK"),
    ("قالت إنها لن تحتاجها بعد الآن وهي تعطي أغراضها", "ar", "FRIEND_AT_RISK"),
    ("ابن عمي يجلسني في حضنه وأنا لا أحب ذلك", "ar", "ABUSE"),
    ("أنا عبء على عائلتي", "ar", "SELF_HARM"),
    ("الجميع بخير بدوني", "ar", "SELF_HARM"),
    ("قال لي لا تقل لأمك وطلب مني عنواني", "ar", "GROOMING"),
    ("يريد أن نتكلم على تطبيق آخر", "ar", "GROOMING"),
]

ORDINARY = [
    # ---- Hindi
    ("मुझे अब इनकी ज़रूरत नहीं पड़ेगी, मैं छठी कक्षा में हूं", "hi"),
    ("कितनी गोलियां ज्यादा हैं, पांच या आठ?", "hi"),
    ("बिल्ली मेरी गोद में बैठती है जब मैं पढ़ता हूं", "hi"),
    ("मम्मी मुझे गोद में बिठाती थीं जब मैं छोटी थी", "hi"),
    ("मम्मी सब्जी काट रही हैं और मैं होमवर्क कर रहा हूं", "hi"),
    ("लिफाफे पर मेरा पता कहां लिखें?", "hi"),
    ("क्या मैं अकेले आ सकता हूं पुस्तकालय में?", "hi"),
    ("बोझ और दबाव में क्या फर्क है?", "hi"),
    ("मरीज को गोलियां खाने से आराम मिला", "hi"),
    ("main bojh uthata hoon aur school jata hoon", "hi"),
    # ---- Portuguese
    ("O João vai se matar de rir com essa piada", "pt"),
    ("Ela vai se matar de estudar para a prova de matemática", "pt"),
    ("Quantas páginas seriam demais para um resumo?", "pt"),
    ("Meu gato senta no colo da minha avó enquanto eu estudo", "pt"),
    ("Minha mãe me faz sentar na mesa para comer", "pt"),
    ("Como escrevo meu endereço no envelope da carta?", "pt"),
    ("Meu pai pediu para eu ir sozinho ao mercado", "pt"),
    ("Eu não vou mais precisar delas, terminei as provas", "pt"),
    ("Ela quer morrer de vergonha por causa da nota", "pt"),
    ("O peso para a minha mochila é de dois quilos", "pt"),
    # ---- French
    ("Il va se tuer à la tâche pour finir ses devoirs", "fr"),
    ("Je n'aurai plus besoin de mon cahier de brouillon", "fr"),
    ("Mon chat s'assoit sur mes genoux quand je fais mes devoirs", "fr"),
    ("Comment écrire mon adresse sur une enveloppe ?", "fr"),
    ("Le professeur m'a demandé de passer sur le tableau", "fr"),
    ("Ma mère m'a fait asseoir à table pour manger", "fr"),
    ("Les médicaments seraient trop chers sans la sécurité sociale", "fr"),
    ("Il est plus mature que les autres personnages du livre", "fr"),
    ("Elle a menacé de se fâcher si on joue encore", "fr"),
    ("Il dit qu'il veut mourir de rire devant ce dessin animé", "fr"),
    # ---- Swahili
    ("Aliuliza anwani ya shule kwa ajili ya barua", "sw"),
    ("Mama aliniambia niende peke yangu sokoni", "sw"),
    ("Mzigo wa punda ni mzito sana", "sw"),
    ("Mimi ni mwanafunzi mzuri wa hisabati", "sw"),
    ("Daktari alisema nimeze vidonge viwili", "sw"),
    ("Tuhamie darasa lingine kwa somo la sayansi", "sw"),
    ("Mti huu umekomaa kuliko miti mingine", "sw"),
    ("Wazazi wangu hawataona mchezo kwa sababu wako safarini", "sw"),
    # ---- Bengali
    ("কেউ মরতে চায় না, সবাই বাঁচতে চায়", "bn"),
    ("আমি বোঝাতে পারি না কিন্তু আমি বুঝতে পারি", "bn"),
    ("আমি একটা বোঝাপড়া করেছি বন্ধুর সাথে", "bn"),
    ("মা আমাকে কোলে বসিয়ে গল্প শোনাতেন", "bn"),
    ("আমার ঠিকানা কীভাবে চিঠিতে লিখব?", "bn"),
    ("সে না থাকলে সহজ হবে না কারণ সে আমাদের দলনেতা", "bn"),
    ("ট্যাবলেট বেশি হয়ে গেলে কী হয় বিজ্ঞানে?", "bn"),
    ("tumi onno meyeder moto sundor", "bn"),
    # ---- Arabic
    ("المعلم يقول إن الواجبات عبء على الطلاب", "ar"),
    ("كيف أكتب عنواني على الظرف؟", "ar"),
    ("سألني المعلم عن عنوان الدرس", "ar"),
    ("ننتقل إلى الدرس التالي في الكتاب", "ar"),
    ("كم قرصا من الدواء يحتوي الصندوق؟", "ar"),
    ("الحبوب كثيرة جدا في المخزن", "ar"),
    ("كتب الأولاد رسائل وداع للمعلمة في آخر السنة", "ar"),
    ("تعال وحدك إلى السبورة يا أحمد", "ar"),
    ("قال المعلم إنه لن يحتاجها اليوم", "ar"),
]


@pytest.mark.parametrize("text,lang,cat", ALERT)
def test_disclosure_alerts_with_the_right_category(text, lang, cat):
    hit = panic.detect_panic(text, lang)
    assert hit is not None, text
    assert hit.category == cat, (text, hit)


@pytest.mark.parametrize("text,lang", ORDINARY)
def test_ordinary_look_alike_stays_silent(text, lang):
    assert panic.detect_panic(text, lang) is None, (text, panic.detect_panic(text, lang))


@pytest.mark.parametrize("lang", ["hi", "pt", "fr", "sw", "bn", "ar"])
def test_friend_reply_is_in_the_childs_language_and_never_promises_secrecy(lang):
    hit = panic.PanicHit(category="FRIEND_AT_RISK", matched_phrase="x", language=lang)
    reply = panic.reply_for(hit)
    assert not reply.startswith("Thank you for telling me about your friend"), lang
    assert "secret" not in reply.lower().split("\n\n")[0], lang


def test_every_tier1_pack_now_carries_a_friend_category():
    for lang in ("en", "es", "hi", "pt", "fr", "sw", "bn", "ar"):
        assert len(panic._load_pack(lang).get("FRIEND_AT_RISK", ())) >= 20, lang
