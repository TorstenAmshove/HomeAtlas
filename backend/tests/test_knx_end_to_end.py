"""Fixture -> build_graph -> DB -> route: one GA reaches button channels, the actuator channel, the
HA entity and automations that trigger, check and switch it (issue #273, AK2)."""
from fastapi.testclient import TestClient

from app import auth, db, knx_graph, main
from tests.knx_helpers import sources


def test_ga_connects_buttons_actuator_entity_and_automations(temp_db):
    db.save_graph_if_changed(knx_graph.build_graph(sources()))
    main.app.dependency_overrides[main.current_user] = lambda: {"role": auth.ROLE_MEMBER, "username": "m"}
    try:
        data = TestClient(main.app).get("/api/knx/graph").json()
    finally:
        main.app.dependency_overrides.clear()
    nodes = {n["id"]: n for n in data["nodes"]}
    ga = "ga:1/1/1"
    assert nodes[ga]["label"] == "Licht Decke schalten"

    def edges(type_):
        return [e for e in data["edges"] if e["type"] == type_]
    assert [e["src"] for e in edges("sends") if e["dst"] == ga] == ["ch:1.1.1/CH-4"]  # button channel
    assert [e["dst"] for e in edges("receives") if e["src"] == ga] == ["ch:1.1.2/CH-1"]  # actuator channel
    assert any(e["src"] == ga and e["dst"] == "ent:light.decke" for e in edges("binds"))
    assert any(e["src"] == "auto:automation.trig" and e["dst"] == "ent:light.decke" for e in edges("trigger"))
    assert any(e["src"] == "auto:automation.cond" and e["dst"] == "ent:light.decke" for e in edges("condition"))
    assert any(e["src"] == "auto:automation.act" and e["dst"] == "ent:light.decke" for e in edges("action"))
