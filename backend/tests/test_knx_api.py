import pytest
from fastapi.testclient import TestClient

from app import auth, db, knx_graph, main
from tests.knx_helpers import sources


@pytest.fixture()
def client(temp_db):
    main.app.dependency_overrides[main.current_user] = lambda: {"role": auth.ROLE_MEMBER, "username": "m"}
    try:
        yield TestClient(main.app)
    finally:
        main.app.dependency_overrides.clear()


def _store(src=None):
    return db.save_graph_if_changed(knx_graph.build_graph(src or sources()))["id"]


def test_member_and_admin_allowed(client):
    _store()
    assert client.get("/api/knx/graph").status_code == 200
    main.app.dependency_overrides[main.current_user] = lambda: {"role": auth.ROLE_ADMIN, "username": "a"}
    assert client.get("/api/knx/graph/versions").status_code == 200


def test_unauthenticated_rejected(temp_db):
    main.app.dependency_overrides.clear()
    c = TestClient(main.app)
    assert c.get("/api/knx/graph").status_code == 401 and c.get("/api/knx/graph/versions").status_code == 401


def test_invalid_detail_422(client):
    assert client.get("/api/knx/graph?detail=bogus").status_code == 422


def test_unknown_version_404(client):
    _store()
    assert client.get("/api/knx/graph?version=nope").status_code == 404


def test_empty_db_unavailable(client):
    resp = client.get("/api/knx/graph")
    assert resp.status_code == 200 and resp.json() == {"available": False, "nodes": [], "edges": []}
    assert client.get("/api/knx/graph/versions").json() == []


def test_detail_ko_vs_channel(client):
    version = _store()
    by_channel = client.get("/api/knx/graph").json()
    by_ko = client.get(f"/api/knx/graph?detail=ko&version={version}").json()
    assert by_channel["detail"] == "channel" and by_ko["detail"] == "ko" and by_ko["versionId"] == version
    assert not [n for n in by_channel["nodes"] if n["type"] == "ko"]
    assert [n for n in by_ko["nodes"] if n["type"] == "ko"]
    assert by_ko["meta"]["xknxprojectVersion"] == "3.10.0"


# --- notes and refresh (#275) --------------------------------------------------------------------

def _as(role):
    main.app.dependency_overrides[main.current_user] = lambda: {"role": role, "username": "u"}


def test_notes_member_can_read_not_write(client):
    _store()
    _as(auth.ROLE_ADMIN)
    assert client.put("/api/knx/notes", json={"nodeId": "logic:1.1.1/CH-9", "note": "Hallo"}).status_code == 200
    _as(auth.ROLE_MEMBER)
    got = client.get("/api/knx/notes")
    assert got.status_code == 200 and got.json() == {"logic:1.1.1/CH-9": {"note": "Hallo", "orphaned": False}}
    assert client.put("/api/knx/notes", json={"nodeId": "logic:1.1.1/CH-9", "note": "x"}).status_code == 403
    assert db.list_knx_notes() == {"logic:1.1.1/CH-9": "Hallo"}


def test_notes_member_gets_redacted_admin_gets_original(client):
    """Members never see a plaintext secret; the admin needs the original, or saving an edit would destroy it."""
    _store()
    node, secret = "logic:1.1.1/CH-9", "abcdef123456"
    db.set_knx_note(node, f"Zeile 1\ntoken={secret}")
    db.set_knx_note("logic:gone/CH-1", f"token={secret}")  # orphaned: never goes through the graph
    _as(auth.ROLE_MEMBER)
    resp = client.get("/api/knx/notes")
    assert secret not in resp.text and resp.json()["logic:gone/CH-1"]["orphaned"] is True
    in_graph = next(n for n in client.get("/api/knx/graph").json()["nodes"] if n["id"] == node)["attrs"]["note"]
    assert resp.json()[node]["note"] == in_graph == "Zeile 1\ntoken=[geschwärzt]"
    _as(auth.ROLE_ADMIN)
    assert client.get("/api/knx/notes").json()[node]["note"] == f"Zeile 1\ntoken={secret}"


