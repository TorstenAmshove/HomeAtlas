import json

from app import knx_chain, knx_graph
from tests.test_knx_graph import _dali_src


def _n(nid, typ, label, **attrs):
    return {"id": nid, "type": typ, "label": label, "attrs": attrs}


def _e(src, dst, typ, **attrs):
    return {"src": src, "dst": dst, "type": typ, "attrs": attrs}


def _graph():
    nodes = [_n("ch:btn", "channel", "Taster", summary="BE1 · Taster (Umschalten)"),
             _n("ga:1", "ga", "Licht schalten", address="1/1/1"), _n("ga:2", "ga", "Licht Status", address="1/1/2"),
             _n("ch:act", "channel", "Kanal A", summary="Aktor · Kanal A"),
             _n("ch:vis", "channel", "Visu"), _n("ent:light", "ha_entity", "Decke", entityId="light.decke"),
             _n("ent:sensor", "ha_entity", "Bewegung", entityId="binary_sensor.b"),
             _n("auto:t", "automation", "Folgeschaltung", enabled=True),
             _n("auto:a", "automation", "Nachts an", enabled=False, note="geprüft"),
             _n("logic:l", "logic", "Logik 1"), _n("room:r", "room", "Flur")]
    edges = [_e("ch:btn", "ga:1", "sends", derived=True, viaKo=["ko:1", "ko:2"]), _e("ga:1", "ch:act", "receives"),
             _e("ga:1", "ent:light", "binds", role="switch"), _e("ga:2", "ent:light", "binds", role="state"),
             _e("ch:act", "ga:2", "sends"), _e("ga:2", "ch:vis", "receives"),
             _e("auto:t", "ent:light", "trigger"), _e("auto:a", "ent:light", "action"),
             _e("auto:a", "ent:sensor", "trigger"), _e("ent:light", "room:r", "installed_in"),
             _e("auto:t", "ent:sensor", "condition")]
    return {"nodes": nodes, "edges": edges}


def _by_id(result):
    return {n["id"]: n for n in result["nodes"]}


def _edge(result, src, dst):
    return next(e for e in result["edges"] if e["src"] == src and e["dst"] == dst)


def _chain(centre="ent:light", depth=None, graph=None):
    graph = graph or _graph()
    return knx_chain.chain(graph, next(n for n in graph["nodes"] if n["id"] == centre), depth)


def test_chain_light_entity_full_chain():
    r = _chain()
    nodes = _by_id(r)
    assert r["center"] == "ent:light" and r["depth"] == 2
    assert nodes["ent:light"]["layer"] == 0
    assert nodes["ga:1"]["layer"] == -1 and nodes["ch:btn"]["layer"] == -2 and nodes["ch:act"]["layer"] == 0
    assert nodes["auto:a"]["layer"] == -1 and nodes["ent:sensor"]["layer"] == -2  # automation with its trigger
    assert nodes["ga:2"]["layer"] == 1 and nodes["ch:vis"]["layer"] == 2  # status receiver
    assert nodes["auto:t"]["layer"] == 1  # reacts to the state
    assert "room:r" not in nodes
    assert _edge(r, "ga:2", "ch:vis")["kind"] == "liest" and _edge(r, "ent:light", "ga:2")["kind"] == "liest"
    assert _edge(r, "ent:light", "auto:t")["kind"] == "loest_aus"
    assert _edge(r, "auto:a", "ent:light")["kind"] == "schaltet"


def test_chain_from_automation_center():
    r = _chain("auto:a")
    nodes = _by_id(r)
    assert nodes["auto:a"]["layer"] == 0 and nodes["auto:a"]["note"] == "geprüft" and nodes["auto:a"]["enabled"] is False
    assert nodes["ent:sensor"]["layer"] == -1 and nodes["ent:light"]["layer"] == 1
    assert _edge(r, "ent:sensor", "auto:a")["kind"] == "loest_aus"


def test_chain_marks_derived_edges():
    r = _chain()
    sends = _edge(r, "ch:btn", "ga:1")
    assert sends["derived"] is True and sends["kind"] == "schaltet" and sends["kos"] == 2
    assert not _edge(r, "ga:1", "ent:light")["derived"]


def test_chain_depth_limits_and_clamps():
    one, two = _chain(depth=1), _chain(depth="2")
    assert "ch:btn" in _by_id(one) and "ent:sensor" in _by_id(one)  # trigger of an automation on the entity
    assert "ch:vis" in _by_id(one)
    g = _graph()  # a presence detector behind a logic block that drives the light GA: two actors upstream
    g["nodes"] += [_n("ga:in", "ga", "Eingang"), _n("ch:pm", "channel", "Präsenzmelder")]
    g["edges"] += [_e("logic:l", "ga:1", "sends"), _e("ga:in", "logic:l", "receives"), _e("ch:pm", "ga:in", "sends")]
    assert "logic:l" in _by_id(_chain(depth=1, graph=g)) and "ch:pm" not in _by_id(_chain(depth=1, graph=g))
    assert _by_id(_chain(depth=2, graph=g))["ch:pm"]["layer"] == -4
    assert _chain(depth=0)["depth"] == 1 and _chain(depth=99)["depth"] == 4 and _chain(depth="x")["depth"] == 2
    assert two["depth"] == 2


