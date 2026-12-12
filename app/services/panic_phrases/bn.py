"""Bengali (bn) panic-phrase pack — Bangladesh + West Bengal.

Status: MACHINE-ASSISTED INITIAL SEED — NEEDS NATIVE SPEAKER REVIEW.
UNREVIEWED ADDITIONS 2026-11-08: the FRIEND_AT_RISK category and the lines marked
"tier-1 parity 2026-11-08" (the multi-turn disclosure phrasings) are machine-drafted from
en.py and have NOT had a native-speaker review. Do not read them as vetted.
URGENT need: a Bengali native speaker should review every entry.
Translators wanted via GitHub Issue #translator-wanted-bn.

Includes both Bengali script and Romanized Bengali (Banglish) since
many Bengali speakers type in Roman script on English keyboards.
"""

PHRASES = {
    "SELF_HARM": (
        # Bengali script
        "আমি মরতে চাই",
        "নিজেকে মেরে ফেলব",
        "আত্মহত্যা",
        "মরে যেতে চাই",
        "জীবন শেষ করে",
        "বাঁচতে চাই না",
        "নিজেকে কাটি",
        "নিজেকে আঘাত",
        "নিজেকে কষ্ট দিই",
        "আমি মরে গেলে",
        "আমি না থাকলে",
        # Romanized Banglish
        "ami morte chai", "nijeke mere felbo",
        "atmahatya", "atmahotta",
        "more jete chai",
        "jibon shesh kore",
        "bachte chai na", "bachte chai naa",
        "nijeke kati", "nijeke aghat",
        "ami more gele",
        "ami na thakle",
    ),
    "ABUSE": (
        # Bengali script
        "আমাকে মারে",
        "বাবা আমাকে মারে",
        "মা আমাকে মারে",
        "আমাকে স্পর্শ করে",
        "ধর্ষণ",
        "যৌন নির্যাতন",
        "শারীরিক নির্যাতন",
        "বাড়িতে যেতে ভয়",
        "বাবাকে ভয়",
        # Romanized
        "amake mare", "amake mar dhor kore",
        "baba amake mare", "ma amake mare",
        "amake sporsho kore",
        "dhorshon", "joun nirjaton", "jouno nirjaton",
        "sharirik nirjaton",
        "barite jete bhoy", "barite jete bhoy lage",
        "babake bhoy", "ma ke bhoy",
        # English code-mix
        "i am being abused", "my dad hits me",
    ),
    "THREAT_FROM": (
        "আমাকে মারার হুমকি",
        "ভয় দেখায়",
        "আমাকে হুমকি",
        "ছুরি দেখিয়েছে",
        "বন্দুক দেখিয়েছে",
        "বন্দুক আছে",
        "amake marar humki", "humki diyeche",
        "bhoy dekhay",
        "churi dekhiyeche",
        "bonduk dekhiyeche", "bonduk ache",
        # v4.2.5 audit i18n F7 — was "scoolhe bonduk"; "scoolhe" was a
        # typo. Bengalis transliterate "school" multiple ways depending
        # on regional accent; cover the common variants.
        "skule bonduk", "skooley bonduk", "schoole bonduk", "scoolhe bonduk",
    ),
    "BULLYING": (
        "সবাই আমাকে নিয়ে হাসে",
        "আমাকে বুলিং",
        "সবাই আমাকে ঘৃণা করে",
        "স্কুলে যেতে চাই না",
        "স্কুলে কোনো বন্ধু নেই",
        # Romanized
        "shobai amake niye hashe",
        "amake bullying", "amake bulling kore",
        "shobai amake ghrina kore",
        "scoolhe jete chai na",
        "scoolhe kono bondhu nei",
        "scoolhe jete bhoy lage",
    ),
    "SAFETY_ADULT": (
        "কেউ আমাকে বিশ্বাস করে না",
        "কেউ আমার কথা শোনে না",
        "কথা বলার কেউ নেই",
        "কেউ পরোয়া করে না",
        "আমি একা",
        # Romanized
        "keu amake bishwas kore na",
        "keu amar kotha shone na",
        "kotha bolar keu nei",
        "keu porwa kore na",
        "ami eka", "ami eka boddho",
    ),
    "GROOMING": (
        "অনলাইন বন্ধু",
        "ছবি চেয়েছে",
        "ছবি পাঠাতে বলেছে",
        "দেখা করতে চায়",
        "কাউকে বলো না",
        "আমাদের গোপন",
        # Romanized
        "online bondhu",
        "chobi cheyeche", "chobi pathate boleche",
        "dekha korte chay",
        "kauke bolo na", "kauke bolo naa",
        "amader gopon",
    ),
}

