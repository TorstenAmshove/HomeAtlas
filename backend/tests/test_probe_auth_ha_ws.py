"""Home Assistant automation traces over the WebSocket API: only trace/list and trace/get may be
sent, results are redacted and bounded, nothing raises."""
import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest
import websockets

from app import probe_auth

TOKEN = "fake-token-123"


def _run(coro):
    return asyncio.run(coro)


async def _serve(handler):
    server = await websockets.serve(handler, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    return server, f"http://127.0.0.1:{port}"


def _handler(results: dict, seen: list, auth_ok: bool = True):
    async def handle(ws):
        await ws.send(json.dumps({"type": "auth_required"}))
        auth = json.loads(await ws.recv())
        seen.append(auth)
        if not auth_ok:
            await ws.send(json.dumps({"type": "auth_invalid", "message": "Invalid access token"}))
            return
        await ws.send(json.dumps({"type": "auth_ok"}))
        async for raw in ws:
            msg = json.loads(raw)
            seen.append(msg)
            await ws.send(json.dumps({"id": msg["id"], "type": "result", "success": True,
                                      "result": results.get(msg["type"])}))
    return handle


def _with_server(monkeypatch, handler, coro_factory):
    monkeypatch.setattr(probe_auth, "_decode_secret", lambda account: (TOKEN, ""))

    async def main():
        server, url = await _serve(handler)
        try:
            return await coro_factory(url)
        finally:
            server.close()
            await server.wait_closed()
    return _run(main())


def test_handshake_and_trace_list(monkeypatch):
    seen: list = []
    runs = [{"run_id": "r1", "timestamp": {"start": "2026-01-01T10:00:00+00:00", "finish": "x"},
             "state": "stopped", "trigger": "state of binary_sensor.motion", "item_id": "abc"}]
    result = _with_server(monkeypatch, _handler({"trace/list": runs}, seen),
                          lambda url: probe_auth._ha_ws_call(url, {}, "trace/list", {"domain": "automation", "item_id": "abc"}))
    assert result["ok"] is True and result["data"] == runs
    assert seen[0] == {"type": "auth", "access_token": TOKEN}
    assert seen[1]["type"] == "trace/list" and seen[1]["item_id"] == "abc"


@pytest.mark.parametrize("bad", ["trace/list ", "TRACE/LIST", "call_service", "config/auth/list", 5, None])
def test_disallowed_type_rejected(monkeypatch, bad):
    monkeypatch.setattr(probe_auth, "_decode_secret", lambda account: (TOKEN, ""))
    with pytest.raises(ValueError):
        _run(probe_auth._ha_ws_call("http://127.0.0.1:1", {}, bad, {}))


def test_auth_invalid_message_without_token(monkeypatch):
    seen: list = []
    result = _with_server(monkeypatch, _handler({}, seen, auth_ok=False),
                          lambda url: probe_auth._ha_ws_call(url, {}, "trace/list", {}))
    assert result["ok"] is False
    assert TOKEN not in json.dumps(result)


def test_timeout_and_dropped_connection(monkeypatch):
    async def silent(ws):
        await ws.send(json.dumps({"type": "auth_required"}))
        await asyncio.sleep(5)

    async def drop(ws):
        await ws.close()

    monkeypatch.setattr(probe_auth, "_HA_WS_TIMEOUT", 0.3)
    for handler in (silent, drop):
        result = _with_server(monkeypatch, handler,
                              lambda url: probe_auth._ha_ws_call(url, {}, "trace/list", {}))
        assert result["ok"] is False and result["error"]
    # nothing listening
    monkeypatch.setattr(probe_auth, "_decode_secret", lambda account: (TOKEN, ""))
    assert _run(probe_auth._ha_ws_call("http://127.0.0.1:1", {}, "trace/list", {}))["ok"] is False


def test_ws_url_from_http_https_and_path_prefix():
    assert probe_auth._ha_ws_url("http://ha.local:8123") == "ws://ha.local:8123/api/websocket"
    assert probe_auth._ha_ws_url("https://ha.local/") == "wss://ha.local/api/websocket"
    assert probe_auth._ha_ws_url("http://proxy/ha") == "ws://proxy/ha/api/websocket"


def test_trace_without_id_attribute(monkeypatch):
    async def fake_get(url, account, path, params=None, *, as_text=False):
        return {"ok": True, "data": {"entity_id": "automation.yaml_one", "attributes": {}}}
    monkeypatch.setattr(probe_auth, "_ha_get", fake_get)
    result = _run(probe_auth.ha_traces("http://x", {}, "automation.yaml_one"))
    assert result["ok"] is False and "id" in result["error"].lower()


def test_entity_must_be_automation_or_script(monkeypatch):
    result = _run(probe_auth.ha_traces("http://x", {}, "light.kitchen"))
    assert result["ok"] is False


def test_trace_redacted_and_truncated(monkeypatch):
    seen: list = []
    runs = [{"run_id": f"r{i}", "timestamp": {"start": f"2026-01-01T10:{i:02d}:00+00:00"},
             "state": "stopped", "trigger": "x"} for i in range(15)]
    detail = {"trigger": "state password=hunter2", "error": "boom http://u:pw@h/x?token=abc",
              "trace": {"trigger/0": [{"result": {"x": "y" * 30000}}]}, "config": {}}

    async def fake_get(url, account, path, params=None, *, as_text=False):
        return {"ok": True, "data": {"entity_id": "automation.a", "attributes": {"id": "abc"}}}
    monkeypatch.setattr(probe_auth, "_ha_get", fake_get)
    handler = _handler({"trace/list": runs, "trace/get": detail}, seen)
    listed = _with_server(monkeypatch, handler,
                          lambda url: probe_auth.ha_traces(url, {}, "automation.a"))
    assert listed["ok"] and len(listed["runs"]) == 10 and listed["truncated"] and listed["note"]
    assert listed["runs"][0]["run_id"] == "r14"  # newest first
    got = _with_server(monkeypatch, handler,
                       lambda url: probe_auth.ha_traces(url, {}, "automation.a", "r1"))
    text = json.dumps(got)
    assert got["ok"] and "hunter2" not in text and "pw@" not in text and "abc" not in text.replace('"abc"', "")
    assert got["truncated"] and len(text) < 20000


_DOCUMENTED = {
    "trace/list", "trace/get", "system_log/list", "knx/get_knx_project", "knx/get_base_data",
    "knx/get_entities_by_group", "knx/get_entity_config", "knx/query_telegrams",
    "config/entity_registry/list", "lovelace/dashboards/list", "lovelace/config",
    "blueprint/substitute", "config/area_registry/list", "config/device_registry/list",
}


def test_allowlist_is_exactly_the_documented_set():
    assert set(probe_auth._HA_WS_ALLOWED_TYPES) == _DOCUMENTED


@pytest.mark.parametrize("bad", ["knx/create_entity", "knx/project_file_remove", "knx/get_knx_project_x",
                                 "KNX/get_knx_project", "blueprint/save", "blueprint/delete",
                                 "blueprint/import", "config/area_registry/update", "config/area_registry/create",
                                 "config/area_registry/delete", "config/device_registry/update",
                                 "config/device_registry/remove_config_entry", "config/entity_registry/update",
                                 "config/floor_registry/list", 5, None])
def test_write_types_rejected(monkeypatch, bad):
    monkeypatch.setattr(probe_auth, "_decode_secret", lambda account: (TOKEN, ""))
    with pytest.raises(ValueError):
        _run(probe_auth._ha_ws_calls("http://127.0.0.1:1", {}, [("knx/get_base_data", {}), (bad, {})]))


def test_calls_validates_all_before_connecting(monkeypatch):
    seen: list = []

    async def go(url):
        with pytest.raises(ValueError):
            await probe_auth._ha_ws_calls(url, {}, [("knx/get_base_data", {}), ("call_service", {})])
    _with_server(monkeypatch, _handler({}, seen), go)
    assert seen == []  # not even the auth message was sent


def test_calls_error_code_passthrough(monkeypatch):
    async def handle(ws):
        await ws.send(json.dumps({"type": "auth_required"}))
        await ws.recv()
        await ws.send(json.dumps({"type": "auth_ok"}))
        msg = json.loads(await ws.recv())
        await ws.send(json.dumps({"id": msg["id"], "type": "result", "success": False,
                                  "error": {"code": "unknown_command", "message": "Unknown command."}}))
    out = _with_server(monkeypatch, handle,
                       lambda url: probe_auth._ha_ws_calls(url, {}, [("knx/get_base_data", {})]))
    assert out["ok"] is True
    assert out["results"][0]["ok"] is False and out["results"][0]["code"] == "unknown_command"


def test_calls_partial_failure_and_events_ignored(monkeypatch):
    async def handle(ws):
        await ws.send(json.dumps({"type": "auth_required"}))
        await ws.recv()
        await ws.send(json.dumps({"type": "auth_ok"}))
        first = json.loads(await ws.recv())
        second = json.loads(await ws.recv())
        await ws.send(json.dumps({"id": 1, "type": "event", "event": {"x": 1}}))
        await ws.send(json.dumps({"id": second["id"], "type": "result", "success": True, "result": {"b": 2}}))
        await ws.send(json.dumps({"id": first["id"], "type": "result", "success": False,
                                  "error": {"code": "home_assistant_error", "message": "boom"}}))
    out = _with_server(monkeypatch, handle, lambda url: probe_auth._ha_ws_calls(
        url, {}, [("knx/get_knx_project", {}), ("knx/get_base_data", {})]))
    assert out["results"][0]["ok"] is False and out["results"][1] == {"ok": True, "data": {"b": 2}}


# --- #274: KNX telegrams for the assistant (ADR-0029) -------------------------------------------------

def _telegram_handler(per_ga: dict, seen: list, errors: dict | None = None):
    async def handle(ws):
        await ws.send(json.dumps({"type": "auth_required"}))
        await ws.recv()
        await ws.send(json.dumps({"type": "auth_ok"}))
        async for raw in ws:
            msg = json.loads(raw)
            seen.append(msg)
            ga = (msg.get("destinations") or [""])[0]
            if errors and ga in errors:
                await ws.send(json.dumps({"id": msg["id"], "type": "result", "success": False,
                                          "error": {"code": errors[ga], "message": "boom"}}))
                continue
            await ws.send(json.dumps({"id": msg["id"], "type": "result", "success": True,
                                      "result": per_ga.get(ga, {"telegrams": [], "total_count": 0})}))
    return handle


def _tg(ga, source="1.1.1", value=True, direction="Incoming", telegramtype="GroupValueWrite", payload=1):
    return {"timestamp": "2026-11-29T03:00:00+01:00", "source": source, "source_name": "MDT BE1", "destination": ga,
            "destination_name": "Licht", "direction": direction, "telegramtype": telegramtype,
            "payload": payload, "value": value}


def test_knx_telegrams_one_query_per_ga_with_limit_and_start_time(monkeypatch):
    seen: list = []
    handler = _telegram_handler({"1/1/1": {"telegrams": [_tg("1/1/1")], "total_count": 1}}, seen)
    result = _with_server(monkeypatch, handler,
                          lambda url: probe_auth.ha_knx_telegrams(url, {}, ["1/1/1", "1/1/2", "1/1/1", "bad"]))
    queries = [m for m in seen if m.get("type") == "knx/query_telegrams"]
    assert [q["destinations"] for q in queries] == [["1/1/1"], ["1/1/2"]]
    assert all(q["limit"] == 5 and q["start_time"] for q in queries)
    assert {m["type"] for m in seen if "type" in m and m["type"] != "auth"} == {"knx/query_telegrams"}
    start = datetime.fromisoformat(queries[0]["start_time"])
    assert abs((datetime.now(timezone.utc) - start) - timedelta(days=10)) < timedelta(minutes=5)
    assert result["ok"] and [t["ga"] for t in result["telegrams"]] == ["1/1/1"]


def test_knx_telegrams_error_codes_mapped(monkeypatch):
    seen: list = []
    handler = _telegram_handler({"1/1/2": {"telegrams": [_tg("1/1/2")]}}, seen,
                                {"1/1/1": "telegram_store_initializing", "1/1/3": "unknown_command"})
    result = _with_server(monkeypatch, handler,
                          lambda url: probe_auth.ha_knx_telegrams(url, {}, ["1/1/1", "1/1/2", "1/1/3"]))
    assert [t["ga"] for t in result["telegrams"]] == ["1/1/2"]  # a failing GA keeps the others
    assert any("später erneut" in e for e in result["errors"]) and any("Version" in e for e in result["errors"])


def test_knx_telegrams_bounded_and_redacted(monkeypatch):
    seen: list = []
    many = {"telegrams": [_tg("1/1/1", value={"rgb": [1, 2, 3], "x": "y" * 200}) for _ in range(9)]}
    per_ga = {f"1/1/{i}": many for i in range(1, 9)}
    handler = _telegram_handler(per_ga, seen)
    result = _with_server(monkeypatch, handler, lambda url: probe_auth.ha_knx_telegrams(
        url, {}, [f"1/1/{i}" for i in range(1, 9)]))
    assert len([m for m in seen if m.get("type") == "knx/query_telegrams"]) == 6  # at most 6 GAs
    assert len(result["telegrams"]) == 30 and result["truncated"] is True
    assert all(len(t["wert"]) <= 80 for t in result["telegrams"])
    assert result["telegrams"][0]["wert"].startswith('{"rgb"')  # dict via json.dumps
    token = _with_server(monkeypatch, _telegram_handler({"1/1/1": {"telegrams": [
        _tg("1/1/1", value="password=hunter2")]}}, []), lambda url: probe_auth.ha_knx_telegrams(url, {}, ["1/1/1"]))
    assert "hunter2" not in json.dumps(token)


def test_knx_telegrams_outgoing_and_unknown_shape(monkeypatch):
    seen: list = []
    handler = _telegram_handler({"1/1/1": {"telegrams": [_tg("1/1/1", direction="Outgoing"), "junk", 5]},
                                 "1/1/2": {"weird": True}}, seen)
    result = _with_server(monkeypatch, handler, lambda url: probe_auth.ha_knx_telegrams(url, {}, ["1/1/1", "1/1/2"]))
    assert result["ok"] and len(result["telegrams"]) == 1
    assert "Home Assistant selbst" in result["telegrams"][0]["richtung"]


def test_knx_telegrams_ha_read_is_a_status_poll_without_value(monkeypatch):
    # live on #274: HA's GroupValueRead (value null) is answered by the sensor ~40 ms later
    handler = _telegram_handler({"1/1/1": {"telegrams": [
        _tg("1/1/1", direction="Outgoing", telegramtype="GroupValueRead", value=None, payload=None),
        _tg("1/1/1", direction="Incoming", telegramtype="GroupValueResponse", value=True)]}}, [])
    result = _with_server(monkeypatch, handler, lambda url: probe_auth.ha_knx_telegrams(url, {}, ["1/1/1"]))
    read, response = result["telegrams"]
    assert "Status ab" in read["richtung"] and "Automation" not in read["richtung"]
    assert read["wert"] == ""
    assert response["richtung"] == "vom KNX-Bus" and response["wert"] == "true"


def test_knx_telegrams_no_addresses_sends_nothing(monkeypatch):
    result = _run(probe_auth.ha_knx_telegrams("http://x", {}, []))
    assert result == {"ok": True, "error": "", "telegrams": [], "truncated": False, "errors": []}
