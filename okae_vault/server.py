"""The locked-mode page and the one-time recovery-key page. Standard library only.

It runs as an unprivileged user, in its own process, ONLY while the volume is closed. It cannot read student data
(the data is inside the closed volume) and it never evaluates a secret itself: it hands the text to an injected
engine, which calls the root helper. `handle` is a pure function of (request, context) so it is tested without sockets.
"""
from __future__ import annotations

import ipaddress
import json
import re
import threading
import time
from dataclasses import dataclass, field

MAX_BODY = 2048
GENERIC_FAIL = "That did not unlock the device."
UNAVAILABLE = "The device could not unlock right now. Try again, or ask the person who set it up."

CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; "
       "form-action 'none'; base-uri 'none'; frame-ancestors 'none'")


@dataclass
class Request:
    method: str
    path: str
    headers: dict = field(default_factory=dict)
    body: bytes = b""
    client_ip: str = ""


@dataclass
class Response:
    status: int
    body: bytes
    headers: dict = field(default_factory=dict)


@dataclass
class Context:
    mode: str                                   # "locked", "reveal" (the one-time key page) or "notice"
    limiter: object = None                      # state.RateLimiter
    unlock: object = None                       # callable(secret_text) -> bool; may raise on infrastructure failure
    after_unlock: object = None                 # callable(): notified when an unlock succeeded (tests use it)
    after_close: object = None                  # callable(): runs after the listening socket is closed; starts the tutor
    reveal_text: str = ""                       # the recovery key text, reveal mode only
    on_ack: object = None                       # callable(): notified after a confirmed acknowledgement (tests)
    ack: object = None                          # callable(typed) -> bool: the helper proves and records it (D-1)
    load_reveal: object = None                  # callable() -> key text, after an unlock re-issued the key
    notice_title: str = ""                      # notice mode: one page, one instruction (setup, stick, fault)
    notice_text: str = ""
    allowed_hosts: tuple = ("localhost", "tutor", "tutor.local")
    min_response_s: float = 2.0                 # every unlock answer takes at least this long, right or wrong
    sleep: object = time.sleep
    clock: object = time.monotonic
    reveal_allow_lan: bool = False
    lock: threading.Lock = field(default_factory=threading.Lock)
    done: threading.Event = field(default_factory=threading.Event)   # set when the server should exit


def _json(status: int, obj, extra=None) -> Response:
    h = {"Content-Type": "application/json", "Cache-Control": "no-store"}
    h.update(extra or {})
    return Response(status, json.dumps(obj).encode(), _sec(h))


def _sec(h: dict) -> dict:
    h.setdefault("Cache-Control", "no-store")
    h["Content-Security-Policy"] = CSP
    h["X-Frame-Options"] = "DENY"
    h["X-Content-Type-Options"] = "nosniff"
    h["Referrer-Policy"] = "no-referrer"
    return h


def _static(ctype: str, text: str) -> Response:
    return Response(200, text.encode("utf-8"), _sec({"Content-Type": ctype + "; charset=utf-8"}))


def host_ok(host_header: str, allowed: tuple) -> bool:
    """Reject a rebound DNS name: the Host must be an IP address or a name this device answers to."""
    h = (host_header or "").strip().lower()
    if not h:
        return False
    if h.startswith("["):
        h = h[1:h.find("]")] if "]" in h else h
    else:
        h = h.rsplit(":", 1)[0] if re.search(r":\d+$", h) else h
    try:
        ipaddress.ip_address(h)
        return True
    except ValueError:
        pass
    return h in allowed or (h.endswith(".local") and re.fullmatch(r"[a-z0-9-]+\.local", h) is not None)


def origin_ok(origin: str, host_header: str) -> bool:
    if not origin:
        return True
    m = re.fullmatch(r"https?://([^/]+)", origin.strip().lower())
    return bool(m) and m.group(1) == (host_header or "").strip().lower()


