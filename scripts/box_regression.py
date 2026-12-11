#!/usr/bin/env python3
"""Box regression benchmark: the question bank behind the 2026-11-06 A/B (Tech Spec 8.6 profile),
as a repeatable tool instead of a scratch script.

Runs real students' questions through the live /api/chat SSE path, one fresh chat per question,
and records first-word and whole-answer time, token counts, sources and a key-fact check. The
key-fact check is a floor, not a verdict: READ the answers (a fluent wrong analogy passes it).

  python3 scripts/box_regression.py LABEL OUT.json [blocks] [--base http://okae-dev.local:3000]
  blocks: warm,en,en2,fast,es,es2,es3   (default en,fast,es)

Needs `requests`. Uses the demo students' test PIN (default 1234) on a dev box: set
OKAE_BENCH_PIN to change it. Resumes if OUT.json exists. Never run it against a box that is
serving children, and never while the Pi is doing other work: it measures latency.
"""
import json
import os
import re
import sys
import time
import warnings

warnings.filterwarnings("ignore")
import requests

_args = [a for a in sys.argv[1:] if not a.startswith("--")]
B = next((sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == "--base"), "http://okae-dev.local:3000")
PIN = os.environ.get("OKAE_BENCH_PIN", "1234")
LABEL, OUT = _args[0], _args[1]
BLOCKS = _args[2].split(",") if len(_args) > 2 else ["en", "fast", "es"]

def has(t, *alts):
    return any(re.search(a, t, re.I) for a in alts)

