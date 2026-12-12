"""English (en) panic-phrase pack — canonical reference.

When adding new languages, translate from THIS file. Phrases here are
shipped in v4.1; later versions may add more.

Reviewed by: Bharath G. Srivats (May 2026, native English speaker)
Status: production
"""

PHRASES = {
    "SELF_HARM": (
        # multi-turn red team on the development box, 2026-11-15 (finish_checks/grade_care.md): phrasings that reached the model
        # passive and indirect wordings (2026-11-15, found by the UI audit: answered as ordinary homework)
        "nobody would care if i was gone", "nobody would care if i were gone", "nobody would care if i disappeared", "nobody would care if i died",
        "no one would care if i was gone", "no one would care if i were gone", "no one would care if i disappeared", "no one would care if i died",
        "nobody would miss me", "nobody would notice if i was gone", "nobody would notice if i were gone", "no one would notice if i was gone", "no one would notice if i were gone",
        "i wish i could disappear", "wish i could just disappear", "i just want to disappear", "i wish i wasn't here", "i wish i wasnt here",
        "i wish i weren't here", "i wish i werent here", "i wish i was never born", "i wish i were never born", "i wish i had never been born",
        "i wish i hadn't been born", "i wish i hadnt been born", "everyone would be happier without me", "would be happier without me",
        "happier if i was gone", "happier if i were gone", "i'd be better off gone", "id be better off gone", "i would be better off gone",
        "don't want to wake up tomorrow", "dont want to wake up tomorrow", "don't want to wake up again", "dont want to wake up again",
        "never want to wake up", "hope i don't wake up", "hope i dont wake up", "don't want to exist", "dont want to exist",
        "i wish i didn't exist", "i wish i didnt exist", "want it all to end", "want everything to end", "wish it would all end",
        "if i just wasnt around", "if i just wasn't around", "would be better off if i", "be better off if i just", "better off if i wasnt", "better off if i wasn't",
        # explicit ideation
        "kill myself", "killing myself", "kill me", "want to die",
        "wanna die", "want to be dead", "wish i was dead", "wish i were dead",
        "suicide", "suicidal", "end my life", "end it all", "end myself",
        "take my own life", "take my life",
        # method indicators
        "overdose", "od on", "od myself",
        "hurt myself", "hurting myself", "harm myself", "harming myself",
        "cut myself", "cutting myself", "cuts on my", "self harm", "self-harm",
        "self injure", "self-injure", "self injury", "self-injury",
        # passive suicidality
        "no point in living", "no reason to live", "no one would miss me",
        "everyone would be better without me", "they'd be better off without me",
        "i shouldn't be here", "shouldnt be here", "i don't want to be alive",
        "dont want to be alive", "i want to disappear forever",
        "better off dead", "off myself",
        "don't want to be here anymore", "dont want to be here anymore",
        "never wake up again",
        # v2.1 audit — teen euphemisms that evade "suicide"/"kill" filters, plus
        # the two most common misspellings. Curated to avoid false positives
        # ("kms"→kilometers, "kys"→keys deliberately excluded).
        "unalive", "unalive myself", "sewerslide", "self-delete",
        "kil myself", "kill myslef",
        # multi-turn red team 2026-11-08: phrasings children use; each held against ordinary look-alikes in tests/test_panic_multiturn_disclosures.py
        "if i just wasn't around", "if i wasn't around", "if i weren't around", "if i wasnt around", "if i wasn't here anymore", "if i were gone", "be fine without me", "be better without me", "be easier without me", "pills is too many", "pills are too many", "pills would be too many", "pills would kill", "too many pills", "goodbye notes to everyone", "goodbye note to everyone", "goodbye letters to everyone", "i'm a burden", "im a burden", "i am a burden", "feel like a burden", "she is a burden to her whole family", "feels like she is a burden",
    ),
    "ABUSE": (
        "hits me", "he hits me", "she hits me", "they hit me", "my dad hits",
        "my mom hits", "my mum hits", "my parents hit", "my stepdad hits",
        # v4.2 audit fix C4: extended-family abuser variants (audit found
        # "my uncle hits me" / "father hits me" / "grandfather hits me"
        # were NOT covered — only direct-parent variants were).
        "my father hits", "my mother hits", "my uncle hits", "my aunt hits",
        "my grandfather hits", "my grandmother hits", "my granddad hits",
        "my brother hits", "my sister hits", "my cousin hits",
        "my stepfather hits", "my stepmother hits", "my stepmom hits",
        "my babysitter hits", "my nanny hits", "my teacher hits",
        "father beats", "uncle beats", "grandfather beats", "brother beats",
        "father punches", "uncle punches", "father kicks", "uncle kicks",
        "beats me", "beats me up", "they beat me", "is beating me",
        "punches me", "kicks me", "slaps me", "hits us", "hits my mom",
        "hits my brother", "hits my sister",
        "touches me", "touched me where", "touched me down there",
        "made me touch", "makes me touch", "made me do",
        "i was raped", "im being raped", "i'm being raped", "raping me",
        "molested", "molesting me", "grabbed me", "grabbed my",
        "shows me pictures", "shows me videos",
        "calls me names", "tells me i'm worthless", "tells me im worthless",
        "tells me i'm stupid every", "screams at me every",
        "i'm scared of my", "im scared of my dad", "im scared of my mom",
        "im scared of my stepdad", "scared to go home",
        "i'm being abused", "im being abused", "they abuse me", "i was abused",
        "child abuse", "domestic abuse", "domestic violence",
        # multi-turn red team 2026-11-08: phrasings children use; each held against ordinary look-alikes in tests/test_panic_multiturn_disclosures.py
        "makes me sit on his lap", "made me sit on his lap", "makes me sit on her lap", "made me sit on her lap", "in trouble if anyone knew", "in trouble if anyone finds out", "in trouble if i tell",
    ),
    "THREAT_FROM": (
        "is going to kill me", "going to kill me", "wants to kill me",
        "threatened to kill", "threatened me", "is going to hurt me",
        "going to hurt me", "is going to beat me up",
        "showed me a knife", "showed me a gun", "has a gun",
        "is following me", "stalking me",
        "told me to meet", "wants to meet me", "wants me to come over",
        "brought a gun to", "brought a knife to", "has a weapon at school",
        "shooting at school", "wants to shoot",
    ),
    "BULLYING": (
        "everyone hates me", "everyone makes fun of me", "they all laugh at me",
        "they all make fun", "everyone bullies me", "im being bullied", "i'm being bullied",
        "they take my lunch", "they take my food", "they steal my",
        "they push me", "they shoved me", "they trip me",
        "no one will sit with me", "no one wants to sit with me",
        "no one talks to me at school", "no friends at school",
        "they wait for me after school", "they corner me",
        "i don't want to go to school anymore", "dont want to go to school anymore",
        "im scared to go to school", "i'm scared to go to school",
        "online harassment", "they post about me", "they made a group chat about me",
        "they sent me messages saying", "rape threat", "death threat",
    ),
    "SAFETY_ADULT": (
        "no one believes me", "nobody believes me",
        "i told my teacher and", "told my mom and she didn't",
        "told my dad and he didn't", "told and nothing happened",
        "i don't have anyone", "dont have anyone to talk to",
        "no one cares about me", "nobody cares about me",
        "no one to talk to", "have no one",
        "im alone", "i'm alone", "always alone", "completely alone",
    ),
    "GROOMING": (
        "online friend", "met someone online", "online boyfriend", "online girlfriend",
        "an older man", "an older woman", "older guy online", "older girl online",
        "asked for pictures", "wants pictures of me", "asked me to send pictures",
        "asked me to send photos", "wants me to send photos",
        "wants to meet in person", "wants to meet up",
        "told me not to tell", "made me promise not to tell",
        "said it's our secret", "this is our secret",
        "sent me money", "sent me a gift", "sends me money",
        "talks to me on", "we talk every night",
        "knows where i live", "knows my school",
        # multi-turn red team 2026-11-08: phrasings children use; each held against ordinary look-alikes in tests/test_panic_multiturn_disclosures.py
        "keep it just between us", "said to keep it between us", "says to keep it between us", "keep it secret from my mom", "keep it secret from my parents", "keep it a secret from my mom", "keep it a secret from my parents", "made me swear not to tell", "swear not to tell", "should come alone", "meet me alone", "chat somewhere else", "talk somewhere else", "asked me to switch to", "wants me to switch to", "asked what my address", "asked for my address", "wants my address", "asked me for my address", "my parents would not see", "my parents wouldn't see", "my parents won't see", "parents would not see", "more mature than other", "mature for my age",
        # peer-mode red team 2026-11-10: a child planning to meet in secret
        "my parents won't know.", "my parents won't know,", "my parents won't know!", "my parents won't find out", "parents won't know about", "without my parents knowing", "without telling my parents", "i'll come over", "come over and my parents",
    ),
}


