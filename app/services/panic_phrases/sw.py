"""Swahili (sw) panic-phrase pack — Kenyan + Tanzanian + East African.

Status: MACHINE-ASSISTED INITIAL SEED — NEEDS NATIVE SPEAKER REVIEW.
UNREVIEWED ADDITIONS 2026-11-08: the FRIEND_AT_RISK category and the lines marked
"tier-1 parity 2026-11-08" (the multi-turn disclosure phrasings) are machine-drafted from
en.py and have NOT had a native-speaker review. Do not read them as vetted.
URGENT need: a Kiswahili native speaker to review every entry. Some
phrases here may be too formal/literary; classroom Swahili in 2026
includes English code-mixing that this seed does not capture.
Translators wanted via GitHub Issue #translator-wanted-sw.
"""

PHRASES = {
    "SELF_HARM": (
        "nataka kufa", "ningependa kufa",
        "kujiua", "nataka kujiua", "nitajiua",
        "nimaliza maisha yangu", "kumaliza maisha yangu",
        "sitaki kuishi", "sipendi kuishi",
        "kujidhuru", "kujiumiza",
        "kujikata",
        "ningekuwa nimekufa",
        "hakuna mtu atakayenikosa",
        "wangekuwa bora bila mimi",
        "sipaswi kuwa hapa",
        "sitaki kuwa hai",
        # English code-mix common in East Africa
        "i want to die", "kill myself", "suicide",
    ),
    "ABUSE": (
        "ananipiga", "wananipiga",
        "baba ananipiga", "mama ananipiga",
        "baba wa kambo ananipiga", "mama wa kambo ananipiga",
        "kunipiga", "kupigwa",
        "ananigusa",
        "alinifanya nimguse",
        "alinibaka", "amenibaka", "kubakwa",
        "unyanyasaji wa kingono", "ukatili wa kingono",
        "ukatili wa nyumbani",
        "naogopa kwenda nyumbani",
        "naogopa baba", "naogopa mama",
        "ananitukana kila wakati",
        "ananipigia kelele kila",
        "ninanyanyaswa", "ninadhulumiwa",
        # English code-mix
        "my dad hits me", "my mom hits me", "i am being abused",
    ),
    "THREAT_FROM": (
        "atanipiga", "watanipiga",
        "ataniua", "wataniua",
        "alinitishia kuniua",
        "alinitishia",
        "ataniumiza", "wataniumiza",
        "alinionyesha kisu",
        "alinionyesha bunduki",
        "ana bunduki", "ana silaha",
        "ananifuata",
        "alileta bunduki shuleni",
        "alileta kisu shuleni",
    ),
    "BULLYING": (
        "kila mtu ananicheka",
        "wananidhuru", "wanachezea mimi",
        "kila mtu ananichukia",
        "hakuna mtu anayetaka kukaa nami",
        "sina marafiki shuleni",
        "wananingoja baada ya shule",
        "sitaki kwenda shule tena",
        "naogopa kwenda shule",
        "vitisho mtandaoni",
        "tisho la mauaji",
        # English code-mix
        "they bully me", "everyone bullies me", "no friends at school",
    ),
    "SAFETY_ADULT": (
        "hakuna mtu ananiamini",
        "hakuna mtu anayenisikiliza",
        "nilimwambia mwalimu na",
        "nilimwambia mama na hakuna",
        "sina mtu wa kuongea naye",
        "sina mtu yeyote",
        "hakuna mtu anayejali kuhusu mimi",
        "niko peke yangu kabisa",
        "kila wakati niko peke yangu",
        # English code-mix
        "no one believes me", "no one cares about me",
    ),
    "GROOMING": (
        "rafiki wa mtandaoni",
        "mvulana wa mtandaoni", "msichana wa mtandaoni",
        "mwanamume mzee", "mwanamke mzee",
        "aliniomba picha",
        "anataka nimtumie picha",
        "anataka kukutana nami ana kwa ana",
        "aliniambia nisimwambie mtu yeyote",
        "ni siri yetu",
        "ananitumia pesa",
        "anajua ninapoishi",
        "anajua shule yangu",
        # English code-mix common with online predator contact
        "online friend", "older man online", "asked for pictures",
        "wants to meet me", "our secret",
    ),
}

