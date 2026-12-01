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


# --- #274: channels without device entry, sharper roles, reading in actions ---------------------------

def _dali_src():
    src = sources()
    dev = src["project"]["devices"]["1.1.3"]
    dev["channels"] = {}  # the device lists no channel, the KOs still carry one (1.0.5, DALI gateway)
    dev["communication_object_ids"] = ["d1", "d2", "d3"]
    ko = src["project"]["communication_objects"]
    ko.pop("ko4")
    for ko_id, number, mi, text in (("d1", 10, 1, "Schalten G{{GRP_NO}}"), ("d2", 11, 1, "Status G{{GRP_NO}}"),
                                    ("d3", 20, 2, "Schalten G{{GRP_NO}}")):
        ko[ko_id] = {"text": text, "number": number, "channel": f"MD-1_M-2_MI-{mi}_CH-1", "device_address": "1.1.3",
                     "flags": {"write": True}, "group_address_links": []}
    return src


def test_ko_with_channel_but_no_device_channel_gets_own_node():
    g = _g(_dali_src())
    nodes = {n["id"]: n for n in g["nodes"]}
    one, two = nodes["ch:1.1.3/MD-1_M-2_MI-1_CH-1"], nodes["ch:1.1.3/MD-1_M-2_MI-2_CH-1"]
    assert "G1" in one["label"] and "G2" in two["label"]
    assert {e["dst"] for e in _edges(g, "contains", src=one["id"])} == {"ko:d1", "ko:d2"}
    assert _edges(g, "contains", "dev:1.1.3", one["id"])
    collapsed = knx_graph.collapse_channels(g)
    assert {n["id"] for n in collapsed["nodes"] if n["type"] == "channel" and n["id"].startswith("ch:1.1.3")} == {
        one["id"], two["id"]}
    assert "number" not in one["attrs"]


def test_orphan_channel_ids_stable_and_hash_stable():
    assert json.dumps(_g(_dali_src()), sort_keys=True) == json.dumps(_g(_dali_src()), sort_keys=True)


def test_ko_without_channel_stays_on_device():
    src = sources()
    src["project"]["communication_objects"]["ko4"]["channel"] = ""
    g = _g(src)
    assert _edges(g, "contains", "dev:1.1.3", "ko:ko4")
    assert not [n for n in g["nodes"] if n["id"].startswith("ch:1.1.3")][1:]


def test_orphan_channel_same_key_on_two_devices():
    src = _dali_src()
    src["project"]["devices"]["1.1.2"]["channels"] = {}
    src["project"]["communication_objects"]["ko3"]["channel"] = "MD-1_M-2_MI-1_CH-1"
    ids = {n["id"] for n in _g(src)["nodes"] if n["type"] == "channel"}
    assert {"ch:1.1.3/MD-1_M-2_MI-1_CH-1", "ch:1.1.2/MD-1_M-2_MI-1_CH-1"} <= ids


def test_collapse_channels_handles_channel_without_number():
    collapsed = knx_graph.collapse_channels(_g(_dali_src()))
    node = next(n for n in collapsed["nodes"] if n["id"] == "ch:1.1.3/MD-1_M-2_MI-2_CH-1")
    assert node["attrs"]["summary"].startswith("DALI · ")


def _role_src(entities, kos):
    """entities: {entity_id: ga}; kos: {ko_id: (flags, [ga...])}; every GA exists in the project."""
    src = sources()
    src["project"]["communication_objects"] = {
        k: {"text": k, "number": i, "channel": "", "device_address": "1.1.1", "flags": flags,
            "group_address_links": links} for i, (k, (flags, links)) in enumerate(kos.items())}
    src["project"]["devices"]["1.1.1"]["communication_object_ids"] = list(kos)
    src["project"]["group_addresses"] = {ga: {"name": ga, "address": ga} for ga in set(entities.values())}
    src["entitiesByGroup"] = {ga: [{"platform": "knx", "unique_id": f"u-{e}", "ui": False}]
                              for e, ga in entities.items()}
    src["entityRegistry"] = [{"entity_id": e, "platform": "knx", "unique_id": f"u-{e}"} for e in entities]
    src["automations"] = []
    return src


def _roles(graph, entity_id):
    return {(e["src"], e["attrs"]["role"]) for e in _edges(graph, "binds", dst=f"ent:{entity_id}")}


def test_binary_sensor_never_gets_switch_role():
    src = _role_src({"binary_sensor.pm": "1/0/1"},
                    {"a": ({"write": True}, ["1/0/1"]), "b": ({"transmit": True, "write": True}, ["1/0/1"])})
    assert _roles(_g(src), "binary_sensor.pm") == {("ga:1/0/1", "state")}


def test_role_switch_needs_receiver_without_transmit():
    src = _role_src({"light.a": "1/0/2"}, {"act": ({"write": True}, ["1/0/2"])})
    assert _roles(_g(src), "light.a") == {("ga:1/0/2", "switch")}


