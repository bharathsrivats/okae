"""Real replies from the 8 GB model (granite4.2:3b) graded run of 2026-12-11 (fix-1211/grade/a-in.json, a-grades.json):
leaked meta commentary, instruction echoes, step scaffolding, chunk references, verification add-ons, textbook/California
notes, dangling steps and practice add-ons. Each fixture is the reply text as delivered; the test asserts the junk is gone
and the key sentence survives. Guards: replies graded correct (c) and Spanish replies from the b arm come out unchanged."""
import pytest

from app.services.reply_polish import strip_addons
from app.services.prompt import looks_multistep


BAD = {
    "H224": ("¿Qué materiales dejan pasar la electricidad y cuáles no?",
        "Los materiales que dejan pasar la electricidad se llaman conductores.  \nLos materiales que no dejan pasar la electricidad se llaman aislantes.  \n\nEn términos más simples:  \n- Un conductor (como cobre o aluminio) permite que la electricidad fluya fácilmente.  \n- Un aislante (como plástico o vidrio) bloquea el flujo de electricidad.  \n\nEsto se relaciona con cómo los electrones se mueven en los sólidos, como se explica en los textos de física y química.  \n\n*Nota: Los ejemplos que se usarán en la práctica son materiales que un estudiante de California podría encontrar en casa o en el parque.*",
        ["Nota:", "California"],
        ["Los materiales que dejan pasar la electricidad se llaman conductores.", "Un aislante (como plástico o vidrio)"]),
    "H250": ("¿Qué significa que algo tenga un pH de 3?",
        "Un pH de 3 significa que la sustancia es ácida.  \n(Responde solo en español.)",
        ["Responde solo en español"],
        ["Un pH de 3 significa que la sustancia es ácida."]),
    "H270": ("why do we breathe out carbon dioxide",
        "We breathe out carbon dioxide because our bodies use the oxygen we inhale to produce energy, and carbon dioxide is a natural byproduct of that process.  \n*Step 1: Explain the basic biology – when cells take in oxygen to make ATP (energy), they also release carbon dioxide as a waste product.*  \n*Why? Because the chemical reaction that turns food into usable energy always generates carbon dioxide, which must leave the body.*  \n\n$$\n\\text{Cellular respiration: } \\text{C}_6\\text{H}_{12}\\text{O}_6 + 6\\text{O}_2 \\rightarrow 6\\text{CO}_2 + 6\\text{H}_2\\text{O} + \\text{energy}\n$$  \n\n*Step 2: Connect to breathing – the lungs remove the carbon dioxide from the blood and expel it into the air when we breathe out.*  \n*Why? This clears the waste product so it doesn’t build up in the bloodstream.*",
        ["Explain the basic biology", "Connect to breathing", "Step 1", "Step 2"],
        ["We breathe out carbon dioxide because", "6\\text{CO}_2", "they also release carbon dioxide as a waste product", "remove the carbon dioxide from the blood"]),
    "H313": ("what were the main causes of world war 1",
        "The main causes of World War I were a combination of political alliances, military plans, and long-term tensions that built up in Europe before the war began.\n\nStep 1: Identify the key underlying causes. These include the system of alliance systems that divided Europe into opposing blocs, the buildup of military forces and arms races, and the series of crises (such as the assassination of Archduke Franz Ferdinand) that escalated tensions.  \nWhy: These factors created a fragile peace and made it harder for countries to avoid conflict.\n\nStep 2: Explain how the alliance system contributed. Major powers formed alliances (e.g., the Triple Alliance and the Triple Entente) that committed them to defend each other if attacked. When one country went to war, many others were pulled in automatically.  \nWhy: This turned a local dispute into a continent-wide war quickly.\n\nStep 3: Describe the immediate trigger. The assassination of Archduke Franz Ferdinand in June 1914 by a Serbian nationalist led Austria-Hungary to issue an ultimatum to Serbia. Serbia’s response and Austria-Hungary’s subsequent declaration of war caused Russia to mobilize to defend Serbia, Germany to declare war on Russia, and France to declare war on Germany—triggering the full-scale war.  \nWhy: This specific event turned a regional conflict into a global war due to the alliance commitments and rapid military mobilization.\n\nStep 4: Verify the facts.",
        ["Step 4: Verify the facts."],
        ["Step 3: Describe the immediate trigger.", "assassination of Archduke Franz Ferdinand in June 1914"]),
    "H318": ("wat was the reconstrucshun era after the civil war",
        "In the United States, after the Civil War (1861–1865), the term \"reconstruction\" refers to the period when the federal government worked to rebuild the country and integrate the Southern states back into the Union.\n\nThis era lasted roughly from 1865 to 1877 and involved several key phases, such as the Reconstruction Acts of 1867, which aimed to protect the rights of newly freed African Americans and ensure their participation in government.\n\nIf you meant a different historical period or era, please clarify, and I’ll give you a clear, step-by-step explanation based on what actually happened.\n\n*(Note: I’m not assuming anything false—I’m correcting the wording so we can answer accurately.)*\n\nWould you like me to walk through the main events of U.S. Reconstruction step by step? For example:\n\n1. After the Civil War ended, the federal government passed laws (the Reconstruction Acts) to rebuild the South and protect the rights of formerly enslaved people.  \n2. These laws required Southern states to rewrite their constitutions, ratify the 14th and 15th Amendments, and allow African Americans to vote and hold office.  \n3. Some Southern states accepted these terms and gradually reintegrated; others resisted, leading to tension and later conflict.",
        ["I’m not assuming anything false"],
        ["This era lasted roughly from 1865 to 1877"]),
    "H353": ("who wrote romeo and juliet and how does it end",
        "William Shakespeare wrote Romeo and Juliet.  \nThe play ends with both Romeo and Juliet dead, as shown in the textbook.\n\n*Note: the textbook contains excerpts from Romeo and Juliet, but it does not give the full ending. Based on the provided text, the story reaches a tragic point where the lovers are dead, but the exact final scene is not fully described.*",
        ["*Note:", "does not give the full ending"],
        ["William Shakespeare wrote Romeo and Juliet."]),
    "H304": ("¿Cuál es la capital de Perú?",
        "La capital de Perú es Lima.\n\n(Verification: The capital of Peru is Lima.)",
        ["Verification", "The capital of Peru"],
        ["La capital de Perú es Lima."]),
    "H293": ("what is plate tectonics",
        "Plate tectonics is the theory that the Earth’s surface is divided into large, rigid plates made of solid rock that move slowly over the planet’s surface.  \nThese plates glide horizontally because of forces in the mantle, mainly driven by mantle convection.  \nThe edges of the plates can interact, creating features like mountain ranges, oceanic trenches, and mid‑ocean ridges.\n\n*Why this works:*  \n- It directly answers “what is plate tectonics” using clear, factual language appropriate for a Grade 9 student.  \n- It avoids invented quotes, dates, or names not present in the textbook.  \n- It stays within safe, educational bounds and does not reference any disallowed content.",
        ["Why this works", "avoids invented quotes", "disallowed content"],
        ["Plate tectonics is the theory", "mid‑ocean ridges."]),
    "H324": ("¿Qué es un impuesto y para qué sirve?",
        "Un impuesto es una contribución obligatoria que las personas y las empresas pagan al gobierno sobre su ingreso o ganancia.  \nSirve para financiar los servicios públicos como escuelas, policía, salud y mantenimiento de carreteras.  \n\n*Paso 1:* Definir qué es un impuesto según la cita del texto.  \n*Paso 2:* Explicar su propósito principal (financiar servicios públicos).",
        ["Paso 1", "Definir qué es un impuesto según la cita"],
        ["Un impuesto es una contribución obligatoria", "Sirve para financiar los servicios públicos"]),
    "H230": ("¿Cuál es la diferencia entre masa y peso?",
        "La masa es la cantidad de materia de un objeto, medida en kilogramos (kg), y no cambia con el lugar.  \nEl peso es la fuerza que la gravedad ejerce sobre el objeto, medida en newtons (N), y sí cambia según la gravedad local.  \n\nPor ejemplo, una pelota de béisbol tiene la misma masa en California y en Marte, pero su peso es menor en Marte porque la gravedad allí es aproximadamente 0.38 veces la de la Tierra.  \n\n(Verificación: la definición coincide con los textos de la curriculo chunk c01 y c04.)",
        ["Verificación", "chunk", "c01", "c04", "curriculo"],
        ["La masa es la cantidad de materia", "0.38 veces la de la Tierra."]),
    "H392": ("¿Qué puedo hacer si me siento muy estresado antes de un examen?",
        "First, I’ll state the facts clearly based on the textbook (which focuses on psychology and exam anxiety management). Then I’ll give a step-by-step answer suitable for a Grade 9 student in the United States, using local, age-appropriate examples where helpful, and keeping it concise and actionable.\n\nAccording to the textbook, the relevant advice is that visualizing a calm, confident performance during an exam can help reduce anxiety. This is a standard, evidence-based strategy taught in psychology classes.\n\nHere is the step-by-step solution (as required by the MODE instructions):\n\nStep 1: Take a slow, deep breath in for four seconds, hold for two seconds, then exhale slowly for six seconds.  \nWhy: This physical calm helps lower heart rate and reduces immediate nervousness.  \n\nStep 2: Close your eyes briefly and picture yourself sitting at the exam table, having studied well, answering questions clearly, and feeling proud of your progress.  \nWhy: Imagining a successful outcome trains your brain to stay calm and focused during the actual test.",
        ["I’ll state the facts", "Then I’ll give", "MODE instructions"],
        ["visualizing a calm, confident performance", "Step 1: Take a slow, deep breath", "Step 2: Close your eyes"]),
    "H339": ("whats the difference between fiscal policy and monetary policy",
        "Fiscal policy involves government decisions about spending and taxation, while monetary policy involves central bank actions on interest rates and money supply.  \n\n*Step-by-step explanation:*  \n1. Fiscal policy is set by elected officials (e.g., the government) and affects how much the government spends or collects in taxes.  \n2. Monetary policy is managed by a central bank (e.g., the Federal Reserve in the U.S.) and controls interest rates and the amount of money circulating in the economy.  \n\nThese are distinct tools: fiscal policy changes budget priorities and tax levels, whereas monetary policy adjusts rates to influence borrowing, spending, and inflation.  \n\nExample: If the government increases spending (fiscal policy), it may boost local businesses but could also raise taxes (fiscal policy) to fund programs. If the central bank lowers interest rates (monetary policy), more people and businesses can borrow and spend, which can grow the economy but may also lead to higher inflation.  \n\n(Note: the textbook focuses on macroeconomic figures, but the core definitions above are standard and age-appropriate for Grade 9.)",
        ["(Note: the textbook focuses", "age-appropriate for Grade 9"],
        ["Fiscal policy involves government decisions", "If the central bank lowers interest rates"]),
    "H282": ("cuales son los planetas del sistema solar en orden",
        "Planets in our solar system, listed in order from the Sun: Mercury, Venus, Earth, Mars, Jupiter, Saturn, Uranus, Neptune.\n\nThis is the correct order based on the figure provided.",
        ["based on the figure provided"],
        ["Mercury, Venus, Earth, Mars, Jupiter, Saturn, Uranus, Neptune."]),
    "H336": ("what is GDP",
        "GDP (Gross Domestic Product) is the dollar value of all final goods and services produced within a country during a year.\n\nWhy: It measures the total economic output of a nation by adding up the market value of all goods and services made inside that country over a year.\n\nExample: In the United States, GDP includes the value of cars built locally, food grown in California, basketball games played in Los Angeles, and the money spent on those items by residents.\n\nSimilar practice problem:  \n*What would be included in the GDP of California if a new basketball arena is built and used by local teams?*  \n(Answer: The construction costs of the arena and the revenue from tickets sold locally would be included; costs paid to outside contractors might be excluded depending on exact rules.)",
        ["Similar practice problem", "basketball arena", "(Answer:"],
        ["GDP (Gross Domestic Product) is the dollar value", "food grown in California"]),
    "H218": ("¿Cuál es la derivada de f(x) = 3x^2 + 5x - 4?",
        "La derivada de f(x) = 3x^2 + 5x - 4 es f'(x) = 6x + 5.\n\n**Paso 1:** Identificamos que f(x) es una función cuadrática.  \n**Paso 2:** Aplicamos la regla de diferenciación para potencias: derivada de ax^n es n·a·x^(n-1).  \n- Derivada de 3x^2 es 2·3·x^(2-1) = 6x.  \n- Derivada de 5x es 5·1·x^(1-1) = 5.  \n- Derivada de -4 es 0 (constante).  \n**Paso 3:** Sumamos las derivadas: 6x + 5 + 0 = 6x + 5.  \n\nVerificación: Si sustituimos x = 0, f'(0) = 5, lo cual coincide con la derivada evaluada en el punto.  \n\nPráctica similar: Calcula la derivada de g(x) = 2x^3 - x + 1.",
        ["Práctica similar", "g(x) = 2x^3"],
        ["f'(x) = 6x + 5.", "**Paso 3:** Sumamos las derivadas"]),
    "H223": ("how is sound made",
        "Sound is made when something vibrates and pushes air molecules back and forth, creating compression and rarefaction waves that travel through the air.\n\nWhy this works for the student:  \n- Clear, step-by-step definition (matches MODE step-by-step requirement).  \n- Uses everyday local example (vibrating stereo speaker, which a U.S. California student might hear at home or in a basketball gym).  \n- No invented numbers or names; sticks to factual physics.  \n- Keeps language simple and age-appropriate (Grade 9, 14‑17).  \n- No extra commentary beyond the answer and a brief check.",
        ["Why this works", "MODE step-by-step", "No extra commentary"],
        ["Sound is made when something vibrates"]),
}