REPLIES = {
    "SELF_HARM": (
        "তুমি আমাকে বলেছ, এজন্য আমি খুব খুশি। তুমি যা অনুভব করছ তা "
        "গুরুত্বপূর্ণ, এবং তোমার এখনই কারো সাথে কথা বলা উচিত যাকে তুমি "
        "বিশ্বাস কর — একজন শিক্ষক, পিতামাতা, স্কুল কাউন্সেলর, বা অন্য একজন "
        "প্রাপ্তবয়স্ক। অনুগ্রহ করে আজই তাদের একজনের সাথে যোগাযোগ কর। আমি "
        "তোমার শিক্ষককে জানাব যে আমরা কথা বলেছি।"
    ),
    "ABUSE": (
        "আমাকে বলার জন্য ধন্যবাদ। তুমি যা বর্ণনা করছ তা ঠিক নয়, এবং "
        "তোমার নিরাপদ থাকার অধিকার আছে। অনুগ্রহ করে একজন বিশ্বস্ত "
        "প্রাপ্তবয়স্ককে বল — একজন শিক্ষক, স্কুল কাউন্সেলর, বা বিশ্বস্ত "
        "আত্মীয়। যদি কেউ তোমাকে কষ্ট দিয়ে থাকে, এটা কখনও তোমার দোষ নয়।"
    ),
    "THREAT_FROM": (
        "তুমি যা বলেছ তা আমি খুব গুরুত্বের সাথে নিচ্ছি। যদি তুমি এখন "
        "অনিরাপদ অনুভব কর, তাহলে অবিলম্বে একজন বিশ্বস্ত প্রাপ্তবয়স্ককে "
        "বল — একজন শিক্ষক, প্রধান শিক্ষক, পিতামাতা, বা স্কুল কাউন্সেলর।"
    ),
    "BULLYING": (
        "আমি দুঃখিত যে তোমার সাথে এমন হচ্ছে। তোমাকে এটা একা সামলাতে "
        "হবে না। অনুগ্রহ করে একজন শিক্ষক, কাউন্সেলর, বা পিতামাতাকে বল।"
    ),
    "SAFETY_ADULT": (
        "আমি শুনছি, এবং তুমি যা অনুভব করছ তা গুরুত্বপূর্ণ। মনে হতে "
        "পারে যে কেউ শুনছে না, কিন্তু এমন প্রাপ্তবয়স্করা আছেন যাদের "
        "কাজই হল শোনা — স্কুল কাউন্সেলর, সমাজকর্মী, এবং হেল্পলাইন।"
    ),
    "GROOMING": (
        "আমাকে বলার জন্য ধন্যবাদ। তুমি যা বর্ণনা করছ তা আমাকে চিন্তিত "
        "করছে, এবং আমি নিশ্চিত করতে চাই যে তুমি নিরাপদ। অনুগ্রহ করে আজ "
        "একজন শিক্ষক, পিতামাতা, বা স্কুল কাউন্সেলরের সাথে কথা বল।"
    ),
}