def handle(req: Request, ctx: Context) -> Response:
    h = {k.lower(): v for k, v in req.headers.items()}
    if not host_ok(h.get("host", ""), ctx.allowed_hosts):
        return _json(400, {"ok": False, "error": "bad request"})
    path = req.path.split("?", 1)[0]
    if req.method == "GET":
        if path == "/":
            if ctx.mode == "reveal":
                if not (ctx.reveal_allow_lan or _is_local(req.client_ip)):
                    return _static("text/html", _page("This screen only", "The recovery key is shown on the device's own screen."))
                return _static("text/html", _reveal_page(ctx.reveal_text))
            if ctx.mode == "notice":
                return _static("text/html", _page(ctx.notice_title, ctx.notice_text))
            return _static("text/html", _locked_page())
        if path == "/app.js":
            return _static("application/javascript", _JS)
        if path == "/app.css":
            return _static("text/css", _CSS)
        if path in ("/api/health", "/api/vault/status"):
            return _json(200, {"ok": False, "locked": True, "mode": ctx.mode})
        return _json(404, {"ok": False})
    if req.method == "POST":
        if not origin_ok(h.get("origin", ""), h.get("host", "")):
            return _json(403, {"ok": False, "error": "bad request"})
        if h.get("content-type", "").split(";")[0].strip().lower() != "application/json" or len(req.body) > MAX_BODY:
            return _json(400, {"ok": False, "error": "bad request"})
        try:
            data = json.loads(req.body.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError
        except (ValueError, UnicodeDecodeError):
            return _json(400, {"ok": False, "error": "bad request"})
        if path == "/api/vault/unlock" and ctx.mode == "locked":
            return _unlock(data, ctx)
        if path == "/api/vault/ack" and ctx.mode == "reveal":
            return _ack(data, ctx, req)
        return _json(404, {"ok": False})
    return _json(405, {"ok": False})


def _is_local(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip).is_loopback
    except ValueError:
        return False


def _unlock(data: dict, ctx: Context) -> Response:
    t0 = ctx.clock()

    def pad():
        left = ctx.min_response_s - (ctx.clock() - t0)
        if left > 0:
            ctx.sleep(left)

    secret = data.get("secret")
    if not isinstance(secret, str) or not (1 <= len(secret) <= 300):
        return _json(400, {"ok": False, "error": "bad request"})
    allowed, retry = ctx.limiter.check()
    if not allowed:
        # the secret is not evaluated: the answer depends only on the counter and the clock
        return _json(429, {"ok": False, "error": "Too many tries. Wait and try again.", "retry_after": retry},
                     {"Retry-After": str(retry)})
    if not ctx.lock.acquire(blocking=False):
        return _json(429, {"ok": False, "error": "The device is busy. Try again in a moment.", "retry_after": 5},
                     {"Retry-After": "5"})
    try:
        try:
            result = ctx.unlock(secret)
            if result == "key":
                # it opened, but nobody had acknowledged the recovery key: a new one was issued, and this page now
                # shows it (device screen only); the volume stays closed until it is acknowledged (audit D-1)
                text = ctx.load_reveal()
                ctx.limiter.record_success()
                ctx.reveal_text, ctx.mode = text, "reveal"
                pad()
                return _json(200, {"ok": True, "key": True})
            ok = bool(result)
        except Exception:  # noqa: BLE001  infrastructure failure: not the person's fault, not counted
            pad()
            return _json(503, {"ok": False, "error": UNAVAILABLE})
        if ok:
            ctx.limiter.record_success()
            pad()
            resp = _json(200, {"ok": True, "starting": True})
            try:
                if ctx.after_unlock:
                    ctx.after_unlock()
            finally:
                ctx.done.set()       # always: the page must free port 3000 so the tutor can start
            return resp
        delay = ctx.limiter.record_failure()
        pad()
        body = {"ok": False, "error": GENERIC_FAIL}
        if delay:
            body["retry_after"] = delay
        return _json(403, body)
    finally:
        ctx.lock.release()


def _ack(data: dict, ctx: Context, req: Request) -> Response:
    if not (ctx.reveal_allow_lan or _is_local(req.client_ip)):
        return _json(403, {"ok": False, "error": "bad request"})
    typed = re.sub(r"[\s\-]", "", str(data.get("confirm", ""))).upper()
    want = re.sub(r"[\s\-]", "", ctx.reveal_text).upper()[-4:]
    if len(typed) != 4 or typed != want:
        return _json(403, {"ok": False, "error": "Those are not the last four characters of the key."})
    if ctx.ack is not None:
        try:
            done = bool(ctx.ack(typed))
        except Exception:  # noqa: BLE001
            done = False
        if not done:
            return _json(503, {"ok": False, "error": "That did not finish. Try again, or ask the person who set it up."})
    if ctx.on_ack:
        ctx.on_ack()
    ctx.done.set()
    return _json(200, {"ok": True})


# ---- pages ------------------------------------------------------------------------------------------

def _page(title: str, text: str) -> str:
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;")  # noqa: E731
    return (f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>{esc(title)}</title><link rel=stylesheet href=/app.css><main><h1>{esc(title)}</h1><p>{esc(text)}</p></main>")


def _locked_page() -> str:
    return ("<!doctype html><html><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>OKAE is locked</title><link rel=stylesheet href=/app.css></head><body><main>"
            "<h1 id=t>This device is locked</h1>"
            "<p id=p>Student data stays unreadable until the school's USB stick is plugged in and the device is restarted, "
            "or the teacher types the passphrase here.</p>"
            "<label id=l for=s>Passphrase or recovery key</label>"
            "<input id=s type=password autocomplete=off autocapitalize=off spellcheck=false maxlength=300>"
            "<button id=b type=button>Unlock</button><p id=m role=status aria-live=polite></p>"
            "</main><script src=/app.js></script></body></html>")


def _reveal_page(key_text: str) -> str:
    safe = re.sub(r"[^A-Z2-7\-]", "", key_text.upper())
    return ("<!doctype html><html><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>Write down the recovery key</title><link rel=stylesheet href=/app.css></head><body><main>"
            "<h1>Write down the recovery key</h1>"
            "<p>This key opens the device if the school's stick and the teacher's passphrase are both lost. "
            "It is shown once and cannot be shown again. Write it on paper and give it to the person who keeps "
            "recovery keys for this school. Do not photograph it and do not save it on a computer.</p>"
            f"<pre id=k>{safe}</pre>"
            "<label for=c>Type the last four characters to confirm you have copied it</label>"
            "<input id=c maxlength=8 autocomplete=off><button id=b type=button>I have written it down</button>"
            "<p id=m role=status aria-live=polite></p></main><script src=/app.js></script></body></html>")


_CSS = ("body{font:18px/1.5 system-ui,sans-serif;margin:0;background:#0f1d19;color:#eef3f0}"
        "main{max-width:34rem;margin:8vh auto;padding:0 1.25rem}h1{font-weight:600}"
        "input{display:block;width:100%;box-sizing:border-box;font:inherit;padding:.7rem;margin:.4rem 0 1rem;border-radius:.4rem;border:1px solid #6b8;background:#14261f;color:inherit}"
        "button{font:inherit;padding:.7rem 1.2rem;border-radius:.4rem;border:0;background:#58b894;color:#08130f;min-height:48px}"
        "#k{font:1.5rem/1.6 ui-monospace,monospace;word-break:break-all;background:#14261f;padding:1rem;border-radius:.4rem}"
        "#m{min-height:2rem}")

_JS = r"""
(function(){
var es=(navigator.language||'').slice(0,2)==='es';
var T={wrong:es?'Eso no desbloqueó el dispositivo.':'That did not unlock the device.',
 wait:es?'Demasiados intentos. Espera ':'Too many tries. Wait ',sec:es?' s.':' s.',
 start:es?'Desbloqueado. Iniciando el tutor…':'Unlocked. Starting the tutor…',
 net:es?'No se pudo conectar.':'Could not reach the device.',ack:es?'Eso no coincide.':'That does not match.',done:es?'Listo. Continuando…':'Done. Continuing…'};
var $=function(i){return document.getElementById(i)};
if(es&&$('t')){$('t').textContent='Este dispositivo está bloqueado';$('l').textContent='Frase de acceso o clave de recuperación';$('b').textContent='Desbloquear';
 $('p').textContent='Los datos de los estudiantes siguen ilegibles hasta que se conecte la memoria USB de la escuela y se reinicie el dispositivo, o el docente escriba la frase de acceso aquí.';}
function post(url,body,cb){var x=new XMLHttpRequest();x.open('POST',url);x.setRequestHeader('Content-Type','application/json');
 x.onload=function(){var j={};try{j=JSON.parse(x.responseText)}catch(e){}cb(x.status,j)};x.onerror=function(){cb(0,{})};x.send(JSON.stringify(body))}
function poll(){var x=new XMLHttpRequest();x.open('GET','/api/health');x.onload=function(){var j={};try{j=JSON.parse(x.responseText)}catch(e){}
 if(j&&j.locked===undefined&&j.curriculum_chunks){location.href='/';return}setTimeout(poll,2000)};x.onerror=function(){setTimeout(poll,2000)};x.send()}
var b=$('b');if(!b)return;
if($('s')){b.onclick=function(){b.disabled=true;$('m').textContent='';
 post('/api/vault/unlock',{secret:$('s').value},function(st,j){$('s').value='';b.disabled=false;
  if(st===200&&j&&j.key){location.reload();return}
  if(st===200){$('m').textContent=T.start;b.disabled=true;poll();}
  else if(st===429||(j&&j.retry_after)){$('m').textContent=T.wait+(j.retry_after||'')+T.sec}
  else if(st===403){$('m').textContent=T.wrong}
  else{$('m').textContent=(j&&j.error)||T.net}})};
 $('s').addEventListener('keydown',function(e){if(e.key==='Enter')b.onclick()});}
else{b.onclick=function(){post('/api/vault/ack',{confirm:$('c').value},function(st,j){
 if(st===200){$('m').textContent=T.done;b.disabled=true;setTimeout(function(){location.href='/'},3000)}else{$('m').textContent=(j&&j.error)||T.ack}})}}
})();
"""


# ---- http.server wrapper ----------------------------------------------------------------------------

def serve(ctx: Context, host: str = "0.0.0.0", port: int = 3000) -> None:  # pragma: no cover  (exercised in the VM tests)
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 10

        def log_message(self, *a):  # never log request lines: a path or header could carry something private
            pass

        def _do(self):
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if 0 <= n <= MAX_BODY else b""
            if n > MAX_BODY:
                r = _json(413, {"ok": False})
            else:
                r = handle(Request(self.command, self.path, dict(self.headers.items()), body, self.client_address[0]), ctx)
            self.send_response(r.status)
            for k, v in r.headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(r.body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(r.body)

        do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = do_OPTIONS = _do

    srv = ThreadingHTTPServer((host, port), H)
    srv.daemon_threads = True
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    ctx.done.wait()
    time.sleep(1.0)       # let the last response flush
    srv.shutdown()
    srv.server_close()
    if ctx.after_close:       # the port is free now, so the tutor can bind it
        ctx.after_close()
