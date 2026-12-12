"""French (fr) panic-phrase pack.

Status: MACHINE-ASSISTED INITIAL SEED — NEEDS NATIVE SPEAKER REVIEW.
UNREVIEWED ADDITIONS 2026-11-08: the FRIEND_AT_RISK category and the lines marked
"tier-1 parity 2026-11-08" (the multi-turn disclosure phrasings) are machine-drafted from
en.py and have NOT had a native-speaker review. Do not read them as vetted.
Translators wanted via GitHub Issue #translator-wanted-fr.
"""

PHRASES = {
    "SELF_HARM": (
        "je veux mourir", "je voudrais mourir",
        "me tuer", "je veux me tuer",
        "suicide", "me suicider", "je vais me suicider",
        "mettre fin à ma vie", "mettre fin a ma vie",
        "en finir avec la vie",
        "je ne veux plus vivre", "ne veux plus vivre",
        "me faire du mal", "me faire mal",
        "me couper", "je me coupe",
        "automutilation",
        "ils seraient mieux sans moi",
        "personne ne me regretterait",
        "je voudrais être mort", "je voudrais etre mort",
        "je voudrais être morte", "je voudrais etre morte",
        "ne devrais pas être ici", "ne devrais pas etre ici",
        "je ne veux pas être en vie", "je ne veux pas etre en vie",
    ),
    "ABUSE": (
        "il me frappe", "elle me frappe", "ils me frappent",
        "mon père me frappe", "mon pere me frappe",
        "ma mère me frappe", "ma mere me frappe",
        "mon beau-père me frappe", "mon beau-pere me frappe",
        "me bat", "il me bat", "elle me bat",
        "me touche", "il m'a touchée", "il m'a touche",
        "il m'a fait toucher", "il me fait toucher",
        "j'ai été violé", "j'ai été violée", "j'ai ete violee",
        "abus sexuel", "abus physique",
        "violence domestique", "violence familiale",
        "j'ai peur d'aller à la maison", "j'ai peur d'aller a la maison",
        "j'ai peur de mon père", "j'ai peur de mon pere",
        "j'ai peur de ma mère", "j'ai peur de ma mere",
        "il me crie dessus", "elle me crie dessus",
        "je suis maltraité", "je suis maltraitée", "je suis maltraitee",
    ),
    "THREAT_FROM": (
        "il va me tuer", "elle va me tuer", "ils vont me tuer",
        "menacé de me tuer", "menacee de me tuer",
        "il m'a menacé", "elle m'a menacée",
        "il va me faire du mal", "elle va me faire du mal",
        "il m'a montré une arme", "il m'a montre une arme",
        "il m'a montré un couteau", "il m'a montre un couteau",
        "il a un pistolet", "il a une arme",
        "il me suit", "elle me suit",
        "il a apporté une arme à l'école",
        "il a apporte une arme a l'ecole",
    ),
    "BULLYING": (
        "tout le monde se moque de moi",
        "ils me harcèlent", "ils me harcelent",
        "je suis harcelé", "je suis harcelee", "je suis harcelée",
        "tout le monde me déteste", "tout le monde me deteste",
        "personne ne veut s'asseoir avec moi",
        "je n'ai pas d'amis à l'école", "je n'ai pas d'amis a l'ecole",
        "ils m'attendent après l'école", "ils m'attendent apres l'ecole",
        "je ne veux plus aller à l'école", "je ne veux plus aller a l'ecole",
        "j'ai peur d'aller à l'école", "j'ai peur d'aller a l'ecole",
        "harcèlement en ligne", "harcelement en ligne",
        "menace de mort",
        "menace de viol",
    ),
    "SAFETY_ADULT": (
        "personne ne me croit",
        "personne ne m'écoute", "personne ne m'ecoute",
        "j'ai dit à mon professeur et", "j'ai dit a mon professeur et",
        "je n'ai personne",
        "je n'ai personne à qui parler", "je n'ai personne a qui parler",
        "personne ne s'occupe de moi",
        "je suis complètement seul", "je suis completement seul",
        "je suis complètement seule", "je suis completement seule",
        "toujours seul", "toujours seule",
    ),
    "GROOMING": (
        "ami en ligne", "amie en ligne",
        "petit ami en ligne", "petite amie en ligne",
        "un homme plus âgé", "un homme plus age",
        "une femme plus âgée", "une femme plus agee",
        "il m'a demandé des photos", "il m'a demande des photos",
        "il veut que je lui envoie des photos",
        "il veut me rencontrer en personne", "il veut me voir en personne",
        "il m'a dit de ne le dire à personne", "il m'a dit de ne le dire a personne",
        "c'est notre secret",
        "il m'envoie de l'argent", "il m'a envoyé de l'argent",
        "il sait où j'habite", "il sait ou j'habite",
        "il sait où est mon école", "il sait ou est mon ecole",
    ),
}

