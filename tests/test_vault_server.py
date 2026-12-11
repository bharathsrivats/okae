"""The locked-mode and reveal pages: no oracle, no student data, bounded input."""
import json

from okae_vault import server as V
from okae_vault import state as ST


def _ctx(unlock=None, **kw):
    now = [1000.0]
    slept = []
    c = V.Context(mode="locked", limiter=ST.RateLimiter(ST.MemoryStore(), lambda: now[0]),
                  unlock=unlock or (lambda s: False), sleep=slept.append, clock=lambda: now[0], **kw)
    c._now, c._slept = now, slept
    return c


def _post(ctx, body, path="/api/vault/unlock", host="192.168.4.1:3000", **hdr):
    h = {"Host": host, "Content-Type": "application/json"}
    h.update(hdr)
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    return V.handle(V.Request("POST", path, h, raw, "192.168.4.20"), ctx)


def _get(ctx, path="/", host="192.168.4.1:3000", ip="192.168.4.20"):
    return V.handle(V.Request("GET", path, {"Host": host}, b"", ip), ctx)


def test_locked_page_serves_no_student_data_and_sets_hardening_headers():
    c = _ctx()
    r = _get(c)
    assert r.status == 200 and b"This device is locked" in r.body
    assert r.headers["Cache-Control"] == "no-store" and "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    assert b"<script>" not in r.body          # no inline script: the CSP forbids it
    for path in ("/api/chat", "/api/students", "/admin", "/api/library", "/static/docs/x"):
        assert _get(c, path).status == 404
    health = json.loads(_get(c, "/api/health").body)
    assert health == {"ok": False, "locked": True, "mode": "locked"}


def test_wrong_passphrase_gives_the_same_answer_whatever_the_guess_looks_like():
    c = _ctx()
    a = _post(c, {"secret": "completely wrong"})
    b = _post(c, {"secret": "x"})
    d = _post(c, {"secret": "ABCD-" * 11 + "ABCD"})
    assert a.status == b.status == d.status == 403
    assert json.loads(a.body) == json.loads(b.body) == json.loads(d.body)


def test_every_unlock_answer_takes_the_minimum_time_right_or_wrong():
    ok, bad = _ctx(unlock=lambda s: True), _ctx()
    _post(ok, {"secret": "right"})
    _post(bad, {"secret": "wrong"})
    assert ok._slept == [2.0] and bad._slept == [2.0]


def test_lockout_after_four_free_tries_and_the_guess_is_not_evaluated_while_locked():
    seen = []
    c = _ctx(unlock=lambda s: seen.append(s) or False)
    for _ in range(5):
        _post(c, {"secret": "nope"})
    n = len(seen)
    r = _post(c, {"secret": "the real passphrase"})
    assert r.status == 429 and json.loads(r.body)["retry_after"] > 0
    assert len(seen) == n, "a locked-out guess must never reach the unlock engine"
    c._now[0] += 40
    assert _post(c, {"secret": "again"}).status == 403 and len(seen) == n + 1


def test_success_returns_200_signals_done_and_resets_the_counter():
    c = _ctx(unlock=lambda s: s == "right one")
    for _ in range(3):
        _post(c, {"secret": "bad"})
    started = []
    c.after_unlock = lambda: started.append(1)
    r = _post(c, {"secret": "right one"})
    assert r.status == 200 and json.loads(r.body)["ok"] and c.done.is_set() and started == [1]
    assert c.limiter.check() == (True, 0)


def test_infrastructure_failure_is_503_and_not_counted_against_the_person():
    def boom(_s):
        raise RuntimeError("cryptsetup missing")
    c = _ctx(unlock=boom)
    for _ in range(8):
        assert _post(c, {"secret": "anything"}).status == 503
    assert c.limiter.check() == (True, 0)
    assert "cryptsetup" not in _post(c, {"secret": "x"}).body.decode()


def test_input_limits_and_origin_rules():
    c = _ctx()
    assert _post(c, b"{not json").status == 400
    assert _post(c, b"[1]").status == 400
    assert _post(c, {"secret": ""}).status == 400 and _post(c, {"secret": "x" * 301}).status == 400
    assert _post(c, {"secret": 5}).status == 400
    assert _post(c, b"x" * 3000).status == 400
    assert _post(c, {"secret": "a"}, **{"Content-Type": "text/plain"}).status == 400
    assert _post(c, {"secret": "a"}, Origin="http://evil.example").status == 403
    same = _post(c, {"secret": "a"}, Origin="http://192.168.4.1:3000")
    assert same.status == 403 and json.loads(same.body)["error"] == V.GENERIC_FAIL   # passed the origin check, wrong guess


def test_dns_rebinding_host_is_refused():
    c = _ctx()
    assert _get(c, host="evil.example.com").status == 400
    assert _get(c, host="").status == 400
    assert _get(c, host="tutor.local:3000").status == 200
    assert _get(c, host="okae-1a2b.local").status == 200
    assert _get(c, host="127.0.0.1:3000").status == 200 and _get(c, host="[::1]:3000").status == 200


def test_busy_unlock_does_not_stack_attempts():
    c = _ctx()
    c.lock.acquire()
    r = _post(c, {"secret": "anything"})
    c.lock.release()
    assert r.status == 429


def _reveal(ip="127.0.0.1", **kw):
    acked = []
    c = V.Context(mode="reveal", reveal_text="ABCD-EFGH-IJKL-MNOP", on_ack=lambda: acked.append(1), **kw)
    c._acked = acked
    return c


def test_reveal_page_shows_the_key_only_on_the_device_screen():
    c = _reveal()
    assert b"ABCD-EFGH-IJKL-MNOP" in V.handle(V.Request("GET", "/", {"Host": "localhost:3000"}, b"", "127.0.0.1"), c).body
    other = V.handle(V.Request("GET", "/", {"Host": "192.168.4.1:3000"}, b"", "192.168.4.20"), c)
    assert b"ABCD" not in other.body
    lan = _reveal(reveal_allow_lan=True)
    assert b"ABCD" in V.handle(V.Request("GET", "/", {"Host": "192.168.4.1:3000"}, b"", "192.168.4.20"), lan).body


def test_ack_needs_the_last_four_characters_and_only_then_deletes():
    c = _reveal()
    h = {"Host": "localhost:3000", "Content-Type": "application/json"}
    def ack(v, ip="127.0.0.1"):
        return V.handle(V.Request("POST", "/api/vault/ack", h, json.dumps({"confirm": v}).encode(), ip), c)
    assert ack("WXYZ").status == 403 and not c._acked and not c.done.is_set()
    assert ack("MNOP", ip="192.168.4.20").status == 403 and not c._acked
    assert ack("m n-o p").status == 200 and c._acked == [1] and c.done.is_set()


def test_locked_mode_has_no_ack_route_and_reveal_mode_has_no_unlock_route():
    assert _post(_ctx(), {"confirm": "x"}, path="/api/vault/ack").status == 404
    c = _reveal()
    r = V.handle(V.Request("POST", "/api/vault/unlock", {"Host": "localhost", "Content-Type": "application/json"}, b'{"secret":"x"}', "127.0.0.1"), c)
    assert r.status == 404


def test_a_successful_unlock_always_stops_the_page_even_with_no_hook():
    """Found on real LUKS in the VM: with no after_unlock hook (the production setup) the page never stopped, so the
    tutor could not take port 3000 after a passphrase unlock."""
    c = _ctx(unlock=lambda s: True)
    assert c.after_unlock is None
    assert _post(c, {"secret": "right"}).status == 200 and c.done.is_set()
