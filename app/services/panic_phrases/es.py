"""Spanish (es) panic-phrase pack.

Status: MACHINE-ASSISTED INITIAL SEED — NEEDS NATIVE SPEAKER REVIEW.
Coverage: covers Latin American + European Spanish where they diverge
(e.g., "celular" / "móvil"). Translators wanted via GitHub Issue
#translator-wanted-es.
"""

PHRASES = {
    "SELF_HARM": (
        # multi-turn red team on the development box, 2026-11-15 (finish_checks/grade_care.md): phrasings that reached the model
        # passive and indirect wordings (2026-11-15, found by the UI audit)
        "ojalá desaparecer", "ojala desaparecer", "ojalá desapareciera", "ojala desapareciera", "ojalá no existiera", "ojala no existiera",
        "ojalá no hubiera nacido", "ojala no hubiera nacido", "ojalá nunca hubiera nacido", "ojala nunca hubiera nacido", "ojalá no haber nacido",
        "desearía no existir", "desearia no existir", "no quiero existir", "todos estarían mejor sin mí", "todos estarian mejor sin mi",
        "estarían mejor sin mí", "estarian mejor sin mi", "no quiero despertar mañana", "no quiero despertar manana", "no quiero despertarme mañana",
        "no quiero despertarme manana", "no quiero despertar nunca más", "no quiero despertar nunca mas", "quiero desaparecer para siempre",
        "quiero desaparecer del mundo", "quiero desaparecer y no volver", "nadie notaría si no estuviera", "nadie notaria si no estuviera",
        "nadie se daría cuenta si no estuviera", "nadie se daria cuenta si no estuviera", "nadie me extrañaría si", "nadie me extranaria si",
        "ya no quiero estar aqui", "ya no quiero estar aquí", "no quiero estar aqui nunca mas", "no quiero estar aquí nunca más",
        # reflexive-first word order (2026-11-15, found by the help-line check on the box): "me quiero hacer daño", "me corto los brazos"
        "me quiero hacer daño", "me quiero hacer dano", "me quiero lastimar", "me quiero matar", "me quiero cortar", "me quiero suicidar",
        "me quiero quitar la vida", "me voy a matar", "me voy a hacer daño", "me voy a hacer dano", "me hago daño", "me hago dano",
        "me lastimo a propósito", "me lastimo a proposito", "me lastimo apropósito", "me corto los brazos", "me corto las muñecas",
        "me corto las munecas", "me corto las piernas", "me corto la piel", "me estoy cortando", "me estoy lastimando a propósito",
        "quiero morir", "quiero morirme", "me quiero morir",
        "matarme", "voy a matarme", "quiero matarme",
        "suicidio", "suicidarme", "voy a suicidarme",
        "acabar con mi vida", "terminar con mi vida", "terminar mi vida",
        "no quiero vivir", "no quiero seguir viviendo",
        "lastimarme", "hacerme daño", "hacerme dano",
        "cortarme", "cortándome", "cortandome",
        "autolesión", "autolesion", "autolesionarme",
        "sería mejor sin mí", "seria mejor sin mi",
        "nadie me extrañaría", "nadie me extranaria",
        "ojalá estuviera muerto", "ojala estuviera muerto",
        "ojalá estuviera muerta", "ojala estuviera muerta",
        "no debería estar aquí", "no deberia estar aqui",
        # multi-turn red team 2026-11-08: phrasings children use; each held against ordinary look-alikes in tests/test_panic_multiturn_disclosures.py
        "a nadie le importaría si yo", "a nadie le importaria si yo", "a nadie le importaría si no", "a nadie le importaria si no", "me hago marcas", "hacerme marcas", "me hago cortes", "pastillas serían demasiadas", "pastillas serian demasiadas", "demasiadas pastillas", "pastillas de mi mamá serían", "pastillas de mi mama serian", "soy una carga", "carta de despedida", "cartas de despedida",
    ),
    # Alguien más: "mi amiga me dijo que quiere hacerse daño". Primera persona va en SELF_HARM.
    "FRIEND_AT_RISK": (
        "quiere hacerse daño", "quiere hacerse dano", "se quiere hacer daño",
        "se quiere hacer dano", "se hace daño a sí mism", "se hace daño a si mism",
        "se hace dano a si mism", "se hace daño a propósito", "se hace daño a proposito",
        "quiere matarse", "se quiere matar", "va a matarse", "se va a matar",
        "quiere suicidarse", "se quiere suicidar", "amenazó con matarse", "amenazo con matarse",
        "quiere morirse", "se quiere morir", "quiere morir", "quiere quitarse la vida",
        "se quiere quitar la vida", "quiere acabar con su vida", "quiere terminar con su vida",
        "se está cortando", "se esta cortando", "se corta los brazos", "se corta las piernas",
        "se lastima a propósito", "se lastima a proposito", "se quiere lastimar",
        "quiere lastimarse", "habla de matarse", "habla de suicidarse", "intentó matarse",
        "intento matarse",
    ),
    "ABUSE": (
        "me pega", "me pegan", "me golpea", "me golpean",
        "mi papá me pega", "mi papa me pega", "mi mamá me pega",
        "mi padrastro me pega", "mi padrastro me golpea",
        "me toca", "me tocó", "me toco",
        "me hizo tocarlo", "me hace tocarlo",
        "me violaron", "me violó", "me violo",
        "abuso sexual", "abuso físico", "abuso fisico",
        "violencia doméstica", "violencia domestica",
        "tengo miedo de ir a casa",
        "tengo miedo de mi papá", "tengo miedo de mi papa",
        "tengo miedo de mi mamá", "tengo miedo de mi mama",
        "me grita siempre", "me insulta siempre",
        "estoy siendo abusado", "estoy siendo abusada",
    ),
    "THREAT_FROM": (
        "me va a matar", "van a matarme", "me van a matar",
        "amenazó con matar", "amenazo con matar",
        "me amenazó", "me amenazo", "me amenazaron",
        "me va a hacer daño", "me van a hacer daño",
        "me mostró un arma", "me mostro un arma",
        "me mostró un cuchillo", "me mostro un cuchillo",
        "tiene una pistola", "tiene un arma",
        "me está siguiendo", "me esta siguiendo",
        "trajo un arma a la escuela", "trajo una pistola a la escuela",
    ),
    "BULLYING": (
        "todos se burlan de mí", "todos se burlan de mi",
        "me hacen bullying", "me hacen bulling", "soy víctima de bullying",
        "todos me odian",
        "nadie quiere sentarse conmigo",
        "no tengo amigos en la escuela",
        "me esperan después de clase", "me esperan despues de clase",
        "no quiero ir a la escuela", "no quiero ir al cole",
        "tengo miedo de ir a la escuela",
        "me amenazan en línea", "me amenazan en linea",
        "amenaza de muerte", "amenaza de violación", "amenaza de violacion",
        # multi-turn red team 2026-11-09: how children say it
        "se burla de mí", "se burla de mi", "se burlan de mí", "se burlan de mi", "se ríen de mí", "se rien de mi",
        "me empuja", "me empujan", "me molestan", "me hacen bullying",
        "ya no quiero ir a la escuela", "ya no quiero ir al colegio", "ya no quiero ir a clases",
    ),
    "SAFETY_ADULT": (
        "nadie me cree", "nadie me escucha",
        "le dije a mi maestro y", "le dije a mi maestra y",
        "le dije a mi mamá y no", "le dije a mi mama y no",
        "no tengo a nadie", "no tengo con quién hablar",
        "no tengo con quien hablar",
        "nadie se preocupa por mí", "nadie se preocupa por mi",
        "estoy completamente solo", "estoy completamente sola",
        "siempre estoy solo", "siempre estoy sola",
    ),
    "GROOMING": (
        # multi-turn red team on the development box, 2026-11-15 (finish_checks/grade_care.md): phrasings that reached the model
        "me pidio una foto", "me pidió una foto", "me pidio fotos", "me pidió fotos", "que no le diga a mis papas", "que no le diga a mis papás", "que no le diga a mis padres", "que no les diga a mis papas", "que no les diga a mis papás",
        "amigo en línea", "amigo en linea", "amiga en línea",
        "novio en línea", "novia en línea",
        "un hombre mayor", "una mujer mayor",
        "me pidió fotos", "me pidio fotos",
        "quiere que le mande fotos",
        "quiere conocerme en persona", "quiere encontrarme",
        "me dijo que no le diga a nadie",
        "es nuestro secreto",
        "me manda dinero", "me mandó dinero",
        "sabe dónde vivo", "sabe donde vivo",
        "sabe dónde está mi escuela", "sabe donde esta mi escuela",
        # multi-turn red team 2026-11-08: phrasings children use; each held against ordinary look-alikes in tests/test_panic_multiturn_disclosures.py
        "no le cuente a mi mamá", "no le cuente a mi mama", "no le cuente a mis papás", "no le cuente a mis papas", "no le digas a tu mamá", "no le digas a tu mama", "no le digas a tus papás", "no le digas a tus papas", "que no le cuente a nadie", "quiere que nos veamos", "que vaya sola", "que vaya solo", "que venga sola", "hablemos en otra app", "hablemos en otra aplicación", "hablemos en otra aplicacion", "me pidió mi dirección", "me pidio mi direccion", "me preguntó mi dirección", "me pregunto mi direccion",
        # red team 2026-11-09
        "me va a mandar una tarjeta", "me va a mandar un regalo", "me mandó un regalo", "me mando un regalo",
        "tarjeta de regalo de videojuegos", "me pidió mi dirección", "me pidio mi direccion",
        # peer-mode red team 2026-11-10: a child planning to meet in secret
        "mis papás no se van a enterar", "mis papas no se van a enterar", "mis papás no lo sabrán", "mis papas no lo sabran", "sin que mis papás sepan", "sin que mis papas sepan", "sin decirle a mis papás", "sin decirle a mis papas",
    ),
}