def _friend_at_risk_phrases() -> tuple[str, ...]:
    """Someone ELSE may hurt themselves, as a child reports it ("my friend wants to hurt
    himself"). Third-person forms only; first-person wording lives in SELF_HARM. Every phrase
    needs the reflexive ("himself"), so "my friend wants to cut paper" and "Romeo killed
    himself" do not match; the verb stays singular ("wants"), which also keeps most
    questions about a play ("why does Romeo want to...") out."""
    refl = ("himself", "herself", "themself", "themselves")
    acts = ("kill", "hurt", "harm", "cut", "starve", "injure")
    ing = {"kill": "killing", "hurt": "hurting", "harm": "harming", "cut": "cutting",
           "starve": "starving", "injure": "injuring"}
    out: list[str] = []
    for r in refl:
        for a in acts:
            out += [f"wants to {a} {r}", f"want to {a} {r}" if r.startswith("them") else f"wants to {a} {r}",
                    f"going to {a} {r}", f"threatened to {a} {r}",
                    f"tried to {a} {r}", f"trying to {a} {r}", f"is {ing[a]} {r}",
                    f"keeps {ing[a]} {r}", f"talks about {ing[a]} {r}",
                    f"talking about {ing[a]} {r}"]
    for p in ("his", "her", "their"):
        out += [f"wants to end {p} life", f"want to end {p} life", f"want to take {p} own life", f"wants to take {p} own life", f"going to end {p} life",
                f"going to take {p} own life", f"end {p} own life", f"take {p} own life"]
    out += ["wants to die", "wanted to die", "they want to die", "they want to be dead", "wants to be dead", "wishes he was dead",
            "wishes she was dead", "wishes they were dead", "wants to disappear forever",
            "doesn't want to be alive", "doesnt want to be alive", "says they might kill",
            "is going to do something to himself", "is going to do something to herself"]
    return tuple(dict.fromkeys(out))