def test_chain_logic_box_has_inputs_outputs_and_note():
    g = _graph()
    g["nodes"].append(_n("ga:in", "ga", "Eingang", address="2/1/1"))
    g["nodes"][next(i for i, n in enumerate(g["nodes"]) if n["id"] == "logic:l")]["attrs"]["note"] = "Treppenlicht"
    g["edges"] += [_e("ga:in", "logic:l", "receives"), _e("logic:l", "ga:1", "sends"), _e("ch:btn", "ga:in", "sends")]
    r = _chain("logic:l", graph=g)
    nodes = _by_id(r)
    assert nodes["ga:in"]["layer"] == -1 and nodes["ch:btn"]["layer"] == -2 and nodes["ga:1"]["layer"] == 1
    assert nodes["logic:l"]["note"] == "Treppenlicht"


def test_chain_dali_groups_stay_separate_boxes():
    src = _dali_src()
    for ko in ("d1", "d3"):
        src["project"]["communication_objects"][ko]["group_address_links"] = ["1/1/9"]
    g = knx_graph.collapse_channels(knx_graph.build_graph(src))
    r = knx_chain.chain(g, next(n for n in g["nodes"] if n["id"] == "ga:1/1/9"), 1)
    boxes = [n["id"] for n in r["nodes"] if n["id"].startswith("ch:1.1.3/MD-1_M-2_MI-")]
    assert sorted(boxes) == ["ch:1.1.3/MD-1_M-2_MI-1_CH-1", "ch:1.1.3/MD-1_M-2_MI-2_CH-1"]


def test_chain_caps_are_deterministic_and_reported():
    g = _graph()
    for i in range(30):
        g["nodes"].append(_n(f"ch:x{i:02}", "channel", f"Taster {i:02}"))
        g["edges"].append(_e(f"ch:x{i:02}", "ga:1", "sends"))
    r = _chain(graph=g)
    column = [n for n in r["nodes"] if n["layer"] == -2]
    assert len(column) == knx_chain.LAYER_MAX and r["truncated"] is True
    assert {"layer": -2, "count": 20} in r["hidden"]
    assert {"ga:1", "ent:light"} <= set(_by_id(r))  # direct GAs and entities are never cut
    assert json.dumps(r) == json.dumps(_chain(graph=g))


def test_chain_cheaper_path_reached_later_still_counts():
    # ent:m is reached first via automation auto:a1 (one actor) and only then via ga:z (no actor); with depth 1
    # the automation auto:k behind ent:m is within reach over the cheaper path and must not be cut.
    g = {"nodes": [_n("ent:c", "ha_entity", "Ziel"), _n("auto:a1", "automation", "A1"), _n("ga:z", "ga", "Z"),
                   _n("ent:m", "ha_entity", "M"), _n("auto:k", "automation", "K")],
         "edges": [_e("auto:a1", "ent:c", "action"), _e("auto:a1", "ent:m", "trigger"),
                   _e("ga:z", "ent:c", "binds", role="switch"), _e("ga:z", "ent:m", "binds", role="state"),
                   _e("auto:k", "ent:m", "action")]}
    nodes = _by_id(_chain("ent:c", depth=1, graph=g))
    assert nodes["ent:m"]["layer"] == -2 and nodes["auto:k"]["layer"] == -3


def test_chain_switch_ga_also_bound_as_state():
    # HA `state_address` = `address`: the entity binds the switch GA as switch AND state (live 49 GAs). The GA stays
    # a switch GA, the actuator sits in the centre column, and nothing behind the actuator is pulled in downstream.
    g = _graph()
    g["edges"] += [_e("ga:1", "ent:light", "binds", role="state")]
    r = _chain(graph=g)
    nodes = _by_id(r)
    assert nodes["ga:1"]["layer"] == -1 and nodes["ch:act"]["layer"] == 0
    assert _edge(r, "ga:1", "ch:act")["kind"] == "schaltet"
    assert not any(e["src"] == "ent:light" and e["dst"] == "ga:1" for e in r["edges"])
    # a button that also reads the actuator's status reaches the actuator upstream on a detour; it stays in column 0
    g["edges"] += [_e("ga:2", "ch:btn", "receives")]
    assert _by_id(_chain(graph=g))["ch:act"]["layer"] == 0
    other = _graph()  # a GA that a second entity binds as state only stays a switch GA for the actuator
    other["nodes"].append(_n("ent:other", "ha_entity", "Anzeige"))
    other["edges"].append(_e("ga:1", "ent:other", "binds", role="state"))
    assert _edge(_chain(graph=other), "ga:1", "ch:act")["kind"] == "schaltet"