def test_notes_unauthenticated_401(temp_db):
    main.app.dependency_overrides.clear()
    c = TestClient(main.app)
    assert c.get("/api/knx/notes").status_code == 401
    assert c.put("/api/knx/notes", json={"nodeId": "a", "note": "b"}).status_code == 401
    assert c.post("/api/knx/refresh").status_code == 401


def test_note_unknown_node_404(client):
    _store()
    _as(auth.ROLE_ADMIN)
    assert client.put("/api/knx/notes", json={"nodeId": "logic:9.9.9/CH-1", "note": "x"}).status_code == 404


def test_note_no_graph_404(client):
    _as(auth.ROLE_ADMIN)
    assert client.put("/api/knx/notes", json={"nodeId": "logic:1.1.1/CH-9", "note": "x"}).status_code == 404


def test_note_on_ko_rejected_404(client):
    _store()
    _as(auth.ROLE_ADMIN)
    ko = next(n["id"] for n in db.get_graph()["graph"]["nodes"] if n["type"] == "ko")
    assert client.put("/api/knx/notes", json={"nodeId": ko, "note": "x"}).status_code == 404
    assert db.list_knx_notes() == {}


def test_note_too_long_422(client):
    _store()
    _as(auth.ROLE_ADMIN)
    body = {"nodeId": "logic:1.1.1/CH-9", "note": "a" * 1001}
    assert client.put("/api/knx/notes", json=body).status_code == 422
    assert client.put("/api/knx/notes", json={**body, "note": "a" * 1000}).status_code == 200


def test_note_with_lone_surrogate_422(client):
    _store()
    _as(auth.ROLE_ADMIN)
    resp = client.put("/api/knx/notes", content='{"nodeId": "logic:1.1.1/CH-9", "note": "a\\ud800b"}',
                      headers={"content-type": "application/json"})
    assert resp.status_code == 422
    assert db.list_knx_notes() == {}


def test_note_blank_deletes_even_when_orphaned(client):
    _as(auth.ROLE_ADMIN)
    db.set_knx_note("logic:gone/CH-1", "alt")
    _store()
    assert client.get("/api/knx/notes").json()["logic:gone/CH-1"]["orphaned"] is True
    assert client.put("/api/knx/notes", json={"nodeId": "logic:gone/CH-1", "note": ""}).status_code == 200
    assert db.list_knx_notes() == {}


def test_graph_route_includes_notes(client):
    _store()
    db.set_knx_note("logic:1.1.1/CH-9", "z\n" + "y" * 300)
    for detail in ("channel", "ko"):
        nodes = client.get(f"/api/knx/graph?detail={detail}").json()["nodes"]
        assert next(n for n in nodes if n["id"] == "logic:1.1.1/CH-9")["attrs"]["note"] == "z\n" + "y" * 300


def _fake_read(monkeypatch, result):
    from app import pipeline

    async def fake(log):
        return result
    monkeypatch.setattr(pipeline, "read_knx_graph", fake)


def test_refresh_admin_only(client, monkeypatch):
    _fake_read(monkeypatch, {"changed": True, "available": True, "warnings": []})
    assert client.post("/api/knx/refresh").status_code == 403
    _as(auth.ROLE_ADMIN)
    resp = client.post("/api/knx/refresh")
    assert resp.status_code == 200 and resp.json() == {"changed": True, "available": True, "warnings": []}


def test_refresh_no_account_returns_available_false(client):
    _as(auth.ROLE_ADMIN)
    assert client.post("/api/knx/refresh").json() == {"changed": False, "available": False, "warnings": []}


def test_refresh_read_error_returns_warnings(client, monkeypatch):
    _as(auth.ROLE_ADMIN)
    _fake_read(monkeypatch, {"changed": False, "available": False, "warnings": ["KNX-Verknüpfungen (HA): weg"]})
    resp = client.post("/api/knx/refresh")
    assert resp.status_code == 200 and resp.json()["warnings"] == ["KNX-Verknüpfungen (HA): weg"]


def test_refresh_conflict_while_scan_running_409(client, monkeypatch):
    _as(auth.ROLE_ADMIN)
    _fake_read(monkeypatch, {"changed": True, "available": True, "warnings": []})
    monkeypatch.setattr(db, "running_scan", lambda: {"id": "s"})
    assert client.post("/api/knx/refresh").status_code == 409