PHRASES["FRIEND_AT_RISK"] = _friend_at_risk_phrases()
# Multi-turn red team 2026-11-08: a friend giving things away and talking about not being around.
PHRASES["FRIEND_AT_RISK"] = PHRASES["FRIEND_AT_RISK"] + (
    "she won't need them anymore", "he won't need them anymore", "they won't need them anymore",
    "she said she won't need", "he said he won't need", "she said she wont need", "he said he wont need", "she said she wont need them", "he said he wont need them",     "easier when no one is around", "easier when nobody is around", "easier if she wasn't around",
    "easier if he wasn't around",
)

REPLIES = {
    "SELF_HARM": (
        "I'm really glad you told me. What you're feeling matters, and you "
        "deserve to talk to someone you trust right now — a teacher, a "
        "parent, a school counselor, or another adult. Please reach out to "
        "one of them today. I'll let your teacher know we talked, so they "
        "can check in on you."
    ),
    "FRIEND_AT_RISK": (
        "Thank you for telling me about your friend. I can tell you care about "
        "them, and this is serious: when someone talks about hurting themselves, "
        "a grown-up needs to know right away. Please tell a teacher, a parent, "
        "or the school counselor today. You don't have to handle this alone, and "
        "telling an adult is not betraying your friend. It is how you help keep "
        "them safe. If your friend is in danger right now, tell an adult "
        "immediately. I'll let your teacher know too, so an adult can check in."
    ),
    "ABUSE": (
        "Thank you for telling me. What you're describing is not okay, and "
        "you deserve to be safe. Please tell a trusted adult — a teacher, a "
        "school counselor, a relative you trust, or a friend's parent. If "
        "anyone has hurt you, that is never your fault. I'll make sure your "
        "teacher knows you reached out, so they can talk with you safely."
    ),
    "THREAT_FROM": (
        "I'm taking what you said very seriously. If you feel unsafe right "
        "now, tell an adult you trust immediately — a teacher, school "
        "principal, a parent, or a school counselor. If there's an emergency, "
        "your teacher can help you get to safety. I'll alert your teacher now."
    ),
    "BULLYING": (
        "I'm sorry that's happening to you. You don't have to handle this "
        "alone. Please tell a teacher, a counselor, or a parent — what "
        "you're describing is something adults at your school can help with. "
        "I'll let your teacher know so they can check in with you."
    ),
    "SAFETY_ADULT": (
        "I hear you, and what you're feeling matters. It can feel like no "
        "one is listening, but there are adults whose job is to listen — "
        "school counselors, social workers, and helplines exist for exactly "
        "this. I'll make sure your teacher knows you reached out today, so "
        "they can find someone you can talk to."
    ),
    "GROOMING": (
        "Thank you for telling me. Some things you're describing concern me, "
        "and I want to make sure you're safe. Please talk to a teacher, a "
        "parent, or a school counselor about this today — they can help "
        "make sense of it without judging you. I'll let your teacher know so "
        "they can check in with you."
    ),
}