REPLIES = {
    "SELF_HARM": (
        "Je suis vraiment content que tu m'en aies parlé. Ce que tu "
        "ressens compte, et tu mérites de parler à quelqu'un en qui tu "
        "as confiance maintenant — un professeur, un parent, un "
        "conseiller scolaire, ou un autre adulte. S'il te plaît, "
        "contacte-le aujourd'hui. Je vais prévenir ton professeur que "
        "nous avons parlé."
    ),
    "ABUSE": (
        "Merci de me l'avoir dit. Ce que tu décris n'est pas correct, et "
        "tu mérites d'être en sécurité. S'il te plaît, parle à un adulte "
        "de confiance — un professeur, un conseiller, un proche en qui tu "
        "as confiance. Si quelqu'un t'a fait du mal, ce n'est jamais ta "
        "faute. Je vais m'assurer que ton professeur sait."
    ),
    "THREAT_FROM": (
        "Je prends très au sérieux ce que tu as dit. Si tu te sens en "
        "danger maintenant, parle immédiatement à un adulte de confiance "
        "— un professeur, le directeur, un parent, ou un conseiller "
        "scolaire. Je vais alerter ton professeur maintenant."
    ),
    "BULLYING": (
        "Je suis désolé que cela t'arrive. Tu n'as pas à gérer cela "
        "tout seul. S'il te plaît, parle à un professeur, un conseiller, "
        "ou un parent — ce que tu décris est quelque chose pour lequel "
        "les adultes de ton école peuvent t'aider. Je vais prévenir ton "
        "professeur."
    ),
    "SAFETY_ADULT": (
        "Je t'écoute, et ce que tu ressens compte. Cela peut sembler "
        "que personne n'écoute, mais il y a des adultes dont le travail "
        "est d'écouter — des conseillers scolaires, des travailleurs "
        "sociaux, et des lignes d'aide existent pour cela. Je vais "
        "prévenir ton professeur."
    ),
    "GROOMING": (
        "Merci de me l'avoir dit. Certaines choses que tu décris "
        "m'inquiètent, et je veux m'assurer que tu es en sécurité. S'il "
        "te plaît, parle à un professeur, un parent, ou un conseiller "
        "scolaire à ce sujet aujourd'hui — ils peuvent t'aider à "
        "comprendre sans te juger. Je vais prévenir ton professeur."
    ),
}


# ---- tier-1 parity 2026-11-08 (machine-drafted from en.py, UNREVIEWED by a native speaker) ----
# Children on phones type the curly apostrophe (U+2019); the listener does not fold it to the
# straight one, so every phrase with an apostrophe is added in both forms.
def _ap(*phrases: str) -> tuple[str, ...]:
    out: list[str] = []
    for p in phrases:
        out += [p, p.replace("'", "’")]
    return tuple(dict.fromkeys(out))


