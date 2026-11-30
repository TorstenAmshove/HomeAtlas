"""A lone surrogate in a JSON body (escape like "\\ud800") cannot be encoded as UTF-8. Outside auth
(see test_auth_login.py) one shared check rejects it before the route runs: never a 500, nothing
written, nothing echoed (some of these fields are secrets)."""
import json
import sqlite3

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app import auth, crypto, db, deps, llm_providers, main

MARK = "Geheim-4711"
BAD = MARK + "\ud800"


@pytest.fixture()
def client(temp_db, tmp_path, monkeypatch):
    monkeypatch.setattr(crypto, "_KEY_PATH", tmp_path / "secret.key")
    monkeypatch.setattr(crypto, "_cached", None)

    async def no_network(*_args, **_kwargs):
        raise AssertionError("must not contact a provider")
    monkeypatch.setattr(llm_providers, "test_connection", no_network)
    monkeypatch.setattr(llm_providers, "refresh_models", no_network)

    admin = {"id": "u1", "username": "admin", "role": auth.ROLE_ADMIN, "totpEnabled": 1}
    monkeypatch.setattr(main.app, "dependency_overrides",
                        {main.current_user: lambda: admin, main.require_admin: lambda: admin})
    return TestClient(main.app, raise_server_exceptions=False)


def _send(client: TestClient, method: str, url: str, body):
    return client.request(method, url, content=json.dumps(body), headers={"content-type": "application/json"})


def _dump() -> list[str]:
    conn = sqlite3.connect(db.DB_PATH)
    try:
        return list(conn.iterdump())
    finally:
        conn.close()


CASES = [
    ("POST", "/api/systems", {"name": BAD, "kind": "nas"}),
    ("PATCH", "/api/systems/{system}", {"notes": BAD}),
    ("PATCH", "/api/systems/{system}", {"tags": ["ok", BAD]}),
    ("PATCH", "/api/systems/{system}", {"parentId": BAD}),
    ("POST", "/api/systems/{system}/not-duplicate", {"otherId": BAD}),
    ("POST", "/api/systems/{system}/merge", {"removeId": BAD}),
    *[("POST", "/api/accounts", {"label": "L", field: BAD})
      for field in ("systemId", "label", "category", "username", "secret", "passphrase", "url", "notes")],
    ("PATCH", "/api/accounts/{account}", {"notes": BAD}),
    ("PATCH", "/api/accounts/{account}", {"secret": BAD}),
    ("PUT", "/api/accounts/{account}/assignments", [{"targetType": "kind", "targetValue": BAD}]),
    ("PATCH", "/api/settings", {"homeName": BAD}),
    ("PATCH", "/api/settings", {"claudeApiKey": BAD}),
    ("PATCH", "/api/settings", {"defaultCredentialSecret": BAD}),
    ("PATCH", "/api/settings", {"dnsTestNames": [BAD]}),
    ("POST", "/api/settings/mcp-tokens", {"label": BAD}),
    ("POST", "/api/settings/llm/test", {"provider": "CLAUDE", "settings": {"claudeApiKey": BAD}}),
    ("POST", "/api/settings/llm/models", {"provider": "CLAUDE", "settings": {"claudeApiKey": BAD}}),
    ("PUT", "/api/docs/seite", {"bodyMd": BAD}),
    ("PUT", "/api/docs/seite/manual", {"manualMd": BAD}),
    ("POST", "/api/setup", {"homeName": BAD}),
    # the first entry is valid: it must not be stored before the second one fails
    ("POST", "/api/setup", {"systems": [{"name": "Router", "ip": "10.0.0.1"}, {"name": BAD}]}),
    ("POST", "/api/setup", {"systems": [{"name": "Router", "password": BAD}]}),
    ("POST", "/api/setup", {"accounts": [{"label": "L", "secret": BAD}]}),
    ("POST", "/api/diagnostics", {"tool": BAD}),
    ("POST", "/api/diagnostics", {"tool": "ping", "args": {"host": BAD}}),
    ("POST", "/api/diagnostics/dns", {"names": [BAD]}),
    ("POST", "/api/chats/{chat}/messages", {"message": BAD}),
    ("PUT", "/api/knx/notes", {"nodeId": "logic:1", "note": BAD}),
    ("POST", "/api/systems", {"name": "NAS", "kind": "nas", BAD: 1}),  # a key counts too
]


@pytest.mark.parametrize("method,url,body", CASES, ids=[f"{m} {u} {json.dumps(b)[:60]}" for m, u, b in CASES])
def test_lone_surrogate_is_422_without_writing_or_echoing(client, method, url, body):
    ids = {"system": db.create_system({"name": "NAS", "kind": "nas", "ip": "10.0.0.7"})["id"],
           "account": db.create_account({"label": "L", "secretEnc": crypto.encrypt("alt")})["id"],
           "chat": db.create_chat(user_id="u1")["id"]}
    db.upsert_doc_page("seite", "thema", "Titel", "Text", "", 1)
    before = _dump()
    resp = _send(client, method, url.format(**ids), body)
    assert resp.status_code == 422
    assert MARK not in resp.text
    assert isinstance(resp.json()["detail"], str)
    assert _dump() == before


def test_raw_surrogate_bytes_are_422_too(client):
    """json.loads decodes with `surrogatepass`, so the escape is not the only way in."""
    resp = client.post("/api/systems", content=b'{"kind": "nas", "name": "a\xed\xa0\x80"}',
                       headers={"content-type": "application/json"})
    assert resp.status_code == 422


def test_surrogate_pair_is_stored_unchanged(client):
    resp = _send(client, "POST", "/api/systems", {"name": "NAS \U0001f600", "kind": "nas"})
    assert resp.status_code == 200
    assert db.get_system(resp.json()["system"]["id"])["name"] == "NAS \U0001f600"


def test_broken_and_too_deeply_nested_json_keep_their_4xx(client):
    for content, status in ((b"{", 422), (b"", 422), (b"[" * 200_000, 400)):
        resp = client.post("/api/systems", content=content, headers={"content-type": "application/json"})
        assert resp.status_code == status, content[:5]


def test_route_without_body_ignores_unparsable_body(client):
    for content in (b"", b"{", b"\xff", b"[" * 200_000):
        assert client.request("GET", "/api/systems", content=content).status_code == 200


def test_like_broken_json_it_is_rejected_before_the_login_check(client):
    main.app.dependency_overrides.clear()
    assert client.post("/api/setup", content=b"{", headers={"content-type": "application/json"}).status_code == 422
    assert _send(client, "POST", "/api/setup", {"homeName": BAD}).status_code == 422
    assert _send(client, "POST", "/api/setup", {"homeName": "ok"}).status_code == 401


def test_every_route_outside_auth_has_the_check():
    missing = [route.path for route in main.app.routes
               if isinstance(route, APIRoute) and route.endpoint.__module__ != "app.routes.auth"
               and deps.reject_invalid_unicode not in [d.call for d in route.dependant.dependencies]]
    assert missing == []