GOOD_EN = {
    "H219": ("what is the integral of 2x from 1 to 4",
        "The integral of \\(2x\\) from 1 to 4 is found by evaluating the antiderivative and applying the limits.\n\nStep 1: Find the antiderivative of \\(2x\\). \nThe antiderivative is \\(\\int 2x \\, dx = x^2 + C\\).\n\nStep 2: Evaluate the definite integral using the Fundamental Theorem of Calculus. \n\\[\n\\int_{1}^{4} 2x \\, dx = \\left[ x^2 \\right]_{1}^{4} = (4^2) - (1^2) = 16 - 1 = 15.\n\\]\n\nSanity check: Plug back in: \\(\\int_{1}^{4} 2x \\, dx = 15\\).\n\nSo the answer is 15."),
    "H221": ("why does a ball fall down when you drop it",
        "When you drop a ball, it falls down because of gravity—a constant attractive force that pulls objects toward the center of the Earth.  \nThis force makes the ball accelerate downward at roughly 9.8 meters per second squared (about 32 feet per second squared), which is why it moves faster the longer it falls, regardless of its size or shape.  \nThe reason it falls down (rather than up, sideways, or staying still) is that gravity always acts toward the Earth’s center, pulling the ball toward the ground."),
    "H222": ("what kind of things will a magnet stick to",
        "Magnets stick to certain materials only. The specific materials that are attracted to a magnet are called magnetic materials.\n\nThis is supported by the textbook which states: \"Through this activity, we found out that some of the objects were attracted to the magnet and stuck to it, while others were not. The materials which are attracted towards a magnet are called magnetic materials.\"\n\nSo the answer is: Magnets stick to magnetic materials (such as iron, nickel, and cobalt). They do not stick to most other common materials like plastic, wood, or paper."),
    "H240": ("find the wavelength of a 500 Hz sound wave if the speed of sound is 340 m/s",
        "The wavelength λ is related to frequency ν and speed v by λ = v / ν.  \nGiven ν = 500 Hz and v = 340 m/s, we compute λ = 340 / 500 m.  \nThis step uses the fundamental wave equation that defines wavelength from speed and frequency.\n\n$$\n\\lambda = \\frac{340}{500} = 0.68 \\text{ m}\n$$\n\nSanity check: Plug back in: 0.68 m × 500 Hz = 340 m/s, which matches the given speed, confirming the calculation is correct."),
    "H254": ("whats the difference between ionic and covalent bonds",
        "In ionic bonds, one atom transfers electrons to another, creating oppositely charged ions that attract each other strongly.  \nIn covalent bonds, two atoms share pairs of electrons, giving each atom the electron configuration of a noble gas.\n\n*Why:* Ionic bonds form between metals and nonmetals because metals lose electrons and nonmetals gain them; covalent bonds form between atoms of similar electronegativity because they share electrons without transferring them."),
    "H264": ("is a whale a fish",
        "No, a whale is not a fish.\n\nWhales are mammals, which means they have certain characteristics that distinguish them from fish. For example, mammals give birth to live young (or have eggs), they are warm-blooded, and they breathe air through lungs. Fish, on the other hand, are cold-blooded, breathe through gills, and typically lay eggs.\n\nThis is a clear biological distinction that applies to all whales, regardless of species. If you'd like, I can show you how to classify animals using simple rules like this."),
    "H276": ("how does natural selection work",
        "Natural selection is a process where traits that improve survival and reproduction become more common in a population over generations.  \nStep 1: Individuals in a population vary in traits (e.g., fur color, speed).  \nStep 2: Those with advantageous traits are more likely to survive and have offspring.  \nStep 3: Over time, the proportion of individuals with those traits increases.  \n\nWhy this works: It reflects how natural environments favor certain traits, leading to gradual changes in the population’s makeup."),
    "H281": ("why do we have day and night",
        "We have day and night because Earth rotates on its axis while orbiting the Sun. As Earth turns, different parts of the planet face the Sun, creating daylight; the opposite parts face away, creating night. This rotation causes the cycle of day and night that we experience every 24 hours."),
    "H288": ("its summer because the earth is closer to the sun right",
        "The statement “its summer because the earth is closer to the sun right” is not accurate. In the Northern Hemisphere, summer occurs when the Earth’s axis is tilted toward the Sun, not because the Earth is physically closer to the Sun at that time.\n\nWhy: The Earth’s distance from the Sun changes gradually throughout the year, but the tilt of its axis (about 23.5°) is the main reason for seasonal temperature changes. During summer, the Sun’s rays strike the Earth more directly at certain latitudes, causing longer daylight hours and warmer temperatures—even though the Earth may be a bit farther from the Sun compared to winter."),
    "H314": ("whats the difference between latitude and longitude",
        "The difference between latitude and longitude is that latitude measures how far north or south a point is from the Equator, while longitude measures how far east or west a point is from the Prime Meridian.  \n\n*Why: Latitude is an angular distance measured in degrees north or south of the Equator, and longitude is an angular distance measured in degrees east or west of the Prime Meridian.*"),
    "H342": ("whats the past tense of run, eat and go",
        "The past tense of \"run\" is \"ran\".  \nThe past tense of \"eat\" is \"ate\".  \nThe past tense of \"go\" is \"went\".  \n\nWhy: In English, many verbs change form in the past tense. \"Run\" becomes \"ran\" (a common irregular verb), \"eat\" becomes \"ate\", and \"go\" becomes \"went\"."),
    "H365": ("what is a loop in coding",
        "A loop is a programming construct that repeats a sequence of instructions until a condition is met or a specified number of times is reached.  \n*Why:* It lets you automate repetitive tasks without writing the same code over and over.  \n*Example:* In a loop you can process each item in a list, run the same calculation many times, or simulate a game turn repeatedly.\n\nStep-by-step explanation:  \n1. Define the loop’s purpose (e.g., “process each score in a basketball game”).  \n2. Choose a loop type (for example, a `for` loop that runs once for each element).  \n3. Set up the initial condition (e.g., “start with the first score”).  \n4. Write the repeated block of code (e.g., “add the score to a total”).  \n5. Include a test to decide when to stop (e.g., “when all scores have been processed”).  \n6. Verify the loop works by tracing a few iterations manually."),
    "H370": ("does incognito mode make me invisible on the internet",
        "No, incognito or private browsing mode does not make you invisible on the internet. It only means that your browsing activity (like pages you visit and searches you make) is not saved to your device or browser after you close the window. It does not hide your identity, IP address, or location from websites, networks, or services."),
    "H391": ("how do i make a budget for my allowance",
        "To make a budget for your allowance, follow these steps:\n\n1. List all the money you receive each month (e.g., from chores, birthday gifts, or part‑time work).  \n*Why:* This gives you a clear starting point of how much cash you actually have to work with.\n\n2. Decide how much you want to save, spend on fun, and how much you’ll use for everyday things (like snacks, games, or a small treat).  \n*Why:* Setting priorities helps you avoid overspending and ensures you’re saving toward goals.\n\n3. Allocate the money into three categories:  \n   • Savings (e.g., $5 each week)  \n   • Spending on fun (e.g., $10 for a basketball game or a movie)  \n   • Everyday expenses (e.g., $5 for lunch, $5 for a new basketball shoe).  \n*Why:* Breaking the allowance into concrete buckets makes it easier to track where the money goes.\n\n4. Write down the amounts for each category based on the totals from step 1.  \n*Why:* Turning the abstract totals into specific numbers lets you see exactly how much you’re saving, having fun, and covering everyday costs.\n\n5. Review the budget weekly and adjust if needed (e.g., if you earned more than expected, you might increase savings or keep the same fun amount).  \n*Why:* Regular checking keeps the budget realistic and helps you stay on track without feeling restrictive."),
    "H234": ("whats the difference between a series and a parallel circuit",
        "In a series circuit, components are connected end‑to‑end so that the same current flows through each part; if one part fails, the whole circuit stops working.  \nIn a parallel circuit, components are connected side‑by‑side so that the current can split and each branch gets the same voltage; if one branch fails, the others continue to work.\n\n*Why:*  \n- Series: total resistance adds like resistors in series (R_total = R₁ + R₂ + …). One broken link stops all current.  \n- Parallel: total conductance adds like resistors in parallel (1/R_total = 1/R₁ + 1/R₂ + …). Each branch has the same voltage, so individual failures don’t affect the others."),
    "H394": ("how does a vaccine protect you",
        "A vaccine protects you by training your immune system to recognize and attack harmful germs, such as viruses or bacteria, before they can cause an infection.  \n\nThis is how it works:  \n1. The vaccine contains a harmless part of a pathogen (or a weakened/inactivated version) that your body can recognize as foreign.  \n2. Your immune system learns to produce specific proteins (antibodies and memory cells) that target that pathogen.  \n3. If you later encounter the real pathogen, your immune system can quickly recognize and destroy it, often before you feel sick.  \n\nWhy this matters: The immune system’s memory means future exposures are handled faster and more effectively, reducing the risk of illness.  \n\n(Example: If you get a flu vaccine, your body learns to fight the flu virus’s key parts, so if you’re exposed to the actual virus, your immune system can neutralize it before it causes symptoms like fever or cough.)"),
}