def test_put_then_scan_then_explain_links(client, monkeypatch):
    import asyncio
    import json
    from app import probe_auth, tools
    _store()
    _as(auth.ROLE_ADMIN)
    assert client.put("/api/knx/notes", json={"nodeId": "logic:1.1.1/CH-9", "note": "5 min Nachlauf"}).status_code == 200
    account = db.create_account({"category": "homeassistant", "label": "HA", "url": "http://ha:8123",
                                 "username": "", "secret": "tok"})
    db.update_account(account["id"], {"allowProbe": 1})
    changed = sources()
    changed["base"]["project_info"]["last_modified"] = "2026-12-01T00:00:00Z"

    async def fake(url, acc):
        return {"ok": True, "available": True, "error": "", "warnings": [], "sources": changed}
    monkeypatch.setattr(probe_auth, "ha_read_knx_sources", fake)
    assert client.post("/api/knx/refresh").json()["changed"] is True
    out = json.loads(asyncio.run(tools.dispatch("explain_links", {"query": "x", "nodeId": "logic:1.1.1/CH-9"})))
    assert out["ziel"]["notiz"] == "5 min Nachlauf"


# --- chapter on refresh (#275, PR B) --------------------------------------------------------------

def _fake_unchanged(monkeypatch, available=True):
    _fake_read(monkeypatch, {"changed": False, "available": available, "warnings": [] if available else ["weg"]})


def _chapter():
    """All KNX chapters (overview and floors) as one text."""
    return "\n".join(p["bodyMd"] for p in db.list_doc_pages() if p["slug"].startswith("knx-"))


def test_saved_note_appears_in_chapter_after_refresh_with_unchanged_graph(client, monkeypatch):
    _store()
    _as(auth.ROLE_ADMIN)
    _fake_unchanged(monkeypatch)
    client.post("/api/knx/refresh")
    assert "5 min Nachlauf" not in _chapter()
    client.put("/api/knx/notes", json={"nodeId": "logic:1.1.1/CH-9", "note": "5 min Nachlauf"})
    assert "5 min Nachlauf" not in _chapter()  # PUT does not regenerate
    assert client.post("/api/knx/refresh").json()["changed"] is False
    assert "Manuelle Notiz: 5 min Nachlauf" in _chapter()


def test_deleted_note_disappears_from_chapter_after_refresh(client, monkeypatch):
    _store()
    _as(auth.ROLE_ADMIN)
    _fake_unchanged(monkeypatch)
    client.put("/api/knx/notes", json={"nodeId": "logic:1.1.1/CH-9", "note": "weg damit"})
    client.post("/api/knx/refresh")
    assert "weg damit" in _chapter()
    client.put("/api/knx/notes", json={"nodeId": "logic:1.1.1/CH-9", "note": ""})
    client.post("/api/knx/refresh")
    assert "weg damit" not in _chapter()


def test_refresh_without_changes_creates_no_doc_version(client, monkeypatch):
    _store()
    _as(auth.ROLE_ADMIN)
    _fake_unchanged(monkeypatch)
    client.post("/api/knx/refresh")
    count = len(db.list_doc_versions("knx-verknuepfungen"))
    client.post("/api/knx/refresh")
    assert len(db.list_doc_versions("knx-verknuepfungen")) == count


def test_refresh_regenerates_chapter_when_ha_unreachable(client, monkeypatch):
    _store()
    _as(auth.ROLE_ADMIN)
    _fake_unchanged(monkeypatch, available=False)
    assert client.post("/api/knx/refresh").json()["available"] is False
    assert "Wohnzimmer" in _chapter() or "Decke" in _chapter()


def test_refresh_without_stored_graph_writes_no_chapter(client, monkeypatch):
    _as(auth.ROLE_ADMIN)
    _fake_unchanged(monkeypatch, available=False)
    client.post("/api/knx/refresh")
    assert db.get_doc_page("knx-verknuepfungen") is None


