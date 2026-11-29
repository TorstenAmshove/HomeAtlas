import copy
import json

from app import knx_graph
from tests.knx_helpers import sources


def _g(src=None):
    return knx_graph.build_graph(src if src is not None else sources())


def _edges(graph, type_=None, src=None, dst=None):
    return [e for e in graph["edges"] if (type_ is None or e["type"] == type_)
            and (src is None or e["src"] == src) and (dst is None or e["dst"] == dst)]


def test_sends_only_first_ga_receives_all():
    g = _g()
    assert [e["dst"] for e in _edges(g, "sends", src="ko:ko1")] == ["ga:1/1/1"]  # not 1/1/9
    assert sorted(e["src"] for e in _edges(g, "receives", dst="ko:ko3")) == ["ga:1/1/1", "ga:1/1/3"]
    ko1 = next(n for n in g["nodes"] if n["id"] == "ko:ko1")
    assert "transmit" in ko1["attrs"]["flags"]
    assert "read" in next(n for n in g["nodes"] if n["id"] == "ko:ko5")["attrs"]["flags"]


def test_group_address_link_order_kept():
    src = sources()
    src["project"]["communication_objects"]["ko1"]["group_address_links"] = ["1/1/9", "1/1/1"]
    assert [e["dst"] for e in _edges(_g(src), "sends", src="ko:ko1")] == ["ga:1/1/9"]


def test_logic_channel_becomes_box():
    g = _g()
    logic = [n for n in g["nodes"] if n["type"] == "logic"]
    assert [n["id"] for n in logic] == ["logic:1.1.1/CH-9"]
    assert {e["dst"] for e in _edges(g, "contains", src=logic[0]["id"])} == {"ko:ko2", "ko:ko5"}
    assert _edges(g, "receives", dst="ko:ko2") and _edges(g, "sends", src="ko:ko5")


def test_placeholders_resolved_and_raw_kept_when_unknown():
    g = {n["id"]: n for n in _g()["nodes"]}
    assert g["ko:ko1"]["attrs"]["text"] == "Taster 4"
    assert g["ch:1.1.1/CH-4"]["label"] == "Eingang 4: Taster 000"
    assert g["ko:ko3"]["attrs"]["text"] == "Schalten ?"  # CH-1 is a definition id, no number; ko3 has none
    assert g["ko:ko3"]["attrs"]["rawText"] == "Schalten {{ChNo}}"
    assert g["ko:ko4"]["attrs"]["text"] == "Gruppe 1 {{Other}}"  # MI-1; unknown placeholder stays
    src = sources()
    src["project"]["communication_objects"]["ko1"]["channel"] = ""
    assert {n["id"]: n for n in _g(src)["nodes"]}["ko:ko1"]["attrs"]["text"] == "Taster ? (KO 1)"


def test_empty_locations_and_functions():
    g = _g()
    assert not [n for n in g["nodes"] if n["type"] in ("room", "ets_function")]
    src = sources()
    src["project"]["locations"] = {"spaces": {"Haus": {"type": "Building", "identifier": "B", "name": "Haus", "spaces": {
        "EG": {"type": "Floor", "identifier": "F", "name": "EG", "spaces": {
            "Flur": {"type": "Room", "identifier": "R", "name": "Flur", "devices": ["1.1.2"]}}}}}}}
    src["project"]["functions"] = {"fn1": {"name": "Licht", "space_id": "R", "usage_text": "Licht",
                                           "group_addresses": {"1/1/1": {}}}}
    g = _g(src)
    assert _edges(g, "contains", "room:B", "room:F") and _edges(g, "installed_in", "dev:1.1.2", "room:R")
    assert _edges(g, "effect_in", "func:fn1", "room:R") and _edges(g, "contains", "func:fn1", "ga:1/1/1")
    assert knx_graph.build_graph({}) == {"meta": {"projectLastModified": "", "xknxprojectVersion": ""},
                                          "nodes": [], "edges": []}


def test_entity_roles_derived_and_ui():
    g = _g()
    binds = _edges(g, "binds", dst="ent:light.decke")
    by_ga = {e["src"]: e["attrs"] for e in binds}
    assert by_ga["ga:1/1/1"] == {"role": "switch", "derived": True}  # has a KNX receiver
    assert by_ga["ga:1/1/2"] == {"role": "state", "derived": True}  # has a KNX sender
    src = sources()
    src["entityConfigs"] = {"light.decke": {"platform": "light", "data": {"knx": {"ga_switch": {"write": "1/1/1", "state": "1/1/2"}}}}}
    ui = {e["src"]: e["attrs"] for e in _edges(_g(src), "binds", dst="ent:light.decke")}
    assert ui["ga:1/1/1"] == {"role": "switch"} and ui["ga:1/1/2"] == {"role": "state"}  # real, not derived


