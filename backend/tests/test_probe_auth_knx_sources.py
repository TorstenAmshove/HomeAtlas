"""`ha_read_knx_sources`: quiet "unavailable" vs. real errors, no 60 limit, bounded concurrency,
GET-only REST, path-injection guard, blueprint substitution with fallback (ADR-0028)."""
import asyncio

import httpx
import pytest

from app import probe_auth

PROJECT = {"communication_objects": {"1": {}}, "devices": {}}


def _run(coro):
    return asyncio.run(coro)


def _ws(monkeypatch, handler):
    calls: list = []

    async def fake(url, account, commands, **kwargs):
        calls.append(list(commands))
        return handler(commands, len(calls))
    monkeypatch.setattr(probe_auth, "_ha_ws_calls", fake)
    monkeypatch.setattr(probe_auth, "_decode_secret", lambda account: ("tok", ""))
    return calls


def _ok(data):
    return {"ok": True, "data": data}


def _round1(base=None, project=None, groups=None, registry=None, dashboards=None, areas=None, devices=None):
    return {"ok": True, "results": [
        base or _ok({"project_info": {}}), project or _ok({"project_loaded": True, "knxproject": PROJECT}),
        groups or _ok({}), registry or _ok([]), dashboards or _ok([]), areas or _ok([]), devices or _ok([])]}


def _rest(monkeypatch, handler):
    real = httpx.AsyncClient

    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real(*args, **kwargs)
    monkeypatch.setattr(probe_auth.httpx, "AsyncClient", factory)


def _states(entities):
    return [{"entity_id": e, "state": "on", "attributes": {"id": e.split(".", 1)[1], "friendly_name": e}}
            for e in entities]