def test_refresh_changed_regenerates_only_knx_chapter(client, monkeypatch):
    _store()
    _as(auth.ROLE_ADMIN)
    _fake_read(monkeypatch, {"changed": True, "available": True, "warnings": []})
    client.post("/api/knx/refresh")
    assert {p["slug"] for p in db.list_doc_pages()} == {"knx-verknuepfungen", "knx-zentral-und-uebergreifend"}


def test_refresh_conflict_while_generating_409(client, monkeypatch):
    _as(auth.ROLE_ADMIN)
    _fake_unchanged(monkeypatch)
    from app import docs
    monkeypatch.setattr(docs, "is_generating", lambda: True)
    assert client.post("/api/knx/refresh").status_code == 409


def test_scan_then_refresh_builds_chapter(client, monkeypatch):
    from app import probe_auth
    _as(auth.ROLE_ADMIN)
    account = db.create_account({"category": "homeassistant", "label": "HA", "url": "http://ha:8123",
                                 "username": "", "secret": "tok"})
    db.update_account(account["id"], {"allowProbe": 1})

    async def fake(url, acc):
        return {"ok": True, "available": True, "error": "", "warnings": [], "sources": sources()}
    monkeypatch.setattr(probe_auth, "ha_read_knx_sources", fake)
    assert client.post("/api/knx/refresh").json()["changed"] is True
    assert "## " in _chapter() and "light.decke" in _chapter()


# --- findings (#276) -----------------------------------------------------------------------------------

def _findings_graph():
    """GA 1/1/9 loses its KO flags' effect: add a GA nobody links -> `ga_ohne_ko`."""
    src = sources()
    src["project"]["group_addresses"]["9/9/9"] = {"name": "Verwaist", "address": "9/9/9", "identifier": "GA-99"}
    return src


KEY = "ga_ohne_ko|ga:9/9/9"


def test_findings_member_reads(client):
    _store(_findings_graph())
    body = client.get("/api/knx/findings").json()
    assert body["available"] and body["counts"]["open"] >= 1 and KEY in [i["key"] for i in body["items"]]
    assert client.get("/api/knx/findings?kind=ga_ohne_ko").json()["items"][0]["key"] == KEY
    assert client.get("/api/knx/findings?status=acknowledged").json()["items"] == []


def test_ack_hides_and_unack_restores(client):
    _store(_findings_graph())
    _as(auth.ROLE_ADMIN)
    assert client.put("/api/knx/findings/ack", json={"key": KEY, "reason": " gewollt "}).status_code == 200
    assert KEY not in [i["key"] for i in client.get("/api/knx/findings").json()["items"]]
    done = client.get("/api/knx/findings?status=acknowledged").json()["items"][0]
    assert done["ack"]["reason"] == "gewollt" and done["ack"]["ackedBy"] == "u" and done["revived"] is False
    assert client.delete(f"/api/knx/findings/ack?key={KEY}").status_code == 200
    assert KEY in [i["key"] for i in client.get("/api/knx/findings").json()["items"]]


def test_member_cannot_ack_or_unack(client):
    _store(_findings_graph())
    assert client.put("/api/knx/findings/ack", json={"key": KEY, "reason": "x"}).status_code == 403
    assert client.delete(f"/api/knx/findings/ack?key={KEY}").status_code == 403
    assert db.list_finding_acks() == {}


def test_findings_unauthenticated_401(temp_db):
    main.app.dependency_overrides.clear()
    c = TestClient(main.app)
    assert c.get("/api/knx/findings").status_code == 401
    assert c.put("/api/knx/findings/ack", json={"key": KEY, "reason": "x"}).status_code == 401


def test_ack_requires_reason(client):
    _store(_findings_graph())
    _as(auth.ROLE_ADMIN)
    for reason in ("", "   ", "x" * 501):
        assert client.put("/api/knx/findings/ack", json={"key": KEY, "reason": reason}).status_code == 422


def test_ack_unknown_key_404(client):
    _store(_findings_graph())
    _as(auth.ROLE_ADMIN)
    assert client.put("/api/knx/findings/ack", json={"key": "ga_ohne_ko|ga:0/0/0", "reason": "x"}).status_code == 404


def test_unack_unknown_404(client):
    _as(auth.ROLE_ADMIN)
    assert client.delete("/api/knx/findings/ack?key=nope").status_code == 404


