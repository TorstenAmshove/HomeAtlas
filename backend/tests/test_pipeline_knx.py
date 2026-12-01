import asyncio

from app import db, pipeline, probe_auth
from tests.knx_helpers import sources


def _go(monkeypatch, result):
    calls = []

    async def fake(url, account):
        calls.append(url)
        if isinstance(result, Exception):
            raise result
        return result
    monkeypatch.setattr(probe_auth, "ha_read_knx_sources", fake)
    logs: list[str] = []
    warnings = asyncio.run(pipeline.read_knx_graph(logs.append))["warnings"]
    return warnings, logs, calls


def _ha(temp_db, allow=1):
    account = db.create_account({"category": "homeassistant", "label": "HA", "url": "http://ha:8123",
                                 "username": "", "secret": "tok"})
    if allow:
        db.update_account(account["id"], {"allowProbe": 1})
    return account


def _events():
    with db._conn() as conn:
        return conn.execute("SELECT * FROM deviceErrorEvents").fetchall()


QUIET = {"ok": True, "available": False, "error": "", "warnings": [], "sources": {}}


def test_no_ha_account_silent(temp_db, monkeypatch):
    warnings, logs, calls = _go(monkeypatch, QUIET)
    assert warnings == [] and calls == [] and db.get_graph() is None


def test_no_knx_integration_silent_no_error_event(temp_db, monkeypatch):
    _ha(temp_db)
    warnings, logs, calls = _go(monkeypatch, QUIET)
    assert calls == ["http://ha:8123"] and warnings == [] and db.get_graph() is None
    assert not _events()


def test_no_project_silent(temp_db, monkeypatch):
    _ha(temp_db)
    warnings, _, _ = _go(monkeypatch, QUIET)
    assert warnings == []


def test_unreleased_account_not_used(temp_db, monkeypatch):
    _ha(temp_db, allow=0)
    _, _, calls = _go(monkeypatch, QUIET)
    assert calls == []


def test_ha_unreachable_warning_keeps_last_version(temp_db, monkeypatch):
    _ha(temp_db)
    ok = {"ok": True, "available": True, "error": "", "warnings": [], "sources": sources()}
    _go(monkeypatch, ok)
    version = db.get_graph()["id"]
    warnings, _, _ = _go(monkeypatch, {"ok": False, "available": False, "error": "nicht erreichbar",
                                       "warnings": [], "sources": {}})
    assert warnings and "nicht erreichbar" in warnings[0]
    assert db.get_graph()["id"] == version and not _events()


def test_exception_does_not_fail_scan(temp_db, monkeypatch):
    _ha(temp_db)
    warnings, _, _ = _go(monkeypatch, RuntimeError("boom"))
    assert warnings and "boom" in warnings[0]


def test_second_scan_unchanged_no_new_version(temp_db, monkeypatch):
    _ha(temp_db)
    ok = {"ok": True, "available": True, "error": "", "warnings": [], "sources": sources()}
    _, logs, _ = _go(monkeypatch, ok)
    assert "neue Version" in logs[-1]
    _, logs, _ = _go(monkeypatch, ok)
    assert "unverändert" in logs[-1] and len(db.list_graph_versions()) == 1


def test_read_knx_graph_result_flags(temp_db, monkeypatch):
    _ha(temp_db)
    ok = {"ok": True, "available": True, "error": "", "warnings": [], "sources": sources()}

    async def fake(url, account):
        return ok
    monkeypatch.setattr(probe_auth, "ha_read_knx_sources", fake)
    first = asyncio.run(pipeline.read_knx_graph(lambda _l: None))
    second = asyncio.run(pipeline.read_knx_graph(lambda _l: None))
    assert (first["changed"], first["available"]) == (True, True)
    assert (second["changed"], second["available"]) == (False, True)


def test_note_survives_second_scan(temp_db, monkeypatch):
    _ha(temp_db)
    ok = {"ok": True, "available": True, "error": "", "warnings": [], "sources": sources()}
    _go(monkeypatch, ok)
    db.set_knx_note("logic:1.1.1/CH-9", "UND aus Präsenz und Dämmerung, 5 min Nachlauf")
    changed = sources()
    changed["base"]["project_info"]["last_modified"] = "2026-12-01T00:00:00Z"
    _go(monkeypatch, {**ok, "sources": changed})  # a real second version
    assert len(db.list_graph_versions()) == 2
    assert db.list_knx_notes() == {"logic:1.1.1/CH-9": "UND aus Präsenz und Dämmerung, 5 min Nachlauf"}


def test_findings_computed_on_scan(temp_db, monkeypatch):
    _ha(temp_db)
    src = sources()
    src["project"]["group_addresses"]["9/9/9"] = {"name": "Verwaist", "address": "9/9/9", "identifier": "GA-99"}
    _go(monkeypatch, {"ok": True, "available": True, "error": "", "warnings": [], "sources": src})
    assert "ga_ohne_ko|ga:9/9/9" in [f["key"] for f in db.get_graph()["findings"]]
