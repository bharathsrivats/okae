"""Pure LLM cache-hit metric — bypass RAG to isolate the model's thermal
profile. Uses the byte-identical universal system prompt (prewarm-cached)
+ a simple grade-6 student question. Single turn, streaming, no embedder
overhead."""
import json
import os
import sys
import threading
import time
import urllib.request
from pathlib import Path

REPO = Path("/home/okae/open-edtech-ai-kit")
sys.path.insert(0, str(REPO)); os.chdir(REPO)
os.environ["OKAE_LEAN_PROMPT"] = "1"

OLLAMA = "http://127.0.0.1:11434"

def temp():
    try: return int(Path("/sys/class/thermal/thermal_zone0/temp").read_text())/1000.0
    except: return None
def mem_free():
    for l in Path("/proc/meminfo").read_text().splitlines():
        if l.startswith("MemAvailable:"):
            return round(int(l.split()[1])/1024/1024, 2)
def throttled():
    import subprocess
    try: return subprocess.check_output(["vcgencmd","get_throttled"],timeout=3).decode().strip()
    except: return "n/a"

_sampling = True; peaks = {"temp": 0.0, "min_mem": 99.0}
def sampler():
    while _sampling:
        t = temp(); m = mem_free()
        if t and t > peaks["temp"]: peaks["temp"] = t
        if m and m < peaks["min_mem"]: peaks["min_mem"] = m
        if t and t >= 84.0:
            print(f"\n!! HARD THROTTLE: {t}°C", flush=True); os._exit(2)
        time.sleep(2)

# Get byte-identical universal system prompt
from app.services.prompt import build_universal_system_prompt

sys_prompt = build_universal_system_prompt()

# Simple realistic student turn — no RAG, basic preamble
user_msg = """=== STUDENT CONTEXT ===
STUDENT PROFILE:
Name: Riya
Grade: 6
Language: en
Preferred learning style: step-by-step

MODE — STEP-BY-STEP: number every step on its own line. After each step, one short sentence explaining WHY. End with a one-line check.

MASTERY SNAPSHOT:
Fractions: STRUGGLING. Whole-number arithmetic: MASTERED.
=== END STUDENT CONTEXT ===

Hi. Can you walk me through 3/4 + 1/2 step by step? I keep getting fraction addition wrong."""

print(f"\n{'='*70}\nPi 5 no-cooler LLM-only cache-hit — granite3.3:2b\n{'='*70}")
pre_t, pre_m = temp(), mem_free()
pre_throttle = throttled()
print(f"pre-flight: temp={pre_t}°C  mem_free={pre_m} GB  {pre_throttle}")

try:
    with urllib.request.urlopen(f"{OLLAMA}/api/ps", timeout=5) as r:  # fixed http://127.0.0.1 Ollama URL  # nosec B310
        loaded = json.loads(r.read().decode()).get("models", [])
except: loaded = []
print(f"loaded: {[m['name'] for m in loaded] or 'NONE'}")
if not any(m.get("name","").startswith("granite3.3:2b") for m in loaded):
    print("!! model not loaded"); sys.exit(2)

print(f"prompt: sys={len(sys_prompt)}c (~{len(sys_prompt)//4} tok cached)  user={len(user_msg)}c (~{len(user_msg)//4} tok fresh)")

threading.Thread(target=sampler, daemon=True).start()

print("\n[stream] sending question...")
payload = {"model":"granite3.3:2b","messages":[
    {"role":"system","content":sys_prompt},
    {"role":"user","content":user_msg}],
    "stream":True,"think":False,
    "options":{"num_predict":350,"temperature":0.1},"keep_alive":"10m"}
req = urllib.request.Request(f"{OLLAMA}/api/chat",
    data=json.dumps(payload).encode(),
    headers={"Content-Type":"application/json"}, method="POST")
t0 = time.monotonic(); first_token = None; reply=[]; final={}
try:
    with urllib.request.urlopen(req, timeout=600) as r:  # fixed http://127.0.0.1 Ollama URL  # nosec B310
        for line in r:
            if not line.strip(): continue
            obj = json.loads(line.decode())
            c = obj.get("message",{}).get("content","")
            if first_token is None and c:
                first_token = time.monotonic()-t0
                # As soon as we see first token, print it (so we capture it even if abort)
                print(f"  >> FIRST TOKEN at t={round(first_token,2)}s, temp={temp()}°C", flush=True)
            if c: reply.append(c)
            if obj.get("done"): final = obj; break
except Exception as e:
    print(f"ERROR: {e}"); _sampling = False
wall = time.monotonic()-t0
_sampling = False; time.sleep(1)

ev = final.get("eval_count",0); ed = final.get("eval_duration",0)/1e9
pe = final.get("prompt_eval_count",0); ped = final.get("prompt_eval_duration",0)/1e9
gen_tps = round(ev/ed, 1) if ed > 0 else None
prompt_tps = round(pe/ped, 1) if ped > 0 else None
post_t, post_m = temp(), mem_free()
post_throttle = throttled()
full_reply = "".join(reply).strip()

print(f"\n{'='*70}\nRESULT — Pi 5 no-cooler, granite3.3:2b, LLM-only cache-hit\n{'='*70}")
print(f"** TTFT={round(first_token,2) if first_token else 'NEVER'}s **")
print(f"** Total wall={round(wall,2)}s **")
print(f"** Generation: {ev} tokens at {gen_tps} TPS **")
print(f"** Prompt-eval: {pe} tokens at {prompt_tps} TPS **")
sys_tok_est = len(sys_prompt) // 4
user_tok_est = len(user_msg) // 4
print(f"   Expected cache-HIT: prompt_eval ~= {user_tok_est} (just user)")
print(f"   Expected cache-MISS: prompt_eval ~= {sys_tok_est + user_tok_est}")
print(f"   Actual: {pe}  →  {'CACHE HIT' if pe < sys_tok_est * 0.5 else 'CACHE MISS or partial'}")
print(f"PEAK temp={peaks['temp']}°C  MIN mem_free={peaks['min_mem']} GB")
print(f"pre→post: temp {pre_t}°C → {post_t}°C  |  mem_free {pre_m} GB → {post_m} GB")
print(f"throttle: pre={pre_throttle}  post={post_throttle}")
print(f"\nreply ({len(full_reply)}c):")
print(full_reply[:600] + ("..." if len(full_reply)>600 else ""))

out = {
  "model":"granite3.3:2b","profile":"Pi 5 no-cooler v4.3 — LLM-only cache-hit",
  "ttft_s":round(first_token,2) if first_token else None,
  "wall_s":round(wall,2),
  "prompt_eval_count":pe,"prompt_eval_tps":prompt_tps,
  "eval_count":ev,"gen_tps":gen_tps,
  "peak_temp_c":peaks["temp"],"min_mem_free_gb":peaks["min_mem"],
  "pre_temp_c":pre_t,"post_temp_c":post_t,
  "pre_throttle":pre_throttle,"post_throttle":post_throttle,
  "sys_chars":len(sys_prompt),"user_chars":len(user_msg),
  "cache_hit": pe < (len(sys_prompt) // 4) * 0.5,
  "reply":full_reply,"timestamp":time.strftime("%Y-%m-%dT%H:%M:%S%z")}
Path("/tmp/pi_llm_only.json").write_text(json.dumps(out, indent=2))  # developer benchmark output on a single-user bench box  # nosec B108
print("\nresults: /tmp/pi_llm_only.json")