def test_invalid_status_or_kind_422(client):
    assert client.get("/api/knx/findings?status=x").status_code == 422
    assert client.get("/api/knx/findings?kind=x").status_code == 422


def test_member_gets_redacted_reason(client):
    _store(_findings_graph())
    db.set_finding_ack(KEY, "ga_ohne_ko", "ga:9/9/9", next(f["fingerprint"] for f in db.get_graph()["findings"]
                                                         if f["key"] == KEY), "token=abcdef123456", "a")
    member = client.get("/api/knx/findings?status=all").json()["items"]
    assert "abcdef123456" not in str(member)
    _as(auth.ROLE_ADMIN)
    assert "abcdef123456" in str(client.get("/api/knx/findings?status=all").json())


def test_no_graph_unavailable(client):
    assert client.get("/api/knx/findings").json()["available"] is False


def test_ack_survives_new_graph_version(client):
    _store(_findings_graph())
    _as(auth.ROLE_ADMIN)
    client.put("/api/knx/findings/ack", json={"key": KEY, "reason": "gewollt"})
    src = _findings_graph()
    src["base"]["project_info"]["last_modified"] = "2027-01-01T00:00:00Z"
    _store(src)
    assert client.get("/api/knx/findings?status=acknowledged").json()["items"][0]["key"] == KEY


# --- chain per object (#277) ---------------------------------------------------------------------

def test_chain_endpoint_single_hit(client):
    version = _store()
    body = client.get("/api/knx/chain", params={"query": "light.decke"}).json()
    assert body["available"] and body["found"] and body["versionId"] == version and body["center"] == "ent:light.decke"
    assert {n["id"] for n in body["nodes"]} >= {"ent:light.decke", "ga:1/1/1"} and body["depth"] == 2


def test_chain_endpoint_candidates(client):
    _store()
    body = client.get("/api/knx/chain", params={"query": "a"}).json()
    assert body["found"] and body["candidates"] and body["total"] >= 2 and "nodes" not in body


def test_chain_endpoint_node_id_wins(client):
    _store()
    body = client.get("/api/knx/chain", params={"query": "zzz", "nodeId": "ga:1/1/1", "depth": 1}).json()
    assert body["center"] == "ga:1/1/1" and body["depth"] == 1


def test_chain_endpoint_unknown_node_404(client):
    _store()
    assert client.get("/api/knx/chain", params={"nodeId": "nope"}).status_code == 404


def test_chain_endpoint_not_found(client):
    _store()
    assert client.get("/api/knx/chain", params={"query": "gibt-es-nicht-xyz"}).json() == {
        "available": True, "found": False, "query": "gibt-es-nicht-xyz"}


def test_chain_endpoint_no_graph(client):
    assert client.get("/api/knx/chain", params={"query": "x"}).json() == {"available": False}
    assert client.get("/api/knx/chain").status_code == 422


def test_chain_endpoint_note_redacted_for_member_and_admin(client):
    _store()
    db.set_knx_note("ga:1/1/1", "Passwort: geheim123 token=abcdef123456789012345678")
    for role in (auth.ROLE_MEMBER, auth.ROLE_ADMIN):
        main.app.dependency_overrides[main.current_user] = lambda role=role: {"role": role, "username": "u"}
        body = client.get("/api/knx/chain", params={"nodeId": "ga:1/1/1"}).json()
        note = next(n for n in body["nodes"] if n["id"] == "ga:1/1/1")["note"]
        assert note == knx_graph.redact_note("Passwort: geheim123 token=abcdef123456789012345678")


def test_chain_endpoint_overlong_query_422(client):
    assert client.get("/api/knx/chain", params={"query": "x" * 201}).status_code == 422


def test_chain_endpoint_invalid_depth_uses_default(client):
    _store()
    assert client.get("/api/knx/chain", params={"nodeId": "ga:1/1/1", "depth": 99}).json()["depth"] == 4
    assert client.get("/api/knx/chain", params={"nodeId": "ga:1/1/1", "depth": "abc"}).json()["depth"] == 2


def test_chain_endpoint_requires_login(temp_db):
    main.app.dependency_overrides.clear()
    assert TestClient(main.app).get("/api/knx/chain?query=x").status_code == 401