def test_automation_roles_trigger_condition_action():
    g = _g()
    assert _edges(g, "trigger", "auto:automation.trig", "ent:light.decke")
    assert _edges(g, "condition", "auto:automation.cond", "ent:light.decke")
    assert _edges(g, "action", "auto:automation.act", "ent:light.decke")
    node = next(n for n in g["nodes"] if n["id"] == "auto:automation.act")
    assert node["attrs"]["enabled"] is False
    assert not _edges(g, "action", "auto:automation.trig")  # notify.x without entity -> no edge


def test_nested_actions_conditions_and_calls():
    src = sources()
    src["automations"].append({"entityId": "automation.nest", "name": "n", "enabled": True, "config": {
        "triggers": [], "actions": [
            {"if": [{"condition": "state", "entity_id": "binary_sensor.motion", "state": "on"}],
             "then": [{"action": "script.turn_on", "target": {"entity_id": "script.flur"}},
                      {"action": "scene.turn_on", "target": {"entity_id": "scene.abend"}}],
             "else": [{"action": "light.turn_off", "entity_id": "light.decke"}]}]}})
    g = _g(src)
    assert _edges(g, "condition", "auto:automation.nest", "ent:binary_sensor.motion")
    assert _edges(g, "calls", "auto:automation.nest", "script:script.flur")
    assert _edges(g, "calls", "auto:automation.nest", "scene:scene.abend")
    assert _edges(g, "action", "auto:automation.nest", "ent:light.decke")


def test_blueprint_substituted_roles():
    src = sources()
    src["automations"].append({"entityId": "automation.bp", "name": "bp", "enabled": True,
                               "config": {"triggers": [{"entity_id": "binary_sensor.m"}],
                                          "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.decke"}}]}})
    g = _g(src)
    assert _edges(g, "trigger", "auto:automation.bp", "ent:binary_sensor.m")
    assert _edges(g, "action", "auto:automation.bp", "ent:light.decke")


def test_blueprint_fallback_inputs_marked_derived():
    src = sources()
    src["automations"].append({"entityId": "automation.bp", "name": "bp", "enabled": True, "blueprintFallback": True,
                               "config": {"use_blueprint": {"path": "x.yaml", "input": {"a": "light.decke", "b": ["switch.x"], "c": 5}}}})
    edges = _edges(_g(src), "input", "auto:automation.bp")
    assert {e["dst"] for e in edges} == {"ent:light.decke", "ent:switch.x"}
    assert all(e["attrs"] == {"role": "blueprint_input", "derived": True} for e in edges)


def test_scene_group_dashboard_edges():
    src = sources()
    src["scenes"] = [{"entityId": "scene.abend", "name": "Abend", "config": {"entities": {"light.decke": {"state": "on"}}}}]
    src["members"] = {"light.decke": ["light.a", "light.b"]}
    src["dashboards"] = {"": {"title": "Home", "views": [{"cards": [
        {"type": "button", "entity": "light.decke"},
        {"type": "entities", "entities": ["sensor.t", {"entity": "light.a", "tap_action": {"action": "toggle"}}]}]}]},
        "yaml": {"strategy": {"type": "original-states"}}}
    g = _g(src)
    assert _edges(g, "contains", "scene:scene.abend", "ent:light.decke")
    assert next(n for n in g["nodes"] if n["id"] == "ent:light.decke")["type"] == "group"
    assert _edges(g, "contains", "ent:light.decke", "ent:light.a")
    assert _edges(g, "operates", "dash:default", "ent:light.decke")
    assert _edges(g, "shows", "dash:default", "ent:sensor.t")
    assert not [n for n in g["nodes"] if n["id"] == "dash:yaml"]  # strategy dashboards skipped


def test_cycle_and_missing_registry_entry():
    src = sources()
    src["automations"].append({"entityId": "automation.loop", "name": "l", "enabled": True,
                               "config": {"triggers": [{"entity_id": "light.decke"}],
                                          "actions": [{"action": "automation.trigger", "target": {"entity_id": "automation.loop"}}]}})
    src["entitiesByGroup"]["1/1/3"] = [{"platform": "knx", "unique_id": "not-in-registry"}]
    g = _g(src)  # self-reference ignored, unknown unique_id skipped, no exception
    assert not _edges(g, "calls", "auto:automation.loop", "auto:automation.loop")
    assert not _edges(g, "binds", "ga:1/1/3")