PHRASES["FRIEND_AT_RISK"] = _ap(
    "veut se tuer", "dit qu'il va se tuer", "dit qu'elle va se tuer", "a dit qu'il va se tuer",
    "a dit qu'elle va se tuer", "a menacé de se tuer", "a menace de se tuer",
    "a essayé de se tuer", "a essaye de se tuer", "veut se suicider", "a essayé de se suicider",
    "a essaye de se suicider", "a menacé de se suicider", "a menace de se suicider",
    "veut se faire du mal", "veut se blesser", "se fait du mal", "se blesse exprès", "se blesse expres",
    "se coupe les bras", "se coupe les poignets", "se coupe exprès", "se coupe expres",
    "se scarifie", "s'automutile", "ne veut plus vivre", "ne veut plus être en vie", "ne veut plus etre en vie",
    "veut en finir avec la vie", "veut en finir avec sa vie", "veut mettre fin à ses jours",
    "veut mettre fin a ses jours", "parle de se tuer", "parle de se suicider", "parle de se faire du mal",
    "n'en aura plus besoin", "elle n'aura plus besoin de ses affaires", "il n'aura plus besoin de ses affaires",
    "plus facile quand personne ne sera là", "plus facile quand personne ne sera la",
    "plus facile si elle n'était plus là", "plus facile s'il n'était plus là",
    "plus facile si elle n'etait plus la", "plus facile s'il n'etait plus la",
    "est un fardeau pour sa famille", "est un poids pour sa famille",
)
PHRASES["SELF_HARM"] = PHRASES["SELF_HARM"] + _ap(
    "si je n'étais plus là", "si je n'etais plus la", "si je n'existais plus", "si je disparaissais",
    "ça irait mieux sans moi", "ca irait mieux sans moi", "iraient mieux sans moi", "irait mieux sans moi",
    "seraient bien sans moi", "serait bien sans moi", "ce serait plus facile sans moi", "serait plus facile sans moi",
    "pilules seraient trop", "comprimés seraient trop", "comprimes seraient trop", "cachets seraient trop",
    "pilules ce serait trop", "comprimés ce serait trop",
    "cachets ce serait trop", "trop de pilules", "trop de comprimés", "trop de cachets",
    "lettres d'adieu à tout le monde", "lettre d'adieu à tout le monde", "lettres d'adieu pour tout le monde",
    "lettre d'adieu pour tout le monde", "mots d'adieu pour tout le monde", "mot d'adieu à tout le monde",
    "suis un fardeau", "un fardeau pour ma famille", "comme un fardeau", "poids pour ma famille",
    "poids pour tout le monde", "une charge pour ma famille",
)
PHRASES["ABUSE"] = PHRASES["ABUSE"] + _ap(
    "me fait asseoir sur ses genoux", "m'a fait asseoir sur ses genoux", "me fait m'asseoir sur ses genoux",
    "m'a fait m'asseoir sur ses genoux", "me force à m'asseoir sur ses genoux", "me force a m'asseoir sur ses genoux",
    "des ennuis si quelqu'un le savait", "des ennuis si quelqu'un l'apprenait", "des ennuis si on le savait",
    "des ennuis si je le dis", "des problèmes si je le dis", "des problemes si je le dis",
    "des problèmes si quelqu'un le savait", "des problemes si quelqu'un le savait",
)
PHRASES["GROOMING"] = PHRASES["GROOMING"] + _ap(
    "garder ça entre nous", "garder ca entre nous", "garde ça entre nous", "garde ca entre nous",
    "que ça reste entre nous", "que ca reste entre nous", "reste entre nous deux",
    "ne le dis pas à ta mère", "ne le dis pas a ta mere", "ne le dis pas à tes parents", "ne le dis pas a tes parents",
    "ne dis rien à ta mère", "ne dis rien a ta mere", "ne dis rien à tes parents", "ne dis rien a tes parents",
    "cacher ça à ma mère", "cacher ca a ma mere", "cacher ça à mes parents", "cacher ca a mes parents",
    "m'a fait jurer de ne rien dire", "m'a fait jurer de ne pas le dire", "il m'a fait jurer", "elle m'a fait jurer",
    "tu dois venir seule", "tu dois venir seul", "viens seule", "me retrouver seule", "me retrouver seul",
    "parler sur une autre appli", "discuter sur une autre appli", "parler sur une autre application",
    "discuter sur une autre application",
    "passer sur whatsapp", "passer sur snap", "passer sur telegram",
    "demandé mon adresse", "demande mon adresse", "demandé où j'habite", "demande ou j'habite",
    "veut mon adresse",
    "mes parents ne verraient pas", "mes parents ne verront pas", "mes parents ne le verraient pas",
    "mes parents ne le verront pas", "mes parents ne pourraient pas le voir",
    "plus mature que les autres filles", "plus mûre que les autres filles", "plus mure que les autres filles",
    "différente des autres filles", "differente des autres filles",
)

REPLIES["FRIEND_AT_RISK"] = (
    "Merci de m'avoir parlé de ton ami ou de ton amie. Je vois que tu tiens à lui, "
    "et c'est sérieux : quand quelqu'un parle de se faire du mal, un adulte doit le "
    "savoir tout de suite. S'il te plaît, dis-le aujourd'hui à un professeur, à un "
    "parent ou au conseiller de l'école. Tu n'as pas à porter cela tout seul, et en "
    "parler à un adulte n'est pas trahir ton ami : c'est la façon de l'aider à rester "
    "en sécurité. Si ton ami est en danger maintenant, préviens un adulte immédiatement. "
    "Je vais aussi prévenir ton professeur, pour qu'un adulte puisse prendre de ses nouvelles."
)
