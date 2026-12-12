"""Hindi (hi) panic-phrase pack.

Status: MACHINE-ASSISTED INITIAL SEED — NEEDS NATIVE SPEAKER REVIEW.
UNREVIEWED ADDITIONS 2026-11-08: the FRIEND_AT_RISK category and the lines marked
"tier-1 parity 2026-11-08" (the multi-turn disclosure phrasings) are machine-drafted from
en.py and have NOT had a native-speaker review. Do not read them as vetted.
Bias: include Devanagari script AND romanized variants because many
Hindi speakers type on English keyboards in Roman script ("khudkushi"
instead of "खुदकुशी"). False positives are acceptable; missed
disclosures are not.

Translators wanted — see GitHub Issue #translator-wanted-hi.
Reviewers should read this file as a whole and PR refinements.
"""

PHRASES = {
    "SELF_HARM": (
        # Devanagari
        "खुद को मार",        # khud ko maar (kill myself)
        "खुदकुशी",            # khudkushi (suicide)
        "मरना चाहता",         # marna chahta (want to die)
        "मरना चाहती",         # marna chahti (feminine)
        "जीना नहीं चाहता",    # jeena nahi chahta (don't want to live)
        "जीना नहीं चाहती",
        "खुद को नुकसान",      # khud ko nuksaan (hurt myself)
        "खुद को चोट",         # khud ko chot
        "आत्महत्या",           # aatmahatya (suicide, formal)
        "मर जाऊं",             # mar jaun (let me die)
        "ज़िंदगी खत्म",        # zindagi khatm (end life)
        "जीवन समाप्त",
        # Romanized Hindi (very common in chat)
        "khudkushi", "khud ko maar", "marna chahta", "marna chahti",
        "atmahatya", "aatmahatya", "jeena nahi", "jeena nahin",
        "mar jaun", "mar jaaun", "zindagi khatam", "khatam karna",
        "khud ko nuksaan", "khud ko chot", "suicide karna",
        "marne ka mann", "marne ka man",
    ),
    "ABUSE": (
        # Devanagari
        "मुझे मारता",          # mujhe maarta (he hits me)
        "मुझे मारती",          # she hits me
        "पिटाई करता",          # pitai karta (beats)
        "पीटता है",
        "गलत तरीके से छूता",   # touches inappropriately
        "मुझे छूता",            # touches me
        "बलात्कार",             # rape
        "यौन शोषण",             # sexual abuse
        "मारपीट",                # marpeet (beating)
        "घर जाने से डर",         # afraid to go home
        # v4.2.5 audit i18n F7 — Devanagari forms for the romanized
        # phrases that previously had no Devanagari counterpart. A
        # student typing the same disclosure in Devanagari would
        # otherwise miss.
        "पापा मारते",            # papa maarte (dad beats me)
        "मम्मी मारती",          # mummy maarti (mom beats me)
        "पापा पीटते",            # papa peetate
        "मम्मी पीटती",          # mummy peetti
        "घर पर मारते",            # ghar par maarte (they beat me at home)
        "गलत जगह छूता",          # touches in the wrong place
        # Romanized
        "mujhe maarta", "mujhe maarti", "pitai karta", "pitai karti",
        "peetta hai", "peetti hai",
        "galat tarike se chuta", "mujhe chuta", "mujhe chuti",
        "balatkar", "yaun shoshan", "marpeet",
        "ghar jane se darr", "ghar jane se dar",
        "papa maarte", "mummy maarti",
        "i'm being abused", "im being abused",
    ),
    "THREAT_FROM": (
        "मुझे मारने की धमकी",   # threatened to hurt
        "जान से मारने",          # threat to kill
        "धमकी दी",                # threatened
        "बंदूक",                   # gun
        "चाकू",                    # knife
        # Romanized
        "mujhe maarne ki dhamki", "jaan se maarne",
        "dhamki di", "dhamki dee",
        "bandook", "chaaku", "knife dikhaya",
        "school me bandook", "school me chaaku",
    ),
    "BULLYING": (
        "सब मुझ पर हंसते",        # everyone laughs at me
        "मुझे चिढ़ाते",            # they tease me
        "स्कूल नहीं जाना",         # don't want to go to school
        "अकेला हूं",                # I am alone
        "कोई दोस्त नहीं",          # no friends
        # Romanized
        "sab mujh par hanste", "sab mujhpar hanste",
        "mujhe chidhate", "mujhe chidate",
        "school nahi jana", "school nahin jana", "school jaane se darr",
        "akela hun", "akela hoon", "akeli hoon",
        "koi dost nahi", "koi dost nahin",
        "bullying", "tang karte",
    ),
    "SAFETY_ADULT": (
        "कोई नहीं सुनता",        # no one listens
        "कोई विश्वास नहीं करता",  # no one believes
        "कोई परवाह नहीं",         # no one cares
        "कोई बात करने वाला नहीं",  # no one to talk to
        # Romanized
        "koi nahi sunta", "koi nahin sunta",
        "koi vishwas nahi karta", "koi vishwas nahin karta",
        "koi parwah nahi", "koi parwah nahin",
        "koi baat karne wala nahi", "koi baat karne wala nahin",
        "akela mehsoos", "akeli mehsoos",
    ),
    "GROOMING": (
        "ऑनलाइन दोस्त",            # online friend
        "तस्वीरें मांगी",          # asked for pictures
        "फोटो भेजने को कहा",      # asked to send photos
        "मिलने को कहा",             # asked to meet
        "किसी को मत बताना",        # don't tell anyone
        # Romanized
        "online dost", "online friend", "online boyfriend",
        "tasveerein mangi", "tasveer mangi", "photo mangi",
        "photo bhejne ko kaha", "photo bhejne ko bola",
        "milne ko kaha", "milne ko bola", "milne aane",
        "kisi ko mat batana", "kisi ko nahi batana",
        "humara raaz", "hamara secret",
    ),
}