def test_collapse_channels_merges_parallel_edges():
    g = _g()
    c = knx_graph.collapse_channels(g)
    assert not [n for n in c["nodes"] if n["type"] == "ko"]
    ch = {n["id"]: n for n in c["nodes"]}["ch:1.1.1/CH-4"]
    assert ch["attrs"]["summary"] == "BE1 · Eingang 4: Taster 000 (Umschalten)"
    sends = _edges(c, "sends", src="ch:1.1.1/CH-4")
    assert len(sends) == 1 and sends[0]["attrs"]["viaKo"] == ["ko:ko1"] and "transmit" in sends[0]["attrs"]["flags"]
    # two KOs of the logic box fold into one box with a receiving and a sending edge
    assert _edges(c, "receives", dst="logic:1.1.1/CH-9") and _edges(c, "sends", src="logic:1.1.1/CH-9")
    # the stored graph is untouched
    assert [n for n in g["nodes"] if n["type"] == "ko"]


def test_output_deterministic_and_no_volatile_or_secret_fields():
    a = _g()
    src = sources()
    src["automations"].reverse()
    src["project"]["group_addresses"] = dict(reversed(list(src["project"]["group_addresses"].items())))
    assert json.dumps(a, sort_keys=True) == json.dumps(_g(src), sort_keys=True)
    text = json.dumps(a)
    assert "secret-text" not in text and "last_triggered" not in text
    secret = copy.deepcopy(sources())
    secret["automations"][0]["name"] = "Tür password=hunter2"
    assert "hunter2" not in json.dumps(_g(secret))


def _module_channels(names: dict[str, str], texts: dict[str, tuple[str, str, int]]):
    """Device 1.1.9: names {channel key: name}, texts {ko: (channel, text, KO number)}."""
    src = sources()
    project = src["project"]
    project["devices"]["1.1.9"] = {"name": "AKS", "channels": {
        k: {"identifier": k, "name": v} for k, v in names.items()}, "communication_object_ids": list(texts)}
    for ko_id, (channel, text, number) in texts.items():
        project["communication_objects"][ko_id] = {"text": text, "channel": channel, "device_address": "1.1.9",
                                                   "number": number, "flags": {"write": True},
                                                   "group_address_links": ["1/1/3"]}
    return {n["id"]: n for n in _g(src)["nodes"]}


def test_chno_never_from_channel_definition_id():
    """Real MDT BE-32000.02: KO 0 in channel `CH-4` "Eingänge A1-P1" is "Eingang A1" in the ETS, not 4."""
    nodes = _module_channels({"CH-4": "Eingänge A1-P1"},
                             {"k0": ("CH-4", "Eingang {{ChNo}}: Taster 000", 0),
                              "k6": ("CH-4", "Eingang {{ChNo}} kurz: Taster 001", 6)})
    assert nodes["ko:k0"]["attrs"]["text"] == "Eingang ?: Taster 000 (KO 0)"
    assert nodes["ko:k0"]["attrs"]["rawText"] == "Eingang {{ChNo}}: Taster 000"
    assert nodes["ko:k6"]["attrs"]["text"] == "Eingang ? kurz: Taster 001 (KO 6)"


def test_chno_from_resolved_channel_name():
    """Real MDT AKS-2416.03: channel "Kanal B: 003 Licht" -> KO "Kanal {{ChNo}}: 003 Licht" is Kanal B."""
    nodes = _module_channels({"MD-1_M-1_MI-1_CH-4": "Kanal B: 003 Licht", "MD-1_M-4_MI-1_CH-4": "Kanal A1-P1",
                              "MD-1_M-7_MI-1_CH-4": "003 Licht"},
                             {"kb": ("MD-1_M-1_MI-1_CH-4", "Kanal {{ChNo}}: 003 Licht", 13),
                              "other": ("MD-1_M-1_MI-1_CH-4", "Kanal {{ChNo}}: Status", 14),
                              "prefix": ("MD-1_M-4_MI-1_CH-4", "Kanal {{ChNo}}", 20),
                              "user": ("MD-1_M-7_MI-1_CH-4", "Kanal {{ChNo}}: 003 Licht", 30)})
    assert nodes["ko:kb"]["attrs"]["text"] == "Kanal B: 003 Licht"
    assert "rawText" in nodes["ko:kb"]["attrs"]
    assert nodes["ko:other"]["attrs"]["text"] == "Kanal ?: Status (KO 14)"  # template does not match
    assert nodes["ko:prefix"]["attrs"]["text"] == "Kanal A1-P1"  # whole name matches the template
    assert nodes["ko:user"]["attrs"]["text"] == "Kanal ?: 003 Licht (KO 30)"


def test_script_has_no_enabled_attr():
    src = sources()
    src["scripts"] = [{"entityId": "script.s1", "name": "s1", "enabled": False, "config": {"sequence": []}}]
    node = next(n for n in _g(src)["nodes"] if n["id"] == "script:script.s1")
    assert "enabled" not in node["attrs"]