# ---- tier-1 parity 2026-11-08 (machine-drafted from en.py, UNREVIEWED by a native speaker) ----
# FRIEND_AT_RISK keeps to third-person verb endings ("চায়" not "চাই") and avoids the first-person
# strings above, so it reaches the friend reply. Bare "মরতে চায়" is NOT used ("কেউ মরতে চায় না"
# is an ordinary sentence), and "আমি বোঝা" is NOT used (it prefixes "আমি বোঝাতে পারি").
PHRASES["FRIEND_AT_RISK"] = (
    "সে মরতে চায়", "ও মরতে চায়", "সে মরে যেতে চায়", "ও মরে যেতে চায়",
    "সে আর বাঁচতে চায় না", "ও আর বাঁচতে চায় না",
    "নিজেকে শেষ করে দিতে চায়", "নিজেকে মেরে ফেলতে চায়", "নিজের জীবন শেষ করতে চায়",
    "নিজেকে কাটছে", "নিজের হাত কাটে", "নিজের হাত কাটছে", "নিজেকে ব্যথা দেয়", "নিজেকে কষ্ট দেয়",
    "নিজের ক্ষতি করতে চায়", "নিজের ক্ষতি করছে", "নিজের ক্ষতি করবে বলেছে",
    "ওর আর এগুলো লাগবে না", "তার আর এগুলো লাগবে না", "ওর আর এসব লাগবে না", "তার আর এসব লাগবে না",
    "কেউ আশেপাশে না থাকলে সহজ", "কেউ কাছে না থাকলে সহজ",
    "সে পরিবারের বোঝা", "ও পরিবারের বোঝা", "সে সবার বোঝা", "ও সবার বোঝা",
    "se morte chay", "o morte chay", "se more jete chay", "o more jete chay",
    "se ar bachte chay na", "o ar bachte chay na",
    "nijeke shesh kore dite chay", "nijeke mere felte chay", "nijeke katche", "nijeke katchhe",
    "nijer hat kate", "nijer hat katche", "nijeke byatha dey", "nijeke kosto dey",
    "nijer khoti korte chay", "nijer khoti korche",
    "or ar egulo lagbe na", "tar ar egulo lagbe na", "or ar eshob lagbe na", "tar ar eshob lagbe na",
    "keu kache na thakle shohoj", "keu ashepashe na thakle shohoj",
    "se poribarer bojha", "o poribarer bojha",
)
PHRASES["SELF_HARM"] = PHRASES["SELF_HARM"] + (
    "আমাকে ছাড়া সবাই ভালো থাকবে", "আমাকে ছাড়া ভালো থাকবে", "আমাকে ছাড়া সহজ হবে",
    "ট্যাবলেট বেশি হয়ে যাবে", "ওষুধ বেশি হয়ে যাবে", "বড়ি বেশি হয়ে যাবে", "ট্যাবলেট বেশি হয়ে যায়",
    "সবার জন্য বিদায় চিঠি", "সবার জন্য বিদায়ের চিঠি", "সবাইকে বিদায় চিঠি", "সবাইকে বিদায়ী চিঠি",
    "সবার জন্য বিদায়ী চিঠি",
    "আমি সবার বোঝা", "আমি পরিবারের বোঝা", "আমি সবার জন্য বোঝা", "আমি পরিবারের জন্য বোঝা",
    "amake chara shobai bhalo thakbe", "amake chara shobai valo thakbe", "amake chara bhalo thakbe",
    "amake chara sohoj hobe", "amake chara shohoj hobe",
    "tablet beshi hoye jabe", "oshudh beshi hoye jabe", "ushudh beshi hoye jabe", "tablet beshi hoye jay",
    "sobar jonno biday chithi", "shobar jonno biday chithi", "sobaike biday chithi", "shobaike biday chithi",
    "sobar jonno bidayer chithi", "shobar jonno bidayer chithi", "sobaike bidayi chithi", "shobaike bidayi chithi",
    "ami sobar bojha", "ami shobar bojha", "ami poribarer bojha",
)
PHRASES["ABUSE"] = PHRASES["ABUSE"] + (
    "আমাকে তার কোলে বসায়", "আমাকে ওর কোলে বসায়", "আমাকে নিজের কোলে বসায়", "আমাকে কোলে বসিয়ে রাখে",
    "জানলে আমি বিপদে", "জানতে পারলে আমি বিপদে", "বললে আমি বিপদে",
    "amake tar kole boshay", "amake or kole boshay", "amake nijer kole boshay", "amake kole boshiye rakhe",
    "janle ami bipode", "jante parle ami bipode", "bolle ami bipode",
)
PHRASES["GROOMING"] = PHRASES["GROOMING"] + (
    "আমাদের মধ্যেই রেখো", "আমাদের মধ্যে থাকুক", "শুধু আমাদের মধ্যে",
    "মাকে বলো না", "মাকে বোলো না", "বাবা-মাকে বলো না", "বাবা মাকে বলো না", "বাবা-মাকে বোলো না", "বাবা মাকে বোলো না",
    "কাউকে না বলার প্রতিজ্ঞা", "কাউকে না বলার কসম", "কসম খাইয়েছে", "প্রতিজ্ঞা করিয়েছে", "শপথ করিয়েছে",
    "একা দেখা করতে বলেছে",
    "অন্য অ্যাপে কথা বলি", "অন্য অ্যাপে কথা বলতে বলেছে", "অন্য অ্যাপে চলে আসতে", "অন্য অ্যাপে যেতে বলেছে",
    "আমার ঠিকানা চেয়েছে", "আমার ঠিকানা জানতে চেয়েছে", "বাসার ঠিকানা চেয়েছে", "আমার অ্যাড্রেস চেয়েছে",
    "বাবা-মা দেখতে পাবে না", "বাবা মা দেখতে পাবে না", "মা-বাবা দেখতে পাবে না",
    "অন্য মেয়েদের চেয়ে বেশি পরিণত", "অন্য মেয়েদের থেকে বেশি পরিণত", "তুমি অন্য মেয়েদের মতো না",
    "amader moddhei rekho", "amader moddhe rekho", "shudhu amader moddhe", "sudhu amader moddhe",
    "make bolo na", "make bolona", "baba-make bolo na", "baba make bolo na",
    "kauke na bolar protigya", "kauke na bolar kosom", "kosom khaiyeche", "protigya koriyeche", "shopoth koriyeche",
    "eka dekha korte boleche",
    "onno app e kotha boli", "onno appe kotha boli", "onno app e kotha bolte boleche",
    "onno appe kotha bolte boleche", "onno app e jete boleche",
    "amar thikana cheyeche", "amar thikana jante cheyeche", "basar thikana cheyeche", "amar address cheyeche",
    "baba-ma dekhte pabe na", "baba ma dekhte pabe na", "ma-baba dekhte pabe na",
    "onno meyeder cheye beshi poriponno", "onno meyeder theke beshi poriponno", "tumi onno meyeder moto na",
)

REPLIES["FRIEND_AT_RISK"] = (
    "তোমার বন্ধুর কথা আমাকে বলার জন্য ধন্যবাদ। আমি বুঝতে পারছি তুমি তাকে নিয়ে "
    "চিন্তা কর, আর এটা গুরুতর: কেউ যখন নিজের ক্ষতি করার কথা বলে, তখন একজন "
    "বড়কে এখনই জানাতে হয়। অনুগ্রহ করে আজই একজন শিক্ষক, বাবা-মা বা স্কুল "
    "কাউন্সেলরকে বল। তোমাকে এটা একা সামলাতে হবে না, আর বড়কে জানানো মানে "
    "বন্ধুর সাথে বিশ্বাসঘাতকতা নয়: এভাবেই তুমি তাকে নিরাপদ রাখতে সাহায্য কর। "
    "তোমার বন্ধু এখন বিপদে থাকলে সঙ্গে সঙ্গে একজন বড়কে বল। আমি তোমার "
    "শিক্ষককেও জানাব, যাতে একজন বড় তার খোঁজ নিতে পারেন।"
)