def test_chain_status_reader_is_an_end_point():
    # a toggle button reads the status of this light and of another one, and switches the other light too
    g = _graph()
    g["nodes"] += [_n("ga:o", "ga", "Anderes Licht schalten"), _n("ga:os", "ga", "Anderes Licht Status"),
                   _n("ch:oact", "channel", "Kanal B")]
    g["edges"] += [_e("ga:2", "ch:btn", "receives"), _e("ga:os", "ch:btn", "receives"), _e("ch:btn", "ga:o", "sends"),
                   _e("ga:o", "ch:oact", "receives"), _e("ch:oact", "ga:os", "sends"),
                   _e("ga:os", "ent:x", "binds", role="state")]
    g["nodes"].append(_n("ent:x", "ha_entity", "Anderes Licht"))
    nodes = _by_id(_chain(graph=g))
    assert nodes["ch:btn"]["layer"] == -2  # still the sender of the switch GA
    assert not {"ga:os", "ch:oact", "ga:o"} & set(nodes)  # neither its other status input nor what else it switches
    own = _by_id(_chain("ch:btn", graph=g))  # the button's own chain shows what it reads
    assert own["ga:os"]["layer"] == -1 and own["ga:2"]["layer"] == -1


def test_chain_columns_are_bounded_by_depth():
    # entity -> status GA -> entity -> status GA ... : connectors only, no level is spent
    g = {"nodes": [_n("ent:0", "ha_entity", "E0")], "edges": []}
    for i in range(1, 15):
        g["nodes"].append(_n(f"n:{i}", "ga" if i % 2 else "ha_entity", f"N{i}"))
        prev = "ent:0" if i == 1 else f"n:{i - 1}"
        g["edges"].append(_e(f"n:{i}", prev, "binds", role="state") if i % 2
                          else _e(prev, f"n:{i}", "binds", role="switch"))
    assert max(n["layer"] for n in _chain("ent:0", depth=1, graph=g)["nodes"]) == 4
    assert max(n["layer"] for n in _chain("ent:0", depth=4, graph=g)["nodes"]) == 10


def test_chain_last_level_actor_is_an_end_point():
    nodes = _by_id(_chain(depth=1))
    assert nodes["ch:btn"]["layer"] == -2 and "ch:vis" in nodes  # actors of level 1 are shown ...
    g = _graph()  # the automation reacting to the light keeps what it switches, but nothing behind it at depth 1
    g["nodes"] += [_n("ent:v", "ha_entity", "Ventilator"), _n("ga:v", "ga", "Ventilator Status")]
    g["edges"] += [_e("auto:t", "ent:v", "action"), _e("ga:v", "ent:v", "binds", role="state")]
    one = _by_id(_chain(depth=1, graph=g))
    assert one["ent:v"]["layer"] == 2 and "ga:v" not in one and "ga:v" in _by_id(_chain(depth=2, graph=g))


def test_chain_handles_cycles():
    g = _graph()
    g["nodes"].append(_n("script:s", "script", "Skript"))
    g["edges"] += [_e("script:s", "script:s", "calls"), _e("script:s", "ent:light", "action"),
                   _e("auto:a", "script:s", "calls"), _e("ent:light", "ga:2", "binds", role="state")]
    r = _chain(graph=g)
    assert "script:s" in _by_id(r) and r["center"] == "ent:light"


def test_chain_unlinked_centers():
    g = _graph()
    g["nodes"] += [_n("ch:lone", "channel", "DALI-EVG"), _n("scene:s", "scene", "Abend"), _n("ga:x", "ga", "Leer")]
    g["edges"].append(_e("scene:s", "ent:light", "contains"))
    lone = _chain("ch:lone", graph=g)
    assert [n["id"] for n in lone["nodes"]] == ["ch:lone"] and "keine Gruppenadresse" in lone["hinweis"]
    assert "keine Verknüpfung" in _chain("room:r", graph=g)["hinweis"]
    assert "keine Verknüpfung" in _chain("ga:x", graph=g)["hinweis"]
    scene = _chain("scene:s", graph=g)
    assert _edge(scene, "scene:s", "ent:light")["kind"] == "enthaelt" and "hinweis" not in scene


def test_chain_deterministic_twice_same_output():
    assert json.dumps(_chain()) == json.dumps(_chain())


def test_chain_only_positive_list_fields():
    g = _graph()
    g["nodes"][0]["attrs"]["secret"] = "x"
    r = _chain(graph=g)
    allowed = {"id", "type", "label", "summary", "layer", "row", "note", "address", "entityId", "enabled", "area"}
    assert all(set(n) <= allowed for n in r["nodes"]) and "secret" not in json.dumps(r)