def _basic_rest(states, requests=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if requests is not None:
            requests.append(request)
        if request.url.path == "/api/":
            return httpx.Response(200, json={"message": "API running."})
        if request.url.path == "/api/states":
            return httpx.Response(200, json=states)
        return httpx.Response(200, json={"alias": request.url.path, "triggers": []})
    return handler


def test_unknown_command_means_unavailable(monkeypatch):
    _ws(monkeypatch, lambda c, n: _round1(base={"ok": False, "code": "unknown_command", "error": "x"}))
    out = _run(probe_auth.ha_read_knx_sources("http://ha", {}))
    assert out["ok"] and not out["available"] and not out["error"]


@pytest.mark.parametrize("project", [{"project_loaded": False, "knxproject": {}}, None, {}])
def test_no_project_means_unavailable(monkeypatch, project):
    _ws(monkeypatch, lambda c, n: _round1(project=_ok(project)))
    out = _run(probe_auth.ha_read_knx_sources("http://ha", {}))
    assert out["ok"] and not out["available"]


def test_real_error_is_not_unavailable(monkeypatch):
    _ws(monkeypatch, lambda c, n: {"ok": False, "error": "Home Assistant (WebSocket) nicht erreichbar"})
    out = _run(probe_auth.ha_read_knx_sources("http://ha", {}))
    assert out["ok"] is False and out["error"]
    _ws(monkeypatch, lambda c, n: _round1(base={"ok": False, "code": "home_assistant_error", "error": "boom"}))
    assert _run(probe_auth.ha_read_knx_sources("http://ha", {}))["ok"] is False


def test_all_automations_read_without_limit(monkeypatch):
    _ws(monkeypatch, lambda c, n: _round1() if n == 1 else {"ok": True, "results": [_ok({"url_path": None})] * len(c)})
    names = [f"automation.a{i}" for i in range(150)]
    _rest(monkeypatch, _basic_rest(_states(names)))
    out = _run(probe_auth.ha_read_knx_sources("http://ha", {}))
    assert out["available"] and len(out["sources"]["automations"]) == 150
    assert probe_auth._HA_AUTOMATION_LIMIT == 60  # unchanged for the text fact


def test_concurrency_bounded(monkeypatch):
    _ws(monkeypatch, lambda c, n: _round1() if n == 1 else {"ok": True, "results": [_ok({})] * len(c)})
    running = peak = 0
    real = httpx.AsyncClient

    class Counting(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            nonlocal running, peak
            if request.url.path.startswith("/api/config/"):
                running += 1
                peak = max(peak, running)
                await asyncio.sleep(0.01)
                running -= 1
            return _basic_rest(_states([f"automation.a{i}" for i in range(40)]))(request)

    monkeypatch.setattr(probe_auth.httpx, "AsyncClient",
                        lambda *a, **k: real(*a, **{**k, "transport": Counting()}))
    out = _run(probe_auth.ha_read_knx_sources("http://ha", {}))
    assert len(out["sources"]["automations"]) == 40 and 1 < peak <= probe_auth._KNX_REST_CONCURRENCY


def test_missing_config_skipped(monkeypatch):
    _ws(monkeypatch, lambda c, n: _round1() if n == 1 else {"ok": True, "results": [_ok({})] * len(c)})

    def handler(request):
        if request.url.path == "/api/config/automation/config/a1":
            return httpx.Response(404)
        return _basic_rest(_states(["automation.a1", "automation.a2"]))(request)
    _rest(monkeypatch, handler)
    out = _run(probe_auth.ha_read_knx_sources("http://ha", {}))
    assert [a["entityId"] for a in out["sources"]["automations"]] == ["automation.a2"]


def test_script_id_validated(monkeypatch):
    _ws(monkeypatch, lambda c, n: _round1() if n == 1 else {"ok": True, "results": [_ok({})] * len(c)})
    states = _states(["script.ok_one"]) + [{"entity_id": "script.../x", "state": "off", "attributes": {}},
                                           {"entity_id": "automation.bad", "state": "on",
                                            "attributes": {"id": "../../etc"}}]
    requests: list = []
    _rest(monkeypatch, _basic_rest(states, requests))
    out = _run(probe_auth.ha_read_knx_sources("http://ha", {}))
    assert [s["entityId"] for s in out["sources"]["scripts"]] == ["script.ok_one"]
    assert out["sources"]["automations"] == []
    assert all(".." not in str(r.url) for r in requests)


def test_rest_only_get(monkeypatch):
    _ws(monkeypatch, lambda c, n: _round1() if n == 1 else {"ok": True, "results": [_ok({})] * len(c)})
    requests: list = []
    _rest(monkeypatch, _basic_rest(_states(["automation.a", "script.b", "scene.c"]), requests))
    _run(probe_auth.ha_read_knx_sources("http://ha", {}))
    assert requests and {r.method for r in requests} == {"GET"}
    paths = {r.url.path for r in requests}
    assert {"/api/config/automation/config/a", "/api/config/script/config/b",
            "/api/config/scene/config/c"} <= paths


def _blueprint_states():
    return _states(["automation.bp"])


def test_blueprint_automation_substituted(monkeypatch):
    def handler(commands, n):
        if n == 1:
            return _round1()
        out = []
        for msg_type, payload in commands:
            if msg_type == "blueprint/substitute":
                assert payload == {"domain": "automation", "path": "x.yaml", "input": {"e": "light.a"}}
                out.append(_ok({"substituted_config": {"triggers": [{"entity_id": "light.a"}]}}))
            else:
                out.append(_ok({}))
        return {"ok": True, "results": out}
    _ws(monkeypatch, handler)

    def rest(request):
        if request.url.path.startswith("/api/config/automation/config/"):
            return httpx.Response(200, json={"use_blueprint": {"path": "x.yaml", "input": {"e": "light.a"}}})
        return _basic_rest(_blueprint_states())(request)
    _rest(monkeypatch, rest)
    item = _run(probe_auth.ha_read_knx_sources("http://ha", {}))["sources"]["automations"][0]
    assert item["config"]["triggers"] == [{"entity_id": "light.a"}] and "use_blueprint" not in item["config"]
    assert not item.get("blueprintFallback")


def test_blueprint_substitute_failure_falls_back_to_inputs(monkeypatch):
    def handler(commands, n):
        if n == 1:
            return _round1()
        return {"ok": True, "results": [
            {"ok": False, "code": "unknown_error", "error": "x"} if t == "blueprint/substitute" else _ok({})
            for t, _ in commands]}
    _ws(monkeypatch, handler)

    def rest(request):
        if request.url.path.startswith("/api/config/automation/config/"):
            return httpx.Response(200, json={"use_blueprint": {"path": "x.yaml", "input": {"e": "light.a"}}})
        return _basic_rest(_blueprint_states())(request)
    _rest(monkeypatch, rest)
    out = _run(probe_auth.ha_read_knx_sources("http://ha", {}))
    assert out["ok"] and out["sources"]["automations"][0]["blueprintFallback"] is True
    assert any("Blueprint" in w for w in out["warnings"])


def test_enabled_only_for_automations(monkeypatch):
    """A script's state is running/idle and a scene's its last activation -- run-time state that would
    change the graph hash between two otherwise identical scans."""
    _ws(monkeypatch, lambda c, n: _round1() if n == 1 else {"ok": True, "results": [_ok({})] * len(c)})
    states = [{"entity_id": "automation.a1", "state": "off", "attributes": {"id": "a1"}},
              {"entity_id": "script.s1", "state": "on", "attributes": {}},
              {"entity_id": "scene.sc1", "state": "2026-11-29T20:00:00+00:00", "attributes": {"id": "sc1"}}]
    _rest(monkeypatch, _basic_rest(states))
    src = _run(probe_auth.ha_read_knx_sources("http://ha", {}))["sources"]
    assert src["automations"][0]["enabled"] is False
    assert "enabled" not in src["scripts"][0] and "enabled" not in src["scenes"][0]


def test_areas_reduced_to_names_and_device_areas(monkeypatch):
    areas = _ok([{"area_id": "wohnzimmer", "name": "Wohnzimmer", "icon": "mdi:sofa", "picture": "/x.png"},
                 {"area_id": "", "name": "leer"}, {"area_id": "bad", "name": None}, "kaputt"])
    devices = _ok([{"id": "d1", "area_id": "wohnzimmer", "name": "Aktor", "identifiers": [["knx", "x"]]},
                   {"id": "d2", "area_id": "unbekannt"}, {"id": "d3", "area_id": None}])
    calls = _ws(monkeypatch, lambda c, n: _round1(areas=areas, devices=devices))
    _rest(monkeypatch, _basic_rest([]))
    out = _run(probe_auth.ha_read_knx_sources("http://ha", {}))
    assert ("config/area_registry/list", {}) in calls[0] and ("config/device_registry/list", {}) in calls[0]
    assert out["sources"]["areas"] == {"wohnzimmer": "Wohnzimmer"}  # no icon, picture, rows
    assert out["sources"]["deviceAreas"] == {"d1": "wohnzimmer"}
    assert not out["warnings"]


def test_area_read_failure_is_a_warning_and_the_rest_is_read(monkeypatch):
    failed = {"ok": False, "code": "unauthorized", "error": "Home Assistant lehnt die Abfrage ab: nope"}
    _ws(monkeypatch, lambda c, n: _round1(areas=failed, devices=failed))
    _rest(monkeypatch, _basic_rest(_states(["automation.a1"])))
    out = _run(probe_auth.ha_read_knx_sources("http://ha", {}))
    assert out["ok"] and out["available"] and len(out["sources"]["automations"]) == 1
    assert out["sources"]["areas"] is None and out["sources"]["deviceAreas"] == {}
    assert any("Bereiche" in w for w in out["warnings"]) and any("Geräte" in w for w in out["warnings"])


def test_device_read_failure_keeps_entity_areas(monkeypatch):
    failed = {"ok": False, "code": "x", "error": "boom"}
    _ws(monkeypatch, lambda c, n: _round1(areas=_ok([{"area_id": "a", "name": "A"}]), devices=failed))
    _rest(monkeypatch, _basic_rest([]))
    out = _run(probe_auth.ha_read_knx_sources("http://ha", {}))
    assert out["sources"]["areas"] == {"a": "A"} and out["sources"]["deviceAreas"] == {}
    assert len(out["warnings"]) == 1