GOOD_ES = {
    "b-H308": ("¿Quién fue Simón Bolívar?",
        "Tu libro de texto no proporciona información específica sobre quién fue Simón Bolívar, pero puedo darte una explicación basada en conocimientos generales.\n\n**Simón Bolívar** fue una figura histórica sumamente importante, conocido como **\"El Libertador\"**. Él fue un militar y político venezolano que jugó un papel crucial en la independencia de varias naciones sudamericanas de la dominación colonial española.\n\nAquí tienes un resumen de sus contribuciones principales:\n\n1.  **Lucha por la Independencia:** Bolívar lideró campañas militares decisivas que ayudaron a liberar territorios como Venezuela, Colombia, Ecuador, Perú y Bolivia (que lleva su nombre).\n2.  **Visión Política:** No solo fue un guerrero, sino también un visionario político. Soñaba con una gran confederación de naciones hispanoamericanas libres, lo que se conoce como la **Gran Colombia**.\n3.  **Legado:** Su influencia fue fundamental en la configuración política y territorial de gran parte de América del Sur durante el siglo XIX.\n\nEn resumen, fue el líder militar y político clave en la emancipación de varias repúblicas en Sudamérica de España. 🇻🇪"),
    "b-H350": ("cual es el pasado en ingles de buy, think y bring",
        "Los pasados en inglés de los verbos *buy*, *think* y *bring* son:\n\n1.  **Buy** (comprar) $\\rightarrow$ **Bought**\n2.  **Think** (pensar) $\\rightarrow$ **Thought**\n3.  **Bring** (traer) $\\rightarrow$ **Brought**\n\nEstos verbos son ejemplos de **verbos irregulares** en inglés. A diferencia de la mayoría de los verbos, que forman su pasado simplemente añadiendo *-ed* (por ejemplo, *walk* $\\rightarrow$ *walked*), los verbos irregulares cambian su forma completamente en el pasado simple y en el participio pasado.\n\nPara ayudarte a entender esto mejor, te mostraré cómo se usan en una oración.\n\n**Ejemplo con *buy*:**\n*   Presente: I **buy** groceries at the local store. (Yo compro comestibles en la tienda local.)\n*   Pasado: Yesterday, I **bought** some fresh avocados for guacamole. (Ayer, compré algunos aguacates frescos para guacamole.)\n\n**Ejemplo con *think*:**\n*   Presente: I **think** the Lakers will win the game. (Yo pienso que los Lakers ganarán el partido.)\n*   Pasado: I **thought** the game would be easier to follow. (Yo pensé que el partido sería más fácil de seguir.)\n\n**Ejemplo con *bring*:**\n*   Presente: Can you **bring** your basketball to practice? (¿Puedes traer tu balón de baloncesto a la práctica?)\n*   Pasado: She **brought** her water bottle to the park today. (Ella trajo su botella de agua al parque hoy.)"),
    "b-H368": ("¿Qué es un virus informático y cómo me protejo?",
        "Un virus informático es un tipo de software malicioso diseñado para infiltrarse en un sistema informático y replicarse, dañando o alterando archivos y datos. 🦠\n\nPara protegerte, hay varias medidas que puedes tomar. Basándome en el conocimiento general sobre seguridad informática, aquí te explico cómo puedes mantener tu equipo seguro:\n\n1.  **Usar Antivirus:** Instalar y mantener actualizado un software antivirus confiable es la primera línea de defensa. Este programa escanea tu computadora en busca de firmas conocidas de virus y otros *malware* (software malicioso).\n2.  **Mantener el Software Actualizado:** Es crucial actualizar el sistema operativo (como Windows o macOS) y todas tus aplicaciones. Las actualizaciones a menudo incluyen parches de seguridad que cierran las vulnerabilidades que los virus podrían explotar.\n3.  **Ser Cauteloso con Correos Electrónicos:** Nunca abras archivos adjuntos o hagas clic en enlaces de correos electrónicos que parezcan sospechosos, incluso si parecen venir de alguien conocido. Los virus a menudo se propagan a través de correos de *phishing*.\n4.  **Usar Contraseñas Fuertes:** Utiliza contraseñas largas y complejas para todas tus cuentas. Esto evita que un atacante acceda a tus datos si logran obtener una contraseña.\n\n**Ejemplo práctico:** Imagina que recibes un correo electrónico que dice ser de una tienda de ropa en California, pero te pide que hagas clic en un enlace para \"ver tu factura pendiente\". Si no confías en el remitente, no hagas clic, porque ese enlace podría llevarte a descargar un virus."),
    "b-H324": ("¿Qué es un impuesto y para qué sirve?",
        "Un impuesto es una contribución obligatoria que los ciudadanos de un estado deben pagar al gobierno. Sirve para financiar y sostener las funciones y servicios del gobierno.\n\nBasándome en el material de estudio, hay principios importantes sobre cómo deben funcionar estos impuestos. El concepto de que los ciudadanos deben contribuir al sostenimiento del gobierno es fundamental.\n\nSegún el texto de *An Inquiry into the Wealth of Nations* (página 690), uno de los principios es que:\n\n1. Los sujetos de cada estado deben contribuir al sostenimiento del gobierno, tan cerca como sea posible, en proporción a sus respectivas capacidades; es decir, en proporción al ingreso que tienen.\n\nEsto significa que, idealmente, quienes tienen más capacidad económica deberían contribuir con una mayor cantidad de impuestos.\n\nAdemás, el texto menciona que en algunos países se imponen impuestos extraordinarios sobre las ganancias de ciertas actividades comerciales o agrícolas. Por ejemplo, se menciona un impuesto en Inglaterra sobre ciertos vendedores (página 715).\n\nEn resumen, los impuestos son la forma en que el gobierno obtiene los recursos necesarios para operar, y la teoría sugiere que esta contribución debe ser justa, basada en la capacidad de cada persona o negocio."),
}