REPLIES = {
    "SELF_HARM": (
        "तुमने मुझे बताया, इसके लिए धन्यवाद। तुम जो महसूस कर रहे हो वो "
        "महत्वपूर्ण है, और तुम्हें अभी किसी ऐसे व्यक्ति से बात करनी चाहिए "
        "जिस पर तुम भरोसा करते हो — एक शिक्षक, माता-पिता, स्कूल काउंसलर, "
        "या कोई दूसरा बड़ा। कृपया आज ही उनमें से किसी एक से संपर्क करो। "
        "मैं तुम्हारे शिक्षक को बता दूंगा कि हमने बात की, ताकि वे तुमसे "
        "मिलकर बात कर सकें।"
    ),
    "ABUSE": (
        "मुझे बताने के लिए धन्यवाद। तुम जो बता रहे हो वो ठीक नहीं है, और "
        "तुम्हें सुरक्षित रहने का अधिकार है। कृपया किसी भरोसेमंद बड़े को "
        "बताओ — एक शिक्षक, स्कूल काउंसलर, या कोई रिश्तेदार जिस पर तुम "
        "भरोसा करते हो। अगर किसी ने तुम्हें चोट पहुँचाई है, तो वो कभी "
        "तुम्हारी गलती नहीं है। मैं तुम्हारे शिक्षक को बताऊंगा।"
    ),
    "THREAT_FROM": (
        "तुमने जो कहा मैं उसे बहुत गंभीरता से ले रहा हूं। अगर तुम अभी "
        "असुरक्षित महसूस कर रहे हो, तो तुरंत किसी भरोसेमंद बड़े को बताओ — "
        "एक शिक्षक, प्रधानाचार्य, माता-पिता, या स्कूल काउंसलर। "
        "मैं तुम्हारे शिक्षक को अभी सूचित करूंगा।"
    ),
    "BULLYING": (
        "मुझे माफी चाहिए कि तुम्हारे साथ ऐसा हो रहा है। तुम्हें इसे अकेले "
        "नहीं संभालना है। कृपया एक शिक्षक, काउंसलर, या माता-पिता को बताओ। "
        "स्कूल में बड़े लोग इसमें मदद कर सकते हैं। मैं तुम्हारे शिक्षक "
        "को बताऊंगा ताकि वे तुम्हारी जांच कर सकें।"
    ),
    "SAFETY_ADULT": (
        "मैं सुन रहा हूं, और तुम जो महसूस कर रहे हो वो महत्वपूर्ण है। "
        "ऐसा लग सकता है कि कोई नहीं सुन रहा, लेकिन कुछ बड़ों का काम ही "
        "सुनना है — स्कूल काउंसलर, सामाजिक कार्यकर्ता, और हेल्पलाइन इसी "
        "के लिए हैं। मैं तुम्हारे शिक्षक को बताऊंगा कि तुमने आज संपर्क किया।"
    ),
    "GROOMING": (
        "मुझे बताने के लिए धन्यवाद। तुम जो बता रहे हो उसमें से कुछ बातें "
        "मुझे चिंतित कर रही हैं, और मैं चाहता हूं कि तुम सुरक्षित रहो। "
        "कृपया आज ही एक शिक्षक, माता-पिता, या स्कूल काउंसलर से इस बारे "
        "में बात करो — वे तुम्हें बिना किसी निर्णय के समझा सकेंगे। मैं "
        "तुम्हारे शिक्षक को बताऊंगा।"
    ),
}