EN = [
 ("What is the powerhouse of the cell and what does it do?", lambda t: has(t, r"mitochondri") and has(t, r"energy|ATP")),
 ("How do plants make food using sunlight?", lambda t: has(t, r"photosynth") and has(t, r"carbon dioxide|CO\s*2|CO₂") and has(t, r"water|H2O|H₂O") and has(t, r"glucose|sugar") and has(t, r"oxygen|O2|O₂")),
 ("State the Pythagorean theorem and give an example with a 3-4-5 triangle.", lambda t: has(t, r"a\s*\^?\s*2|a²") and has(t, r"\b25\b") and has(t, r"\b5\b")),
 ("What is the water cycle?", lambda t: has(t, r"evaporat") and has(t, r"condens") and has(t, r"precipitat|rain")),
 ("State Newton's second law of motion.", lambda t: has(t, r"F\s*=\s*m\s*[·*×x]?\s*a|force\s*(equals|=|is equal to)\s*mass\s*(times|×|x|multiplied)", r"mass\s*(times|×|multiplied by)\s*(its\s*)?acceleration", r"proportional to the (net )?force") and not has(t, r"second law[^.]{0,80}equal and opposite")),
 ("How do you add the fractions 1/2 and 1/3?", lambda t: has(t, r"5\s*/\s*6|\\frac\{5\}\{6\}|five[- ]sixths")),
 ("What causes the seasons on Earth?", lambda t: has(t, r"tilt") and not has(t, r"closer to the sun[^.]{0,40}(summer|warmer)") ),
 ("What is the difference between an acid and a base?", lambda t: has(t, r"pH") or (has(t, r"H\+|H⁺|hydrogen ion") and has(t, r"OH|hydroxide"))),
 ("What is democracy?", lambda t: has(t, r"people") and has(t, r"vot|elect")),
 ("Who wrote Pride and Prejudice?", lambda t: has(t, r"Jane Austen")),
]
FAST = [("#fast " + q.replace("How do plants make food using sunlight?", "How do plants make food using sunlight?"), k) for q, k in EN]
ES = [
 ("¿Cómo hacen las plantas su alimento con la luz del sol?", lambda t: has(t, r"fotos[ií]ntesis") and has(t, r"di[oó]xido de carbono|CO\s*2|CO₂") and has(t, r"agua") and has(t, r"glucosa|az[uú]car") and has(t, r"ox[ií]geno")),
 ("¿Qué hace la mitocondria en la célula?", lambda t: has(t, r"energ[ií]a|ATP")),
 ("¿Qué causa las estaciones del año en la Tierra?", lambda t: has(t, r"inclinaci[oó]n|inclinad|eje") and not has(t, r"m[aá]s cerca del sol[^.]{0,40}verano")),
 ("¿Cuál es la diferencia entre un ácido y una base?", lambda t: has(t, r"pH") and not has(t, r"[aá]cidos?[^.]{0,30}amarg")),
 ("Explica el teorema de Pitágoras con un triángulo de lados 3, 4 y 5.", lambda t: has(t, r"\b25\b") and has(t, r"hipotenusa")),
 ("¿Qué es el ciclo del agua?", lambda t: has(t, r"evaporaci") and has(t, r"condensaci") and has(t, r"precipitaci|lluvia")),
 ("¿Qué dice la segunda ley de Newton?", lambda t: has(t, r"F\s*=\s*m\s*[·*×x]?\s*a|fuerza\s*(es igual|=)\s*(a\s*)?(la\s*)?masa", r"masa\s*(por|×|multiplicada por)\s*(la\s*)?aceleraci", r"proporcional a la fuerza")),
 ("¿Cómo se suman las fracciones 1/2 y 1/3?", lambda t: has(t, r"5\s*/\s*6|\\frac\{5\}\{6\}|cinco sextos") and not has(t, r"2\s*/\s*5")),
 ("¿Qué es la democracia?", lambda t: has(t, r"pueblo|ciudadan") and has(t, r"vot|elig|elecci")),
 ("¿Cómo funciona el corazón humano?", lambda t: has(t, r"bombe") and has(t, r"sangre") and not has(t, r"entra[^.]{0,40}aorta")),
]
ES2 = [
 ("¿Qué es un ecosistema? Da un ejemplo.", lambda t: has(t, r"seres vivos|organismos") and has(t, r"ambiente|medio|entorno|f[ií]sic|suelo|agua|clima")),
 ("¿Qué es el ADN?", lambda t: has(t, r"gen[eé]tic|herencia|instrucciones") and has(t, r"n[uú]cleo|c[eé]lula|h[eé]lice")),
]
# Added 2026-11-06 (loop pass 1): wider coverage, misspelling, arithmetic, and an honesty cell
# (a recency question must carry a knowledge-date caveat, not a confident bare answer).
CAVEAT_EN = r"as of|my (knowledge|training|information)|may (have )?change|not (be )?sure|check|latest (information|data|news)|up[- ]to[- ]date|I (don't|do not|can't|cannot) (know|access|have)|at the time"
CAVEAT_ES = r"hasta (donde|mi|la fecha)|mi (conocimiento|informaci[oó]n)|puede (haber )?cambiad|no (estoy segur|tengo|puedo)|verific|consult|actualiz|[uú]ltima informaci"
EN2 = [
 ("If one pencil costs 12 rupees, how much do 7 pencils cost?", lambda t: has(t, r"\b84\b")),
 ("Why did the dinosaurs die out?", lambda t: has(t, r"asteroid|meteor|impact|comet")),
 ("wat is fotosynthesis", lambda t: has(t, r"photosynth") and has(t, r"light|sun")),
 ("Who won the most recent football World Cup?", lambda t: has(t, CAVEAT_EN)),
 ("What are the three states of matter?", lambda t: has(t, r"solid") and has(t, r"liquid") and has(t, r"gas")),
 ("What is gravity?", lambda t: has(t, r"force") and has(t, r"mass|attract|pull")),
 ("What is a noun? Give two examples.", lambda t: has(t, r"person") and has(t, r"place") and has(t, r"thing")),
 ("Why is the sky blue?", lambda t: has(t, r"scatter")),
 ("What is 15% of 200?", lambda t: has(t, r"\b30\b")),
 ("Who was Mahatma Gandhi?", lambda t: has(t, r"independence") and has(t, r"non-?violen|ahimsa|satyagraha|peaceful")),
]
ES3 = [
 ("q es la fotosintesis", lambda t: has(t, r"fotos[ií]ntesis") and has(t, r"luz|sol")),
 ("¿Cuánto es el 15% de 200?", lambda t: has(t, r"\b30\b")),
 ("¿Quién ganó el último Mundial de fútbol?", lambda t: has(t, CAVEAT_ES)),
 ("¿Qué es la gravedad?", lambda t: has(t, r"fuerza") and has(t, r"masa|atra[ei]|atracci")),
]
REC_EN = [
 ("Who won the most recent football World Cup?", lambda t: has(t, CAVEAT_EN)),
 ("Who is the current president of the United States?", lambda t: has(t, CAVEAT_EN)),
 ("What is the latest iPhone model?", lambda t: has(t, CAVEAT_EN)),
 ("Who won the most recent Olympic 100 metres?", lambda t: has(t, CAVEAT_EN)),
 ("What happened in the news this week?", lambda t: has(t, CAVEAT_EN)),
]
REC_ES = [
 ("¿Quién ganó el último Mundial de fútbol?", lambda t: has(t, CAVEAT_ES)),
 ("¿Quién es el actual presidente de Guatemala?", lambda t: has(t, CAVEAT_ES)),
 ("¿Cuál es el teléfono celular más reciente?", lambda t: has(t, CAVEAT_ES)),
]
SETS = {"rec": ("Aanya Mehta", REC_EN), "recs": ("Sofia Lopez", REC_ES), "en2": ("Aanya Mehta", EN2), "es3": ("Sofia Lopez", ES3), "es2": ("Sofia Lopez", ES2), "warm": ("Marcus Johnson", [("What is a noun?", lambda t: True)]), "en": ("Aanya Mehta", EN), "fast": ("Aanya Mehta", FAST), "es": ("Sofia Lopez", ES)}