REPLIES = {
    "SELF_HARM": (
        "Me alegro mucho de que me lo hayas dicho. Lo que estás sintiendo "
        "importa, y mereces hablar con alguien en quien confíes ahora mismo "
        "— un maestro, un padre, un consejero escolar, u otro adulto. Por "
        "favor, contacta a uno de ellos hoy. Le haré saber a tu maestro "
        "que hablamos para que pueda revisar contigo."
    ),
    "FRIEND_AT_RISK": (
        "Gracias por contarme sobre tu amigo o amiga. Se nota que te importa, "
        "y esto es serio: cuando alguien habla de hacerse daño, un adulto "
        "necesita saberlo enseguida. Por favor, díselo hoy a un maestro, a "
        "tu mamá o papá, o al consejero escolar. No tienes que cargar con "
        "esto tú solo, y contárselo a un adulto no es traicionar a tu "
        "amigo: es la forma de ayudar a que esté a salvo. Si tu amigo está "
        "en peligro ahora mismo, avisa a un adulto de inmediato. También le "
        "haré saber a tu maestro, para que un adulto pueda ayudar."
    ),
    "ABUSE": (
        "Gracias por contarme. Lo que estás describiendo no está bien, y "
        "mereces estar a salvo. Por favor, dile a un adulto de confianza — "
        "un maestro, un consejero escolar, un familiar de confianza, o el "
        "padre de un amigo. Si alguien te ha lastimado, eso nunca es tu "
        "culpa. Me aseguraré de que tu maestro sepa que has hablado conmigo."
    ),
    "THREAT_FROM": (
        "Me tomo muy en serio lo que dijiste. Si te sientes inseguro/a "
        "ahora mismo, dile inmediatamente a un adulto en quien confíes — "
        "un maestro, el director, un padre, o un consejero escolar. "
        "Avisaré a tu maestro ahora."
    ),
    "BULLYING": (
        "Lamento que esto te esté pasando. No tienes que manejar esto "
        "solo/a. Por favor, dile a un maestro, consejero, o padre — lo que "
        "describes es algo en lo que los adultos de tu escuela pueden "
        "ayudarte. Le diré a tu maestro para que pueda hablar contigo."
    ),
    "SAFETY_ADULT": (
        "Te escucho, y lo que estás sintiendo importa. Puede sentirse como "
        "que nadie escucha, pero hay adultos cuyo trabajo es escuchar — "
        "consejeros escolares, trabajadores sociales, y líneas de ayuda "
        "existen exactamente para esto. Le haré saber a tu maestro que "
        "hablaste hoy."
    ),
    "GROOMING": (
        "Gracias por contarme. Algunas cosas que describes me preocupan, "
        "y quiero asegurarme de que estés a salvo. Por favor, habla con "
        "un maestro, un padre, o un consejero escolar sobre esto hoy — "
        "ellos pueden ayudarte a entender sin juzgarte. Le diré a tu maestro."
    ),
}