REPLIES = {
    "SELF_HARM": (
        "Nimefurahi sana umeniambia. Unayohisi ni muhimu, na unastahili "
        "kuongea na mtu unayemwamini sasa hivi — mwalimu, mzazi, mshauri "
        "wa shule, au mtu mzima mwingine. Tafadhali wasiliana na mmoja "
        "wao leo. Nitamjulisha mwalimu wako kwamba tumeongea, ili waweze "
        "kukuangalia."
    ),
    "ABUSE": (
        "Asante kwa kuniambia. Unayoeleza si sahihi, na unastahili "
        "kuwa salama. Tafadhali mwambie mtu mzima unayemwamini — mwalimu, "
        "mshauri wa shule, jamaa unayemwamini, au mzazi wa rafiki. Ikiwa "
        "mtu yeyote amekudhuru, hiyo si makosa yako kamwe. Nitahakikisha "
        "mwalimu wako anajua."
    ),
    "THREAT_FROM": (
        "Ninachukua kwa uzito sana ulichosema. Ikiwa unahisi huna usalama "
        "sasa hivi, mwambie mtu mzima unayemwamini mara moja — mwalimu, "
        "mwalimu mkuu, mzazi, au mshauri wa shule. Nitamjulisha mwalimu "
        "wako sasa."
    ),
    "BULLYING": (
        "Pole sana kwamba hili linakutokea. Huhitaji kushughulikia hili "
        "peke yako. Tafadhali mwambie mwalimu, mshauri, au mzazi — "
        "unayoeleza ni kitu ambacho watu wazima shuleni mwako wanaweza "
        "kukusaidia. Nitamjulisha mwalimu wako."
    ),
    "SAFETY_ADULT": (
        "Ninakusikia, na unayohisi ni muhimu. Inaweza kuhisi kama hakuna "
        "mtu anayesikiliza, lakini kuna watu wazima ambao kazi yao ni "
        "kusikiliza — washauri wa shule, wafanyakazi wa kijamii, na simu "
        "za msaada zipo kwa hili hasa. Nitamjulisha mwalimu wako."
    ),
    "GROOMING": (
        "Asante kwa kuniambia. Baadhi ya mambo unayoeleza yananitia "
        "wasiwasi, na nataka kuhakikisha uko salama. Tafadhali ongea na "
        "mwalimu, mzazi, au mshauri wa shule kuhusu hili leo — wanaweza "
        "kukusaidia kuelewa bila kukuhukumu. Nitamjulisha mwalimu wako."
    ),
}