def test_same_channel_id_on_two_devices_stays_apart():
    """Two identical MDT actuators both have `MD-1_M-1_MI-1_CH-4`; each KO stays with its device."""
    src = sources()
    project = src["project"]
    for address, ko_id in (("1.0.23", "k23"), ("1.0.24", "k24")):
        project["devices"][address] = {"name": f"AKS {address}", "communication_object_ids": [ko_id],
                                       "channels": {"MD-1_M-1_MI-1_CH-4": {"identifier": "MD-1_M-1_MI-1_CH-4",
                                                                          "name": "Kanal B"}}}
        project["communication_objects"][ko_id] = {"text": "Kanal {{ChNo}}: Licht", "device_address": address,
                                                   "channel": "MD-1_M-1_MI-1_CH-4", "flags": {"write": True},
                                                   "group_address_links": ["1/1/3"]}
    g = _g(src)
    for address, ko_id in (("1.0.23", "k23"), ("1.0.24", "k24")):
        channel = f"ch:{address}/MD-1_M-1_MI-1_CH-4"
        assert _edges(g, "contains", f"dev:{address}", channel)
        assert [e["dst"] for e in _edges(g, "contains", src=channel)] == [f"ko:{ko_id}"]


def test_rooms_by_identifier_same_name_on_two_floors():
    """xknxproject keys spaces by name; functions point at the identifier (`space_id`)."""
    src = sources()
    src["project"]["locations"] = {"Haus": {"type": "Building", "identifier": "P-1_BP-1", "name": "Haus", "spaces": {
        "EG": {"type": "Floor", "identifier": "P-1_BP-2", "name": "EG", "spaces": {
            "Flur": {"type": "Room", "identifier": "P-1_BP-3", "name": "Flur", "devices": ["1.1.1"]}}},
        "OG": {"type": "Floor", "identifier": "P-1_BP-4", "name": "OG", "spaces": {
            "Flur": {"type": "Room", "identifier": "P-1_BP-5", "name": "Flur", "devices": ["1.1.2"]}}}}}}
    src["project"]["functions"] = {"P-1_F-1": {"name": "Licht", "space_id": "P-1_BP-5", "group_addresses": {}}}
    g = _g(src)
    rooms = {n["id"]: n for n in g["nodes"] if n["type"] == "room"}
    assert rooms["room:P-1_BP-3"]["label"] == rooms["room:P-1_BP-5"]["label"] == "Flur"
    assert not [r for r in rooms if "Flur" in r]
    assert _edges(g, "installed_in", "dev:1.1.1", "room:P-1_BP-3") and _edges(g, "installed_in", "dev:1.1.2", "room:P-1_BP-5")
    assert _edges(g, "contains", "room:P-1_BP-4", "room:P-1_BP-5")
    assert [e["dst"] for e in _edges(g, "effect_in", "func:P-1_F-1")] == ["room:P-1_BP-5"]


def test_transmit_with_write_sends_derived():
    """1.0.14 object 46: a window contact input with flags C W T U never sends."""
    src = sources()
    kos = src["project"]["communication_objects"]
    kos["ko1"]["flags"] = {"transmit": True}
    kos["ko5"]["flags"] = {**kos["ko5"]["flags"], "write": True, "transmit": True}
    g = _g(src)
    assert [e["attrs"] for e in _edges(g, "sends", src="ko:ko1")] == [{}]
    assert [e["attrs"].get("derived") for e in _edges(g, "sends", src="ko:ko5")] == [True]


def test_collapse_keeps_derived_only_if_every_ko_is():
    src = sources()
    project = src["project"]
    project["devices"]["1.1.9"] = {"name": "BE", "communication_object_ids": ["a", "b", "c"],
                                   "channels": {"CH-4": {"identifier": "CH-4", "name": "Eingang"},
                                                "CH-5": {"identifier": "CH-5", "name": "Eingang"}}}
    for ko_id, channel, flags in (("a", "CH-4", {"transmit": True}), ("b", "CH-4", {"transmit": True, "write": True}),
                                  ("c", "CH-5", {"transmit": True, "write": True})):
        project["communication_objects"][ko_id] = {"text": "x", "channel": channel, "device_address": "1.1.9",
                                                   "flags": flags, "group_address_links": ["1/1/7"]}
    c = knx_graph.collapse_channels(_g(src))
    assert [e["attrs"].get("derived") for e in _edges(c, "sends", "ch:1.1.9/CH-4", "ga:1/1/7")] == [None]
    assert [e["attrs"].get("derived") for e in _edges(c, "sends", "ch:1.1.9/CH-5", "ga:1/1/7")] == [True]