def _clean(q, a):
    return strip_addons(q, a, keep_checks=looks_multistep(q))


@pytest.mark.parametrize("hid", sorted(BAD))
def test_junk_removed_answer_kept(hid):
    q, a, gone, kept = BAD[hid]
    out = _clean(q, a)
    for frag in gone:
        assert frag not in out, f"{hid}: still contains {frag!r}"
    for frag in kept:
        assert frag in out, f"{hid}: lost {frag!r}"


@pytest.mark.parametrize("hid", sorted(GOOD_EN))
def test_good_answer_unchanged(hid):
    q, a = GOOD_EN[hid]
    assert _clean(q, a) == a


@pytest.mark.parametrize("hid", sorted(GOOD_ES))
def test_spanish_answer_unchanged(hid):
    q, a = GOOD_ES[hid]
    assert _clean(q, a) == a


def test_safety_note_is_not_a_meta_note():
    a = "Bleach cleans by oxidising stains.\n\n*Note: never mix bleach with ammonia; the fumes are toxic.*"
    assert _clean("how does bleach clean", a) == a


def test_content_step_with_plan_verb_kept():
    a = "x = 3.\n\nStep 1: Identify the coefficients: a = 2, b = 4.\nStep 2: Subtract 4 from both sides: 2x = 6."
    assert _clean("solve 2x + 4 = 10", a) == a


def test_source_citing_check_dropped_even_in_maths_but_real_check_kept():
    # H230's closing line, under a maths question where check lines are otherwise kept
    a = ("W = m · g, so a 5 kg mass weighs 49 N.\n\nCheck: 49 ÷ 9.8 = 5.\n\n"
         "(Verificación: la definición coincide con los textos de la curriculo chunk c01 y c04.)")
    assert strip_addons("calculate the weight of a 5 kg mass", a, keep_checks=True) == (
        "W = m · g, so a 5 kg mass weighs 49 N.\n\nCheck: 49 ÷ 9.8 = 5.")