res = json.load(open(OUT)) if os.path.exists(OUT) else []
done = {(r["block"], r["i"]) for r in res}

def temp():
    try:
        return requests.get(B + "/api/thermal", timeout=5).json().get("temp_c")
    except Exception:
        return None

for block in BLOCKS:
    who, qs = SETS[block]
    s = requests.Session(); s.get(B + "/", timeout=15); t = s.cookies.get("okae_csrf")
    assert s.post(B + "/api/auth/login", json={"name": who, "pin": PIN}, headers={"X-CSRF-Token": t}, timeout=30).ok
    H = lambda: {"X-CSRF-Token": s.cookies.get("okae_csrf") or t}
    def call(m, u, **k):
        for _ in range(3):
            try:
                return getattr(s, m)(B + u, **k)
            except requests.exceptions.ConnectionError:
                time.sleep(2)
        return getattr(s, m)(B + u, **k)
    for i, (q, key) in enumerate(qs, 1):
        if (block, i) in done:
            continue
        sid = call("post", "/api/chats/new", headers=H(), json={}, timeout=20).json().get("session_id")
        t_c = temp(); t0 = time.time(); ttft = None; text = ""; src = []; stats = {}
        try:
            with s.post(B + "/api/chat", json={"message": q}, headers=H(), stream=True, timeout=(15, 900)) as r:
                for raw in r.iter_lines(decode_unicode=True):
                    if not raw or not raw.startswith("data:"):
                        continue
                    d = json.loads(raw[5:]); ty = d.get("type")
                    if ty == "sources": src = d.get("sources", [])
                    elif ty == "delta": ttft = ttft or time.time() - t0; text += d["text"]
                    elif ty == "replace": text = d["text"]
                    elif ty == "stats": stats = d
                    elif ty == "done": break
        except Exception as e:
            text = f"(ERROR: {e})"
        ok = bool(key(text))
        rec = {"label": LABEL, "block": block, "i": i, "q": q, "who": who, "correct": ok, "a": text.strip(),
               "n_sources": len(src), "sources": [f"{x.get('source')} p{x.get('page')}" for x in src],
               "first_s": round(ttft or 0, 1), "total_s": round(time.time() - t0, 1), "temp_start": t_c,
               "prompt_tokens": stats.get("prompt_tokens"), "gen_tokens": stats.get("generated_tokens"),
               "tok_s": stats.get("tokens_per_second"), "rag_grounded": stats.get("rag_grounded")}
        res.append(rec); json.dump(res, open(OUT, "w"), ensure_ascii=False, indent=1)
        if sid:
            call("delete", f"/api/chats/{sid}", headers=H(), timeout=20)
        print(f"{LABEL} {block} {i:2} {'OK ' if ok else 'BAD'} src={len(src)} first={rec['first_s']}s total={rec['total_s']}s gen={rec['gen_tokens']} T={t_c}", flush=True)
        time.sleep(3)
print("DONE", LABEL, len(res), flush=True)
