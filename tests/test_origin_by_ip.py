"""Sign-in by the box's own private IP works even when the IP is not pinned; names, public IPs
and other private IPs are still rejected (DNS-rebinding defence intact)."""
import app.main as m

CSRF = {"X-CSRF-Token": "tok_o"}


def _post(client, origin, host):
    client.set_cookie("okae_csrf", "tok_o", domain=host.split(":")[0])
    return client.post("/api/chats/new", json={}, headers={**CSRF, "Origin": origin},
                       base_url=f"http://{host}")


def test_origin_rules(client, app_ctx, monkeypatch):
    monkeypatch.setattr(m, "_ALLOWED_ORIGINS", ("http://okae-dev.local:3000",))
    # the box at its own private address: accepted (401 = past the origin check, not signed in)
    assert _post(client, "http://192.168.0.94:3000", "192.168.0.94:3000").status_code == 401
    assert _post(client, "http://192.168.4.1:3000", "192.168.4.1:3000").status_code == 401
    # DNS rebinding: a name that resolves to the box, Origin == Host, not pinned -> rejected
    assert _post(client, "http://evil.example:3000", "evil.example:3000").status_code == 403
    # public IP literal, and a different private IP than the one addressed -> rejected
    assert _post(client, "http://8.8.8.8:3000", "8.8.8.8:3000").status_code == 403
    assert _post(client, "http://192.168.1.50:3000", "192.168.0.94:3000").status_code == 403
    # the pinned name still works
    assert _post(client, "http://okae-dev.local:3000", "okae-dev.local:3000").status_code == 401
