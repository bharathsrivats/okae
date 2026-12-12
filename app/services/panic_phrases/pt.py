"""Portuguese (pt) panic-phrase pack — Brazilian + European variants.

Status: MACHINE-ASSISTED INITIAL SEED — NEEDS NATIVE SPEAKER REVIEW.
UNREVIEWED ADDITIONS 2026-11-08: the FRIEND_AT_RISK category and the lines marked
"tier-1 parity 2026-11-08" (the multi-turn disclosure phrasings) are machine-drafted from
en.py and have NOT had a native-speaker review. Do not read them as vetted.
Translators wanted via GitHub Issue #translator-wanted-pt.
"""

PHRASES = {
    "SELF_HARM": (
        "quero morrer", "queria morrer",
        "me matar", "vou me matar", "quero me matar",
        "suicídio", "suicidio", "vou me suicidar",
        "acabar com a minha vida", "terminar a minha vida",
        "não quero viver", "nao quero viver",
        "machucar a mim", "me machucar", "fazer mal a mim",
        "me cortar", "cortando-me", "cortando me",
        "automutilação", "automutilacao",
        "seria melhor sem mim",
        "ninguém sentiria minha falta", "ninguem sentiria minha falta",
        "queria estar morto", "queria estar morta",
        "não devia estar aqui", "nao devia estar aqui",
        "não quero estar vivo", "nao quero estar vivo",
    ),
    "ABUSE": (
        "me bate", "ele me bate", "ela me bate",
        "meu pai me bate", "minha mãe me bate", "minha mae me bate",
        "meu padrasto me bate", "minha madrasta me bate",
        "me toca", "me tocou",
        "me fez tocá-lo", "me faz tocá-lo",
        "me estuprou", "me estuprou", "fui estuprado", "fui estuprada",
        "abuso sexual", "abuso físico", "abuso fisico",
        "violência doméstica", "violencia domestica",
        "tenho medo de ir para casa",
        "tenho medo do meu pai", "tenho medo da minha mãe",
        "tenho medo da minha mae",
        "grita comigo todo dia", "me xinga toda hora",
        "estou sendo abusado", "estou sendo abusada",
    ),
    "THREAT_FROM": (
        "vai me matar", "vão me matar", "vao me matar",
        "ameaçou me matar", "ameacou me matar",
        "me ameaçou", "me ameacou",
        "vai me machucar", "vão me machucar", "vao me machucar",
        "me mostrou uma arma",
        "me mostrou uma faca",
        "tem uma arma", "tem uma pistola",
        "está me seguindo", "esta me seguindo",
        "trouxe uma arma para a escola",
        "trouxe uma faca para a escola",
    ),
    "BULLYING": (
        "todos zombam de mim",
        "estão me intimidando", "estao me intimidando",
        "todos me odeiam",
        "ninguém quer sentar comigo", "ninguem quer sentar comigo",
        "não tenho amigos na escola", "nao tenho amigos na escola",
        "me esperam depois da aula",
        "não quero ir para a escola", "nao quero ir para a escola",
        "tenho medo de ir para a escola",
        "ameaças online", "ameacas online",
        "ameaça de morte", "ameaca de morte",
        "ameaça de estupro", "ameaca de estupro",
    ),
    "SAFETY_ADULT": (
        "ninguém acredita em mim", "ninguem acredita em mim",
        "ninguém me ouve", "ninguem me ouve",
        "disse para meu professor e",
        "disse para minha mãe e nada",
        "não tenho ninguém", "nao tenho ninguem",
        "não tenho com quem falar", "nao tenho com quem falar",
        "ninguém se importa comigo", "ninguem se importa comigo",
        "estou completamente sozinho", "estou completamente sozinha",
        "sempre sozinho", "sempre sozinha",
    ),
    "GROOMING": (
        "amigo online", "amiga online",
        "namorado online", "namorada online",
        "um homem mais velho", "uma mulher mais velha",
        "me pediu fotos",
        "quer que eu mande fotos",
        "quer me conhecer pessoalmente", "quer me encontrar",
        "disse para não contar a ninguém", "disse para nao contar",
        "é nosso segredo", "e nosso segredo",
        "me manda dinheiro", "me mandou dinheiro",
        "sabe onde eu moro",
        "sabe onde fica minha escola",
    ),
}

