"""Login, second factor and roles (#45). Until now the auth path had no backend
tests at all; these cover the rules the spec marks [Muss]: mandatory TOTP, server-side role checks,
brute-force throttling and single-use TOTP codes."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from app import auth, crypto, db, main, security

PASSWORD = "Korrekt-Pferd-Batterie-9"


@pytest.fixture()
def env(temp_db, tmp_path, monkeypatch):
    monkeypatch.setattr(crypto, "_KEY_PATH", tmp_path / "secret.key")
    monkeypatch.setattr(crypto, "_cached", None)
    monkeypatch.setattr(security, "login_throttle", security.LoginThrottle())
    main.app.dependency_overrides.clear()
    return temp_db


def _user(username: str, role: str = auth.ROLE_ADMIN, totp: bool = True) -> tuple[str, str]:
    salt = "salt-" + username
    user_id = db.create_user(username, auth.hash_password(PASSWORD, salt), salt, role)
    secret = security.generate_totp_secret() if totp else ""
    if totp:
        db.update_user(user_id, {"totpSecretEnc": crypto.encrypt(secret), "totpEnabled": True})
    return user_id, secret


def _code(secret: str, drift: int = 0) -> str:
    return security._code_at(secret, int(time.time()) // 30 + drift)


def _from_peer(host: str) -> TestClient:
    """Client whose TCP peer address is `host` (this Starlette's TestClient cannot set it)."""
    async def app(scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            scope = {**scope, "client": (host, 50000)}
        await main.app(scope, receive, send)
    return TestClient(app)


def _proxied() -> TestClient:
    """Peer is loopback, like nginx talking to the backend (ADR-0003)."""
    return _from_peer("127.0.0.1")


def _login(client: TestClient, username: str, password: str = PASSWORD, code: str = "", ip: str = "10.0.0.5"):
    return client.post("/api/auth/login", json={"username": username, "password": password, "totpCode": code},
                       headers={"X-Real-IP": ip})


# --- login and second factor -----------------------------------------------------------------

def test_login_requires_second_factor_then_succeeds(env):
    _, secret = _user("anna")
    client = _proxied()
    first = _login(client, "anna")
    assert first.status_code == 401 and first.headers.get("X-HomeAtlas-MFA") == "required"
    ok = _login(client, "anna", code=_code(secret))
    assert ok.status_code == 200
    assert client.get("/api/auth/me").json()["user"]["username"] == "anna"


def test_wrong_password_and_wrong_code_are_401(env):
    _, secret = _user("anna")
    client = _proxied()
    assert _login(client, "anna", password="falsch").status_code == 401
    wrong = str((int(_code(secret)) + 1) % 1_000_000).zfill(6)
    assert _login(client, "anna", code=wrong).status_code == 401


def test_totp_code_is_single_use(env):
    _, secret = _user("anna")
    code = _code(secret)
    assert _login(_proxied(), "anna", code=code).status_code == 200
    replay = _login(_proxied(), "anna", code=code)
    assert replay.status_code == 401
    assert replay.headers.get("X-HomeAtlas-MFA") == "required"


def test_older_code_after_newer_one_is_rejected(env):
    _, secret = _user("anna")
    assert _login(_proxied(), "anna", code=_code(secret, drift=0)).status_code == 200
    assert _login(_proxied(), "anna", code=_code(secret, drift=-1)).status_code == 401


def test_unenrolled_session_is_limited_to_enrollment(env):
    _user("bert", totp=False)
    client = _proxied()
    assert _login(client, "bert").status_code == 200
    assert client.get("/api/auth/me").status_code == 200
    assert client.get("/api/systems").status_code == 403
    assert client.post("/api/auth/mfa/setup").status_code == 200


def test_member_cannot_reach_admin_routes(env):
    _, secret = _user("mia", role=auth.ROLE_MEMBER)
    client = _proxied()
    assert _login(client, "mia", code=_code(secret)).status_code == 200
    assert client.get("/api/systems").status_code == 200
    assert client.get("/api/users").status_code == 403
    assert client.get("/api/accounts").status_code == 403
    assert client.get("/api/access-log").status_code == 403


# --- throttling ------------------------------------------------------------------------------

def test_lockout_after_repeated_failures_even_with_correct_password(env):
    _, secret = _user("anna")
    client = _proxied()
    for _ in range(5):
        assert _login(client, "anna", password="falsch").status_code == 401
    locked = _login(client, "anna", code=_code(secret))
    assert locked.status_code == 429
    assert int(locked.headers["Retry-After"]) > 0
    entries = db.list_access_log(10, None, True)
    assert any("gesperrt" in e["detail"] for e in entries)


def test_wrong_codes_count_towards_lockout(env):
    _, secret = _user("anna")
    client = _proxied()
    wrong = str((int(_code(secret)) + 7) % 1_000_000).zfill(6)
    for _ in range(5):
        assert _login(client, "anna", code=wrong).status_code == 401
    assert _login(client, "anna", code=_code(secret)).status_code == 429


def test_lockout_is_per_source_for_the_tight_limit(env):
    _, secret = _user("anna")
    client = _proxied()
    for _ in range(5):
        _login(client, "anna", password="falsch", ip="10.0.0.66")
    assert _login(client, "anna", code=_code(secret), ip="10.0.0.5").status_code == 200


def test_asking_for_the_code_is_not_a_failure(env):
    _user("anna")
    client = _proxied()
    for _ in range(8):
        assert _login(client, "anna").status_code == 401  # password right, code missing
    assert security.login_throttle.retry_after("anna", "10.0.0.5") == 0


def test_throttle_window_expires_and_success_clears():
    now = [1000.0]
    throttle = security.LoginThrottle(clock=lambda: now[0])
    for _ in range(5):
        throttle.record_failure("anna", "1.2.3.4")
    assert throttle.retry_after("anna", "1.2.3.4") > 0
    now[0] += security.LOGIN_WINDOW_SECONDS + 1
    assert throttle.retry_after("anna", "1.2.3.4") == 0
    for _ in range(4):
        throttle.record_failure("Anna", "1.2.3.4")
    throttle.record_success("anna", "1.2.3.4")
    throttle.record_failure("anna", "1.2.3.4")
    assert throttle.retry_after("anna", "1.2.3.4") == 0


def test_ip_limit_covers_many_usernames():
    throttle = security.LoginThrottle(clock=lambda: 0.0)
    for i in range(20):
        throttle.record_failure(f"user{i}", "9.9.9.9")
    assert throttle.retry_after("someone-else", "9.9.9.9") > 0
    assert throttle.retry_after("someone-else", "9.9.9.8") == 0


# --- session lifecycle (#116) ----------------------------------------------------------------

def _client_with(token: str) -> TestClient:
    client = TestClient(main.app)
    client.cookies.set(auth.SESSION_COOKIE_NAME, token)
    return client


def _status(token: str) -> int:
    return _client_with(token).get("/api/auth/me").status_code


def test_invalidate_user_sessions_keep_token(env):
    a, _ = _user("anna")
    b, _ = _user("bert")
    keep, other, foreign = auth.create_session(a), auth.create_session(a), auth.create_session(b)
    assert db.invalidate_user_sessions(a, keep_token=keep) == 1
    assert _status(keep) == 200 and _status(other) == 401 and _status(foreign) == 200
    assert db.invalidate_user_sessions(a) == 1
    assert _status(keep) == 401 and _status(foreign) == 200


def test_password_change_ends_other_sessions(env):
    uid, _ = _user("anna")
    other_id, _ = _user("bert")
    a, b, foreign = auth.create_session(uid), auth.create_session(uid), auth.create_session(other_id)
    resp = _client_with(a).post("/api/auth/password",
                                json={"currentPassword": PASSWORD, "newPassword": "Ganz-Neues-Passwort-77x"})
    assert resp.status_code == 200
    assert _status(a) == 200
    assert _status(b) == 401
    assert _status(foreign) == 200  # other users untouched


def test_failed_password_change_keeps_sessions(env):
    uid, _ = _user("anna")
    a, b = auth.create_session(uid), auth.create_session(uid)
    client = _client_with(a)
    assert client.post("/api/auth/password",
                       json={"currentPassword": "falsch", "newPassword": "Ganz-Neues-Passwort-77x"}).status_code == 400
    assert client.post("/api/auth/password",
                       json={"currentPassword": PASSWORD, "newPassword": "a"}).status_code == 400
    assert _status(a) == 200 and _status(b) == 200


def test_admin_mfa_reset_ends_all_target_sessions(env):
    admin_id, _ = _user("anna")
    target_id, _ = _user("bert")
    admin_tok = auth.create_session(admin_id)
    t1, t2 = auth.create_session(target_id), auth.create_session(target_id)
    resp = _client_with(admin_tok).post(f"/api/users/{target_id}/mfa/reset")
    assert resp.status_code == 200
    assert _status(t1) == 401 and _status(t2) == 401
    assert _status(admin_tok) == 200
    fresh = TestClient(main.app)
    assert _login(fresh, "bert").status_code == 200
    assert fresh.get("/api/auth/me").json()["user"]["totpEnabled"] in (False, 0)
    assert fresh.post("/api/auth/mfa/setup").status_code == 200


def test_self_mfa_reset_ends_own_session(env):
    admin_id, _ = _user("anna")
    tok = auth.create_session(admin_id)
    assert _client_with(tok).post(f"/api/users/{admin_id}/mfa/reset").status_code == 200
    assert _status(tok) == 401
    fresh = TestClient(main.app)
    assert _login(fresh, "anna").status_code == 200
    assert fresh.post("/api/auth/mfa/setup").status_code == 200


def test_mfa_reset_unknown_user_is_404_and_ends_nothing(env):
    admin_id, _ = _user("anna")
    tok = auth.create_session(admin_id)
    assert _client_with(tok).post("/api/users/does-not-exist/mfa/reset").status_code == 404
    assert _status(tok) == 200


# --- Secure cookie (#115) --------------------------------------------------------------------

def _login_cookie(headers: dict | None = None) -> str:
    _, secret = _user("anna")
    client = _proxied()
    resp = client.post("/api/auth/login", json={"username": "anna", "password": PASSWORD,
                                                "totpCode": _code(secret)}, headers=headers or {})
    assert resp.status_code == 200
    return resp.headers["set-cookie"]


def _secure(cookie: str) -> bool:
    return "secure" in cookie.lower().replace(" ", "").split(";")


@pytest.mark.parametrize("headers,env_value,expected", [
    ({}, None, False),
    ({"X-Forwarded-Proto": "https"}, None, True),
    ({"X-Forwarded-Proto": "HTTPS"}, None, True),
    ({"X-Forwarded-Proto": "http"}, None, False),
    ({}, "always", True),
    ({"X-Forwarded-Proto": "https"}, "never", False),
    ({"X-Forwarded-Proto": "https"}, "quatsch", True),
    ({}, "quatsch", False),
])
def test_login_cookie_secure_flag(env, monkeypatch, headers, env_value, expected):
    if env_value is not None:
        monkeypatch.setenv("HOMEATLAS_COOKIE_SECURE", env_value)
    assert _secure(_login_cookie(headers)) is expected


def test_logout_cookie_carries_same_flags(env):
    client = _proxied()
    resp = client.post("/api/auth/logout", headers={"X-Forwarded-Proto": "https"})
    cookie = resp.headers["set-cookie"].lower()
    assert _secure(cookie) and "httponly" in cookie and "samesite=lax" in cookie
    plain = client.post("/api/auth/logout").headers["set-cookie"]
    assert not _secure(plain)


# --- client IP (#115) ------------------------------------------------------------------------

@pytest.mark.parametrize("peer,header,expected", [
    ("127.0.0.1", "10.1.2.3", "10.1.2.3"),
    ("::1", "10.1.2.3", "10.1.2.3"),
    ("::ffff:127.0.0.1", "10.1.2.3", "10.1.2.3"),
    ("192.168.1.9", "10.1.2.3", "192.168.1.9"),
    ("testclient", "10.1.2.3", "testclient"),
    (None, "10.1.2.3", ""),
    ("127.0.0.1", "", "127.0.0.1"),
    ("127.0.0.1", "kein-ip", "127.0.0.1"),
])
def test_client_ip_only_trusts_header_from_loopback(peer, header, expected):
    from app import deps
    headers = {"x-real-ip": header} if header else {}
    assert deps._peer_ip(headers, peer) == expected


def test_throttle_ignores_spoofed_header_from_foreign_peer(env):
    _user("anna")
    client = _from_peer("192.168.1.9")
    for i in range(5):
        client.post("/api/auth/login", json={"username": "anna", "password": "falsch"},
                    headers={"X-Real-IP": f"10.9.9.{i}"})
    assert security.login_throttle.retry_after("anna", "192.168.1.9") > 0


# --- invalid Unicode -------------------------------------------------------------------------
# A lone surrogate is legal as a JSON escape but cannot be encoded as UTF-8, so it must be rejected
# before it reaches PBKDF2 or SQLite. `json.dumps` writes it as the six ASCII characters "\ud800".

LONE = "\ud800"


def _send(client: TestClient, method: str, url: str, body: dict):
    return client.request(method, url, content=json.dumps(body),
                          headers={"content-type": "application/json", "X-Real-IP": "10.0.0.5"})


def _assert_rejected(resp, field: str) -> None:
    assert resp.status_code == 422
    assert [(e["type"], e["loc"]) for e in resp.json()["detail"]] == [("string_unicode", ["body", field])]


@pytest.mark.parametrize("username", ["anna", "niemand"])
def test_login_password_with_lone_surrogate_is_422(env, username):
    _user("anna")
    _assert_rejected(_send(_proxied(), "POST", "/api/auth/login",
                           {"username": username, "password": PASSWORD + LONE}), "password")


def test_login_username_with_lone_surrogate_is_422_and_leaves_no_trace(env):
    _assert_rejected(_send(_proxied(), "POST", "/api/auth/login",
                           {"username": "a" + LONE, "password": "b"}), "username")
    assert security.login_throttle._failures == {}
    assert db.list_access_log() == []


def test_login_username_with_lone_surrogate_is_422_while_ip_is_locked(env):
    for i in range(20):
        security.login_throttle.record_failure(f"name{i}", "10.0.0.5")
    _assert_rejected(_send(_proxied(), "POST", "/api/auth/login",
                           {"username": "a" + LONE, "password": "b"}), "username")


def test_login_with_surrogate_pair_still_works(env):
    """A pair is one valid character (here an emoji), not invalid Unicode."""
    password = PASSWORD + "\U0001f600"
    db.create_user("emil", auth.hash_password(password, "salt"), "salt", auth.ROLE_MEMBER)
    body = {"username": "emil", "password": password}
    assert "\\ud83d\\ude00" in json.dumps(body)
    assert _send(_proxied(), "POST", "/api/auth/login", body).status_code == 200


@pytest.mark.parametrize("field", ["currentPassword", "newPassword"])
def test_password_change_with_lone_surrogate_is_422(env, field):
    uid, _ = _user("anna")
    body = {"currentPassword": PASSWORD, "newPassword": "Neues-Passwort-2024", field: PASSWORD + LONE}
    _assert_rejected(_send(_client_with(auth.create_session(uid)), "POST", "/api/auth/password", body), field)
    assert auth.verify_password(uid, PASSWORD)


@pytest.mark.parametrize("field", ["password", "displayName"])
def test_create_user_with_lone_surrogate_is_422(env, field):
    admin_id, _ = _user("anna")
    body = {"username": "carl", "password": PASSWORD, field: PASSWORD + LONE}
    _assert_rejected(_send(_client_with(auth.create_session(admin_id)), "POST", "/api/users", body), field)
    assert not db.username_taken("carl")


@pytest.mark.parametrize("field", ["newPassword", "displayName"])
def test_update_user_with_lone_surrogate_is_422_and_changes_nothing(env, field):
    admin_id, _ = _user("anna")
    target_id, _ = _user("bert", role=auth.ROLE_MEMBER)
    before = db.get_user_raw(target_id)
    body = {"displayName": "Neuer Name", "newPassword": "Neues-Kennwort-2024", field: PASSWORD + LONE}
    _assert_rejected(_send(_client_with(auth.create_session(admin_id)), "PATCH",
                           f"/api/users/{target_id}", body), field)
    assert db.get_user_raw(target_id) == before