def test_role_state_needs_sender_without_write():
    src = _role_src({"light.a": "1/0/3"}, {"st": ({"transmit": True}, ["1/0/3"])})
    assert _roles(_g(src), "light.a") == {("ga:1/0/3", "state")}


def test_toggle_button_does_not_decide_role():
    src = _role_src({"light.a": "1/0/4"},
                    {"btn": ({"transmit": True, "write": True}, ["1/0/4"]), "act": ({"write": True}, ["1/0/4"])})
    assert _roles(_g(src), "light.a") == {("ga:1/0/4", "switch")}


def test_role_fallback_both_derived():
    src = _role_src({"light.a": "1/0/5"}, {"btn": ({"transmit": True, "write": True}, ["1/0/5"])})
    g = _g(src)
    assert _roles(g, "light.a") == {("ga:1/0/5", "switch"), ("ga:1/0/5", "state")}
    assert all(e["attrs"].get("derived") for e in _edges(g, "binds"))


def test_cover_and_climate_count_as_writing_domains():
    src = _role_src({"cover.a": "1/0/6", "climate.b": "1/0/7"},
                    {"x": ({"write": True}, ["1/0/6"]), "y": ({"write": True}, ["1/0/7"])})
    g = _g(src)
    assert _roles(g, "cover.a") == {("ga:1/0/6", "switch")} and _roles(g, "climate.b") == {("ga:1/0/7", "switch")}


def test_ui_entity_roles_win():
    src = _role_src({"binary_sensor.pm": "1/0/1"}, {"a": ({"write": True}, ["1/0/1"])})
    src["entityConfigs"] = {"binary_sensor.pm": {"state": "1/0/1"}}
    assert _roles(_g(src), "binary_sensor.pm") == {("ga:1/0/1", "state")}
    assert not any(e["attrs"].get("derived") for e in _edges(_g(src), "binds"))


def test_fixture_pairs_with_both_roles_drop():
    ents = {"binary_sensor.a": "1/0/1", "binary_sensor.b": "1/0/2", "binary_sensor.c": "1/0/3",
            "light.d": "1/0/4", "light.e": "1/0/5", "light.f": "1/0/6"}
    kos = {f"b{i}": ({"transmit": True, "write": True}, [ga]) for i, ga in enumerate(ents.values())}
    kos["rx"] = ({"write": True}, ["1/0/4"])  # actuator input: light.d -> switch only
    kos["tx"] = ({"transmit": True}, ["1/0/5"])  # status output: light.e -> state only
    g = _g(_role_src(ents, kos))
    both = [e for e in ents if len({r for _, r in _roles(g, e)}) > 1]
    assert both == ["light.f"]  # before the change all 6 pairs carried both roles


def test_wait_for_trigger_and_until_while_are_not_actions():
    src = sources()
    src["automations"] = [{"entityId": "automation.w", "name": "w", "enabled": True, "config": {
        "triggers": [], "actions": [
            {"wait_for_trigger": [{"trigger": "state", "entity_id": "binary_sensor.pm"}]},
            {"repeat": {"until": [{"condition": "state", "entity_id": "binary_sensor.until", "state": "off"}],
                        "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.decke"}}]}},
            {"repeat": {"while": [{"condition": "state", "entity_id": "binary_sensor.while", "state": "on"}],
                        "sequence": []}},
            {"choose": [{"conditions": [], "sequence": [
                {"wait_for_trigger": [{"trigger": "state", "entity_id": "binary_sensor.nested"}]}]}]}]}}]
    g = _g(src)
    assert _edges(g, "trigger", "auto:automation.w", "ent:binary_sensor.pm")
    assert _edges(g, "trigger", "auto:automation.w", "ent:binary_sensor.nested")
    assert _edges(g, "condition", "auto:automation.w", "ent:binary_sensor.until")
    assert _edges(g, "condition", "auto:automation.w", "ent:binary_sensor.while")
    assert _edges(g, "action", "auto:automation.w", "ent:light.decke")
    assert not [e for e in _edges(g, "action", "auto:automation.w") if e["dst"].startswith("ent:binary_sensor")]


# --- manual notes (#275) -------------------------------------------------------------------------

def test_apply_notes_pure_and_overrides():
    g = knx_graph.build_graph(sources())
    before = json.dumps(g, sort_keys=True)
    out = knx_graph.apply_notes(g, {"logic:1.1.1/CH-9": "neu", "nope:1": "x"})
    assert json.dumps(g, sort_keys=True) == before
    node = next(n for n in out["nodes"] if n["id"] == "logic:1.1.1/CH-9")
    assert node["attrs"]["note"] == "neu" and len(out["nodes"]) == len(g["nodes"])
    again = knx_graph.apply_notes(out, {"logic:1.1.1/CH-9": "ersetzt"})
    assert next(n for n in again["nodes"] if n["id"] == "logic:1.1.1/CH-9")["attrs"]["note"] == "ersetzt"