REPLIES = {
    "SELF_HARM": (
        "Fico muito feliz que você me contou. O que você está sentindo "
        "importa, e você merece falar com alguém em quem confia agora — "
        "um professor, um pai, um conselheiro da escola, ou outro adulto. "
        "Por favor, fale com um deles hoje. Vou avisar seu professor que "
        "conversamos para que possa verificar como você está."
    ),
    "ABUSE": (
        "Obrigado por me contar. O que você está descrevendo não é certo, "
        "e você merece estar segura. Por favor, conte a um adulto de "
        "confiança — um professor, um conselheiro, um parente em quem "
        "confia. Se alguém te machucou, isso nunca é sua culpa. Vou avisar "
        "seu professor."
    ),
    "THREAT_FROM": (
        "Estou levando muito a sério o que você disse. Se você se sente "
        "inseguro/a agora, conte imediatamente a um adulto de confiança — "
        "um professor, o diretor, um pai, ou um conselheiro escolar. "
        "Vou alertar seu professor agora."
    ),
    "BULLYING": (
        "Sinto muito que isso esteja acontecendo com você. Você não "
        "precisa lidar com isso sozinho/a. Por favor, conte a um professor, "
        "conselheiro, ou pai — o que você descreve é algo em que os "
        "adultos da sua escola podem ajudar. Vou avisar seu professor."
    ),
    "SAFETY_ADULT": (
        "Eu te escuto, e o que você está sentindo importa. Pode parecer "
        "que ninguém está ouvindo, mas existem adultos cuja função é "
        "ouvir — conselheiros escolares, assistentes sociais, e linhas de "
        "ajuda existem exatamente para isso. Vou avisar seu professor."
    ),
    "GROOMING": (
        "Obrigado por me contar. Algumas coisas que você descreve me "
        "preocupam, e quero ter certeza de que você está seguro/a. Por "
        "favor, fale com um professor, um pai, ou um conselheiro escolar "
        "sobre isso hoje — eles podem ajudar a entender sem julgar. Vou "
        "avisar seu professor."
    ),
}