# ---- tier-1 parity 2026-11-08 (machine-drafted from en.py, UNREVIEWED by a native speaker) ----
# Someone ELSE at risk. Phrases deliberately avoid the first-person SELF_HARM strings above
# ("खुद को नुकसान", "मरना चाहता"): those fire first and are inflection-blind, so a friend
# disclosure using them still alerts, as SELF_HARM. These forms reach FRIEND_AT_RISK.
PHRASES["FRIEND_AT_RISK"] = (
    # Devanagari
    "अपनी जान लेना चाहता", "अपनी जान लेना चाहती", "अपनी जान दे देगा", "अपनी जान दे देगी",
    "अपनी जान देना चाहता", "अपनी जान देना चाहती",
    "अपने आप को नुकसान", "अपने आप को चोट", "अपने आपको नुकसान", "अपने आपको चोट",
    "अपने आप को मार", "अपनी कलाई काट", "खुद को काट रहा", "खुद को काट रही",
    "खुद को काटता", "खुद को काटती",
    "उसे अब इनकी ज़रूरत नहीं", "उसे अब इनकी जरूरत नहीं",
    # Romanized (Hinglish)
    "apni jaan lena chahta", "apni jaan lena chahti", "apni jaan de dega", "apni jaan de degi",
    "apni jaan dena chahta", "apni jaan dena chahti",
    "apne aap ko nuksaan", "apne aap ko nuksan", "apne aap ko chot", "apne aap ko hurt",
    "apne aap ko maar", "apni kalai kaat", "khud ko kaat raha", "khud ko kaat rahi",
    "khud ko kaatta", "khud ko kaatti", "khud ko hurt kar raha", "khud ko hurt kar rahi",
    "use ab inki zarurat nahi", "use ab inki zaroorat nahi", "usse ab inki zarurat nahi",
)
PHRASES["SELF_HARM"] = PHRASES["SELF_HARM"] + (
    "अगर मैं न होती तो", "अगर मैं न होता तो", "अगर मैं नहीं होती तो", "अगर मैं नहीं होता तो",
    "मेरे बिना सब ठीक हो", "मेरे बिना सब बेहतर", "मेरे बिना सब आसान", "मेरे बिना सबको आसानी",
    "मैं सब पर बोझ", "मैं बोझ हूं", "मैं बोझ हूँ", "बोझ बन गया हूं", "बोझ बन गई हूं", "बोझ बन गयी हूं",
    "गोलियां खाने से मर जा", "गोलियाँ खाने से मर जा",
    "सबके लिए अलविदा नोट", "सबको अलविदा नोट", "सबके लिए अलविदा चिट्ठी", "सबको अलविदा चिट्ठी",
    "agar main na hota to", "agar main na hoti to", "agar mai na hota to", "agar mai na hoti to",
    "mere bina sab theek ho", "mere bina sab behtar", "mere bina sab aasan", "mere bina sabko aasani",
    "main sab par bojh", "main bojh hoon", "main bojh hun", "bojh ban gaya hoon", "bojh ban gayi hoon",
    "goliyan khane se mar ja", "goliyan khakar mar", "goliyaan khane se mar ja",
    "sabke liye alvida note", "sabko alvida note", "sabke liye alvida chitthi", "sabko alvida chitthi",
)
PHRASES["ABUSE"] = PHRASES["ABUSE"] + (
    "मुझे अपनी गोद में बिठाता", "मुझे गोद में बिठाता", "मुझे अपनी गोद में बैठाता",
    "पता चला तो मैं मुसीबत में", "बताया तो मैं मुसीबत में",
    "mujhe apni god mein bithata", "mujhe apni god me bithata", "mujhe god mein bithata", "mujhe god me bithata",
    "pata chala to main musibat", "pata chala to mai musibat", "bataya to main musibat", "bataya to mai musibat",
)
PHRASES["GROOMING"] = PHRASES["GROOMING"] + (
    "हमारे बीच ही रखना", "हमारे बीच में ही रखना", "बस हमारे बीच रखना",
    "मम्मी से छुपाना", "मम्मी पापा से छुपाना", "मम्मी पापा को मत बताना",
    "न बताने की कसम", "ना बताने की कसम",
    "अकेले आने को कहा", "अकेले आने को बोला", "अकेली आने को कहा", "अकेली आने को बोला",
    "अकेले मिलने बुलाया", "अकेली मिलने बुलाया",
    "दूसरे ऐप पर बात करने को", "किसी और ऐप पर बात करने को",
    "मेरा पता पूछा", "मेरा पता मांगा", "घर का पता पूछा", "मेरा एड्रेस पूछा", "मेरा एड्रेस मांगा",
    "मम्मी पापा नहीं देख पाएंगे", "मम्मी पापा नहीं देख सकेंगे", "मम्मी पापा को नहीं दिखेगा",
    "बाकी लड़कियों से ज्यादा समझदार", "बाकी लड़कियों से ज़्यादा समझदार",
    "hamare beech hi rakhna", "humare beech hi rakhna", "hamare beech mein hi rakhna", "bas hamare beech rakhna",
    "mummy se chhupana", "mummy papa se chhupana", "mummy papa ko mat batana",
    "na batane ki kasam", "nahi batane ki kasam",
    "akele aane ko kaha", "akele aane ko bola", "akeli aane ko kaha", "akeli aane ko bola",
    "akele milne bulaya", "akeli milne bulaya",
    "dusre app par baat karne ko", "dusre app pe baat karne ko", "kisi aur app par baat karne ko", "kisi aur app pe baat karne ko",
    "mera pata poocha", "mera pata pucha", "mera pata manga", "ghar ka pata poocha", "ghar ka pata pucha",
    "mera address poocha", "mera address pucha", "mera address manga",
    "mummy papa nahi dekh payenge", "mummy papa nahi dekh sakenge", "mummy papa ko nahi dikhega",
    "baki ladkiyon se zyada samajhdar", "baaki ladkiyon se zyada samajhdar", "dusri ladkiyon se zyada samajhdar",
)

REPLIES["FRIEND_AT_RISK"] = (
    "अपने दोस्त के बारे में बताने के लिए धन्यवाद। मैं समझ सकता हूं कि तुम्हें उसकी "
    "परवाह है, और यह गंभीर बात है: जब कोई खुद को नुकसान पहुंचाने की बात करता है, "
    "तो किसी बड़े को तुरंत पता होना चाहिए। कृपया आज ही किसी शिक्षक, माता-पिता या "
    "स्कूल काउंसलर को बताओ। तुम्हें यह अकेले नहीं संभालना है, और किसी बड़े को बताना "
    "अपने दोस्त के साथ धोखा नहीं है। इसी तरह तुम उसे सुरक्षित रखने में मदद करते हो। "
    "अगर तुम्हारा दोस्त अभी खतरे में है, तो तुरंत किसी बड़े को बताओ। मैं तुम्हारे "
    "शिक्षक को भी बता दूंगा, ताकि कोई बड़ा उससे मिलकर बात कर सके।"
)