def test_apply_notes_keeps_long_note():
    g = knx_graph.build_graph(sources())
    for text in ("a" * 1000, "zeile\n" * 100 + "x" * 100, "b" * 1500):
        out = knx_graph.apply_notes(g, {"logic:1.1.1/CH-9": text})
        note = next(n for n in out["nodes"] if n["id"] == "logic:1.1.1/CH-9")["attrs"]["note"]
        assert note == text[:1000]
        assert ("\n" in note) == ("\n" in text[:1000])


def test_apply_notes_redacts_before_truncating():
    g = knx_graph.build_graph(sources())
    secret = "Bearer " + "A" * 40
    text = "x" * 980 + " " + secret
    out = knx_graph.apply_notes(g, {"logic:1.1.1/CH-9": text})
    note = next(n for n in out["nodes"] if n["id"] == "logic:1.1.1/CH-9")["attrs"]["note"]
    assert "AAAA" not in note and len(note) <= 1000


def test_note_reaches_collapsed_box():
    g = knx_graph.build_graph(sources())
    out = knx_graph.collapse_channels(knx_graph.apply_notes(g, {"logic:1.1.1/CH-9": "n", "ch:1.1.1/CH-4": "k"}))
    notes = {n["id"]: n["attrs"].get("note") for n in out["nodes"]}
    assert notes["logic:1.1.1/CH-9"] == "n" and notes["ch:1.1.1/CH-4"] == "k"


# --- group ranges (#275, ADR-0031) ---------------------------------------------------------------

def _paths(src):
    return {n["id"]: n["attrs"].get("groupPath") for n in knx_graph.build_graph(src)["nodes"] if n["type"] == "ga"}


def test_group_path_on_ga_nodes():
    from tests.knx_helpers import rooms_sources
    paths = _paths(rooms_sources())
    assert paths["ga:1/1/1"] == ["Licht", "EG"] and paths["ga:1/1/2"] == ["Licht", "EG"]
    assert paths["ga:1/1/3"] is None


def test_group_path_changes_hash_once():
    from tests.knx_helpers import rooms_sources, sources
    assert knx_graph.build_graph(sources()) != knx_graph.build_graph(rooms_sources())
    assert knx_graph.build_graph(rooms_sources()) == knx_graph.build_graph(rooms_sources())


def test_group_path_ignores_comment_and_range_bounds():
    import copy
    from tests.knx_helpers import rooms_sources
    a = rooms_sources()
    b = copy.deepcopy(a)
    rng = b["project"]["group_ranges"]["1"]
    rng["comment"], rng["address_start"] = "neu", 1
    rng["group_ranges"]["1/1"]["comment"] = "auch neu"
    assert knx_graph.build_graph(a) == knx_graph.build_graph(b)


def test_missing_group_ranges_no_attr():
    from tests.knx_helpers import rooms_sources
    assert all(v is None for v in _paths(rooms_sources(ranges=False)).values())


def test_malformed_group_ranges_are_ignored():
    from tests.knx_helpers import rooms_sources
    for bad in ("x", [1], {"1": "x"}, {"1": {"name": "", "group_addresses": ["1/1/1"]}},
                {"1": {"name": "A", "group_addresses": "1/1/1"}},
                {"1": {"name": "A", "group_addresses": ["1/1/1"]}, "2": {"name": "B", "group_addresses": ["1/1/1"]}}):
        src = rooms_sources(ranges=False)
        src["project"]["group_ranges"] = bad
        assert _paths(src)["ga:1/1/1"] is None
    deep = cur = {}
    for i in range(20):
        cur["1"] = {"name": f"L{i}", "group_addresses": [], "group_ranges": {}}
        cur = cur["1"]["group_ranges"]
    cur["1"] = {"name": "deep", "group_addresses": ["1/1/1"], "group_ranges": {}}
    src = rooms_sources(ranges=False)
    src["project"]["group_ranges"] = deep
    assert _paths(src)["ga:1/1/1"] is None


def test_group_address_style_in_meta():
    from tests.knx_helpers import rooms_sources
    assert knx_graph.build_graph(rooms_sources())["meta"]["groupAddressStyle"] == "ThreeLevel"
    assert "groupAddressStyle" not in knx_graph.build_graph(rooms_sources(style=""))["meta"]


def test_ga_ko_count():
    """koCount counts distinct KOs linking the GA, flags or not (a KO without flags makes no edge)."""
    src = sources()
    src["project"]["communication_objects"]["ko7"] = {"text": "Ohne Flags", "channel": "CH-9", "device_address": "1.1.1",
                                                      "flags": {}, "group_address_links": ["1/1/3", "1/1/3"]}
    count = {n["id"]: n["attrs"].get("koCount") for n in knx_graph.build_graph(src)["nodes"] if n["type"] == "ga"}
    assert count["ga:1/1/3"] == 2  # ko3 (write) + ko7 (no flags, linked twice counts once)
    assert count["ga:1/1/2"] == 1 and count["ga:1/1/1"] == 2