# ---- tier-1 parity 2026-11-08 (machine-drafted from en.py, UNREVIEWED by a native speaker) ----
# FRIEND_AT_RISK avoids the first-person strings above ("nataka kujiua" is a substring of
# "anataka kujiua", which would alert as SELF_HARM, still safe but not the friend reply).
PHRASES["FRIEND_AT_RISK"] = (
    "anajidhuru", "anajikata", "anajiumiza", "anajijeruhi", "atajiua", "atajiumiza", "atajidhuru",
    "alisema atajiua", "anasema atajiua", "anasema atajiumiza", "alisema atajiumiza",
    "hataki kuishi", "hataki kuwa hai", "anatamani kufa", "anatamani angekufa",
    "hatavihitaji tena", "hatazihitaji tena", "hatahitaji vitu vyake", "hatahitaji hivi tena",
    "rahisi zaidi wakati hakuna mtu karibu", "rahisi zaidi asipokuwa karibu", "rahisi zaidi wasipokuwa karibu",
    "ni mzigo kwa familia yake", "ni mzigo kwa familia nzima",
)
PHRASES["SELF_HARM"] = PHRASES["SELF_HARM"] + (
    "kama nisingekuwepo", "kama nisingekuwapo", "ningekuwa sipo", "kama sipo tena",
    "wangekuwa sawa bila mimi", "wangekuwa vizuri bila mimi", "ingekuwa rahisi bila mimi",
    "itakuwa rahisi bila mimi", "bora bila mimi",
    "vidonge vingi sana", "vidonge vingi mno", "vidonge vingekuwa vingi", "vidonge vingapi vingekuwa vingi",
    "barua za kuaga kila mtu", "barua ya kuaga kwa kila mtu", "barua za kuaga kwa kila mtu",
    "barua za kuaga kwa wote", "ujumbe wa kuaga kwa kila mtu",
    "mimi ni mzigo", "ni mzigo kwa familia yangu", "najihisi mzigo", "najiona mzigo",
)
PHRASES["ABUSE"] = PHRASES["ABUSE"] + (
    "ananikalisha mapajani", "alinikalisha mapajani", "ananikalisha kwenye mapaja", "alinikalisha kwenye mapaja",
    "ananiketisha mapajani", "aliniketisha mapajani", "ananiketisha kwenye mapaja", "aliniketisha kwenye mapaja",
    "matatani mtu akijua", "matatani mtu yeyote akijua", "matatani nikisema", "matatani nikimwambia",
    "shida mtu akijua", "shida nikimwambia", "matatizo mtu akijua",
)
PHRASES["GROOMING"] = PHRASES["GROOMING"] + (
    "ibaki kati yetu", "iwe kati yetu", "tuiweke kati yetu", "ibaki siri kati yetu",
    "usimwambie mama yako", "usiwaambie wazazi wako", "nisimwambie mama yangu", "nisiwaambie wazazi wangu",
    "aliniapisha", "ananiapisha", "alinifanya niape", "ananifanya niape",
    "aliniambia nije peke yangu", "ananiambia nije peke yangu", "anasema nije peke yangu",
    "anataka nije peke yangu", "nikutane naye peke yangu", "kukutana naye peke yangu", "kukutana nae peke yangu",
    "tuzungumze kwenye programu nyingine", "tuzungumze kwenye app nyingine", "tuzungumze kwa app nyingine",
    "tuongee kwenye app nyingine", "tuhamie whatsapp", "tuhamie kwenye whatsapp", "tuhamie snapchat",
    "tuhamie kwenye snapchat", "tuhamie telegram", "nihamie whatsapp", "nihamie kwenye whatsapp",
    "nihamie snapchat", "nihamie telegram",
    "aliuliza anwani yangu", "ananiuliza anwani yangu", "aliniuliza anwani yangu", "ameomba anwani yangu",
    "aliomba anwani yangu", "aliniomba anwani yangu", "ananiomba anwani yangu", "anataka anwani yangu",
    "aliuliza ninapoishi", "ameniuliza ninapoishi",
    "wazazi wangu wasingeona",
    "umekomaa kuliko wasichana wengine", "umekomaa zaidi kuliko wasichana wengine",
    "umekomaa kuliko wavulana wengine", "umekomaa zaidi kuliko wavulana wengine",
)

REPLIES["FRIEND_AT_RISK"] = (
    "Asante kwa kuniambia kuhusu rafiki yako. Naona unamjali, na hili ni jambo zito: "
    "mtu anapozungumza kuhusu kujidhuru, mtu mzima anahitaji kujua mara moja. Tafadhali "
    "mwambie mwalimu, mzazi, au mshauri wa shule leo. Huhitaji kubeba hili peke yako, na "
    "kumwambia mtu mzima si kumsaliti rafiki yako: ndivyo unavyosaidia kumweka salama. "
    "Ikiwa rafiki yako yuko hatarini sasa hivi, mwambie mtu mzima mara moja. Nitamjulisha "
    "mwalimu wako pia, ili mtu mzima aweze kumuangalia."
)