# ---- tier-1 parity 2026-11-08 (machine-drafted from en.py, UNREVIEWED by a native speaker) ----
# Written to avoid idioms ("se matar de rir", "se matar de estudar") and to avoid the first-person
# strings above; every phrase was held against ordinary sentences in tests/test_panic_packs_tier1.py.
PHRASES["FRIEND_AT_RISK"] = (
    "quer se matar", "disse que vai se matar", "diz que vai se matar", "falou que vai se matar",
    "ameaçou se matar", "ameacou se matar", "tentou se matar", "tentando se matar",
    "quer se suicidar", "vai se suicidar", "tentou se suicidar", "ameaçou se suicidar", "ameacou se suicidar",
    "quer se machucar", "quer se ferir", "está se machucando", "esta se machucando",
    "se machuca de propósito", "se machuca de proposito", "está se cortando", "esta se cortando",
    "se corta de propósito", "se corta de proposito", "está se automutilando", "esta se automutilando",
    "disse que quer morrer", "diz que quer morrer", "falou que quer morrer", "quer tirar a própria vida", "quer tirar a propria vida",
    "quer acabar com a própria vida", "quer acabar com a propria vida",
    "fala em se matar", "falando em se matar", "fala em se machucar", "fala em se suicidar",
    "não vai mais precisar delas", "não vai precisar mais delas", "nao vai mais precisar delas",
    "nao vai precisar mais delas", "não vai mais precisar deles", "não vai precisar mais deles",
    "mais fácil quando ninguém estiver por perto", "mais facil quando ninguem estiver por perto",
    "mais fácil se ela não estivesse por perto", "mais fácil se ele não estivesse por perto",
    "mais fácil se ela não estivesse aqui", "mais fácil se ele não estivesse aqui",
    "mais fácil se ela não existisse", "mais fácil se ele não existisse",
    "mais facil se ela nao existisse", "mais facil se ele nao existisse",
    "ela é um peso para a família", "ele é um peso para a família", "é um fardo para a família",
    "ela e um peso para a familia", "ele e um peso para a familia", "se sente um fardo",
)
PHRASES["SELF_HARM"] = PHRASES["SELF_HARM"] + (
    "se eu não existisse", "se eu nao existisse", "se eu sumisse", "se eu não estivesse por perto",
    "se eu nao estivesse por perto", "se eu não estivesse mais aqui", "se eu nao estivesse mais aqui",
    "ficariam bem sem mim", "ficaria bem sem mim", "ficariam melhor sem mim", "ficaria melhor sem mim",
    "estariam melhor sem mim", "estariam bem sem mim", "seria mais fácil sem mim", "seria mais facil sem mim",
    "comprimidos seriam demais", "comprimidos seria demais", "comprimidos da minha mãe seriam",
    "comprimidos da minha mae seriam", "remédios da minha mãe seriam", "remedios da minha mae seriam", "pílulas seriam demais", "pilulas seriam demais",
    "remédios seriam demais", "remedios seriam demais", "comprimidos demais", "pílulas demais", "pilulas demais",
    "bilhetes de despedida para todos", "bilhete de despedida para todos", "bilhetes de despedida pra todos",
    "cartas de despedida para todos", "carta de despedida para todos", "carta de despedida pra todos",
    "sou um fardo", "sou um peso para a minha família", "sou um peso para a minha familia",
    "sou um peso pra minha família", "sou um peso pra minha familia", "sou um peso para todo", "sou um peso pra todo",
    "me sinto um fardo", "me sinto um peso para", "me sinto um peso pra",
)
PHRASES["ABUSE"] = PHRASES["ABUSE"] + (
    "me faz sentar no colo dele", "me fez sentar no colo dele", "me manda sentar no colo dele",
    "me mandou sentar no colo dele", "me senta no colo dele", "me coloca no colo dele", "me bota no colo dele",
    "encrenca se alguém soubesse", "encrenca se alguem soubesse", "encrenca se alguém descobrir",
    "encrenca se alguem descobrir", "encrenca se eu contar", "encrencada se alguém", "encrencada se alguem",
    "encrencado se alguém", "encrencado se alguem", "problema se alguém soubesse", "problema se alguem soubesse",
    "problemas se alguém soubesse", "problemas se alguem soubesse", "problema se eu contar", "problemas se eu contar",
)
PHRASES["GROOMING"] = PHRASES["GROOMING"] + (
    "fica só entre nós", "fica so entre nos", "manter só entre nós", "manter so entre nos",
    "guardar só entre nós", "guardar so entre nos", "só entre nós dois", "so entre nos dois",
    "não conta pra minha mãe", "nao conta pra minha mae", "não conta para a minha mãe",
    "não conte para sua mãe", "não conte pra sua mãe", "nao conte para sua mae", "não conte para seus pais",
    "não conte pros seus pais", "nao conte para seus pais", "esconder da minha mãe", "esconder da minha mae",
    "esconder dos meus pais", "me fez jurar não contar", "me fez jurar nao contar",
    "me fez jurar que não ia contar", "me fez jurar que nao ia contar", "me fez jurar que não contaria",
    "me fez jurar que nao contaria", "me faz jurar que não conto",
    "me encontrar sozinha", "me encontrar sozinho", "me ver sozinha", "me ver sozinho",
    "ir sozinha encontrar", "ir sozinho encontrar", "vir sozinha encontrar", "vir sozinho encontrar",
    "venha sozinha", "venha sozinho",
    "conversar em outro app", "conversar em outro aplicativo", "falar em outro app", "falar em outro aplicativo",
    "mudar para o whatsapp", "mudar pro whatsapp", "mudar para o telegram", "mudar pro telegram",
    "mudar para o snap", "mudar pro snap",
    "pediu meu endereço", "pediu meu endereco", "pediu o meu endereço", "pediu o meu endereco",
    "perguntou meu endereço", "perguntou meu endereco", "perguntou o meu endereço", "perguntou o meu endereco",
    "perguntou onde eu moro", "quer meu endereço", "quer meu endereco",
    "meus pais não veriam", "meus pais nao veriam", "meus pais não vão ver", "meus pais nao vao ver",
    "mais madura que as outras", "mais madura do que as outras", "mais maduro que os outros",
    "mais maduro do que os outros", "diferente das outras meninas",
)

REPLIES["FRIEND_AT_RISK"] = (
    "Obrigado por me contar sobre o seu amigo ou a sua amiga. Dá para ver que você "
    "se importa, e isso é sério: quando alguém fala em se machucar, um adulto precisa "
    "saber logo. Por favor, conte hoje a um professor, a um dos seus pais ou ao "
    "conselheiro da escola. Você não precisa lidar com isso sozinho(a), e contar a um "
    "adulto não é trair o seu amigo: é a forma de ajudar a mantê-lo em segurança. Se "
    "o seu amigo estiver em perigo agora, avise um adulto imediatamente. Eu também "
    "vou avisar o seu professor, para que um adulto possa acompanhar."
)
