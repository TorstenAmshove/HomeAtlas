"""knx_explain: pure resolve/explain over the collapsed KNX graph (ADR-0029)."""
import json

from app import knx_explain as x
from app import knx_graph
from tests.knx_helpers import sources


def _view(src=None):
    return knx_graph.collapse_channels(knx_graph.build_graph(src if src is not None else sources()))


def _rich():
    src = sources()
    src["scripts"] = [{"entityId": "script.licht", "name": "Lichtskript", "config": {
        "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.decke"}}]}}]
    src["automations"].append({"entityId": "automation.call", "name": "Ruft Skript", "enabled": True, "config": {
        "triggers": [{"trigger": "state", "entity_id": "binary_sensor.pm"}],
        "actions": [{"action": "script.licht"}]}})
    src["scenes"] = [{"entityId": "scene.abend", "name": "Abend", "config": {"entities": {"light.decke": {}}}}]
    src["dashboards"] = {"home": {"title": "Home", "views": [{"cards": [
        {"type": "button", "entity": "light.decke", "tap_action": {"action": "toggle"}}]}]}}
    return src


def _node(graph, query):
    found = x.resolve(graph, query)
    assert "node" in found, found
    return found["node"]


def _ids(section):
    return [i["nodeId"] for i in section["items"]]


def test_resolve_exact_entity_ga_device():
    g = _view()
    assert _node(g, "light.decke")["id"] == "ent:light.decke"
    assert _node(g, "1/1/1")["id"] == "ga:1/1/1"
    assert _node(g, "1.1.1")["id"] == "dev:1.1.1"
    assert _node(g, "BE1")["id"] == "dev:1.1.1"
    assert _node(g, "Licht Decke Status")["id"] == "ga:1/1/2"


def test_ambiguous_name_returns_candidates():
    found = x.resolve(_view(), "licht decke")  # no exact name, two GAs contain it
    assert {c["nodeId"] for c in found["candidates"]} == {"ga:1/1/1", "ga:1/1/2"}
    assert found["total"] == len(found["candidates"]) and "node" not in found


def test_linked_candidates_first_and_underscore_matches_space():
    # live on #274: "100 Spots" hit only the unlinked DALI ballast "EVG1, 100 Spots"
    src = sources()
    src["project"]["devices"]["1.1.2"]["channels"]["CH-17"] = {"name": "EVG1, Decke", "number": 17}
    g = _view(src)
    found = x.resolve(g, "ecke")  # substring stage: entity, GAs, the EVG channel
    assert found["candidates"][-1]["nodeId"] == "ch:1.1.2/CH-17"  # the unlinked channel last
    assert x.resolve(_view(_rich()), "binary sensor.pm")["node"]["id"] == "ent:binary_sensor.pm"
    out = x.explain(g, x.resolve(g, node_id="ch:1.1.2/CH-17")["node"])
    assert "DALI-Gruppe" in out["hinweis"] and out["hinweis"].count("`?`") == 1


def test_candidates_capped_at_10_with_total():
    src = sources()
    for i in range(14):
        src["project"]["group_addresses"][f"5/0/{i}"] = {"name": f"Decke {i}", "address": f"5/0/{i}", "identifier": f"G-{i}"}
    found = x.resolve(_view(src), "ecke 1")  # Decke 1, 10..13
    assert len(found["candidates"]) == 5 and found["total"] == 5
    found = x.resolve(_view(src), "ecke")
    assert len(found["candidates"]) == 10 and found["total"] > 10


def test_unknown_and_empty_query():
    g = _view()
    assert "error" in x.resolve(g, "gibt es nicht")
    assert "error" in x.resolve(g, "   ")


def test_umlaut_and_case_insensitive():
    src = sources()
    src["automations"][0]["name"] = "Küche  Löschen"
    assert _node(_view(src), "küche löschen")["id"] == "auto:automation.trig"
    assert _node(_view(src), "KÜCHE LÖSCHEN")["id"] == "auto:automation.trig"


def test_node_id_picks_candidate():
    g = _view()
    assert x.resolve(g, "ignored", "ga:1/1/2")["node"]["id"] == "ga:1/1/2"


def test_invalid_node_id():
    assert "Unbekannte nodeId" in x.resolve(_view(), "light.decke", "nope")["error"]


def test_who_switches_light_full_chain():
    g = _view(_rich())
    out = x.explain(g, _node(g, "light.decke"))
    who = out["wer_schaltet"]
    assert _ids(who["sicher"]) == ["ch:1.1.1/CH-4"]
    assert "Umschalten" in who["sicher"]["items"][0]["zusammenfassung"]
    assert _ids(who["empfaenger"]) == ["ch:1.1.2/CH-1"]
    assert {"auto:automation.act", "auto:automation.call"} == set(_ids(who["automationen"]))
    assert "script:script.licht" in _ids(who["skripte"])
    assert _ids(who["szenen"]) == ["scene:scene.abend"]
    assert _ids(who["dashboards"]) == ["dash:home"]
    down = out["status_geht_an"]
    assert "auto:automation.trig" in _ids(down["automationenLoesenAus"])
    assert "auto:automation.cond" in _ids(down["automationenPruefenBedingung"])
    assert out["tiefe"] == 2


def test_automations_with_triggers_and_conditions():
    g = _view(_rich())
    out = x.explain(g, _node(g, "light.decke"), depth=2)
    call = next(i for i in out["wer_schaltet"]["automationen"]["items"] if i["nodeId"] == "auto:automation.call")
    assert call["ausloeser"] == ["binary_sensor.pm"]  # via the script, depth 2
    act = next(i for i in out["wer_schaltet"]["automationen"]["items"] if i["nodeId"] == "auto:automation.act")
    assert act["aktiv"] is False and act["ausloeser"] == []
    shallow = x.explain(g, _node(g, "light.decke"), depth=1)
    assert "auto:automation.call" not in _ids(shallow["wer_schaltet"]["automationen"])


def test_derived_senders_listed_separately():
    src = sources()
    src["project"]["communication_objects"]["ko1"]["flags"]["write"] = True  # toggle button: derived
    src["project"]["communication_objects"]["ko6"] = {
        "text": "Sicher", "channel": "CH-4", "device_address": "1.1.1", "number": 9,
        "flags": {"transmit": True}, "group_address_links": ["1/1/1"]}
    g = _view(src)
    out = x.explain(g, _node(g, "light.decke"))
    assert _ids(out["wer_schaltet"]["sicher"]) == ["ch:1.1.1/CH-4"]  # one KO sends for sure
    src["project"]["communication_objects"].pop("ko6")
    g = _view(src)
    out = x.explain(g, _node(g, "light.decke"))
    assert _ids(out["wer_schaltet"]["kannSenden"]) == ["ch:1.1.1/CH-4"] and not out["wer_schaltet"]["sicher"]["items"]


def test_scene_and_script_listed():
    g = _view(_rich())
    out = x.explain(g, _node(g, "light.decke"))
    assert out["wer_schaltet"]["szenen"]["total"] == 1 and out["wer_schaltet"]["skripte"]["total"] == 1
    assert "ausloeser" not in out["wer_schaltet"]["szenen"]["items"][0]


def test_cycle_does_not_loop():
    src = _rich()
    src["scripts"].append({"entityId": "script.zwei", "name": "Zwei", "config": {
        "sequence": [{"action": "script.licht"}, {"action": "light.turn_on", "target": {"entity_id": "light.decke"}}]}})
    src["scripts"][0]["config"]["sequence"].append({"action": "script.zwei"})
    g = _view(src)
    out = x.explain(g, _node(g, "light.decke"), depth=4)
    assert out["wer_schaltet"]["skripte"]["total"] == 2


def test_depth_clamped():
    assert [x.parse_depth(v) for v in (0, -3, "abc", None, True, 9, "3", 1.5)] == [1, 1, 2, 2, 2, 4, 3, 2]
    g = _view()
    assert x.explain(g, _node(g, "light.decke"), depth=99)["tiefe"] == 4
    assert x.explain(g, _node(g, "light.decke"), depth="x")["tiefe"] == 2


def test_sections_capped_and_flagged():
    src = sources()
    for i in range(40):
        src["automations"].append({"entityId": f"automation.a{i}", "name": f"A{i}", "enabled": True, "config": {
            "triggers": [], "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.decke"}}]}})
    g = _view(src)
    section = x.explain(g, _node(g, "light.decke"))["wer_schaltet"]["automationen"]
    assert len(section["items"]) == 25 and section["total"] == 41 and section["truncated"] is True


def test_result_size_bounded():
    src = sources()
    for i in range(60):
        src["automations"].append({"entityId": f"automation.long{i}", "name": "N" * 150, "enabled": True, "config": {
            "triggers": [{"trigger": "state", "entity_id": f"binary_sensor.{'s' * 30}{j}"} for j in range(10)],
            "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.decke"}}]}})
    g = _view(src)
    out = x.explain(g, _node(g, "light.decke"))
    assert len(json.dumps(out, ensure_ascii=False)) <= 12000


def test_unknown_marker_explained_once():
    g = _view()
    text = json.dumps(x.explain(g, _node(g, "light.decke")), ensure_ascii=False)
    assert text.count("steht für die Bezeichnung aus der ETS") == 1
    assert "Ausgang ?" in text  # the project's own text passes through unchanged


def test_unknown_marker_text_occurs_exactly_once():
    g = _view(_rich())
    out = x.explain(g, _node(g, "light.decke"))
    assert json.dumps(out, ensure_ascii=False).count("Bezeichnung aus der ETS") == 1
    assert out["hinweis"].count("Bezeichnung aus der ETS") == 1


def test_target_without_ga():
    src = sources()
    src["entityRegistry"].append({"entity_id": "light.frei", "platform": "hue", "unique_id": "x"})
    src["automations"].append({"entityId": "automation.q", "name": "Q", "enabled": True, "config": {
        "triggers": [], "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.frei"}}]}})
    g = _view(src)
    out, gas = x.explain_full(g, _node(g, "light.frei"))
    assert gas == [] and out["wer_schaltet"]["sicher"]["items"] == []
    assert _ids(out["wer_schaltet"]["automationen"]) == ["auto:automation.q"]
    empty = x.explain(_view(), {"id": "ent:light.nix", "type": "ha_entity", "label": "nix", "attrs": {}})
    assert "keine Verknüpfung" in empty["hinweis"]


def test_entity_without_graph_node():
    assert "error" in x.resolve(_view(), "light.gibtesnicht")


def test_non_entity_target_lists_neighbours():
    g = _view(_rich())
    out = x.explain(g, _node(g, "automation.call"))
    assert "wer_schaltet" not in out
    assert {i["nodeId"] for i in out["nachbarn"]["ausgehend"]["items"]} >= {"script:script.licht"}
    assert {i["nodeId"] for i in out["nachbarn"]["ausgehend"]["items"]} >= {"ent:binary_sensor.pm"}


def test_actuator_channel_target_follows_the_chain():
    # live on #274: "Wer schaltet 100 Spots?" resolved to the DALI channel and listed only neighbours
    g = _view(_rich())
    out = x.explain(g, x.resolve(g, node_id="ch:1.1.2/CH-1")["node"])
    who = out["wer_schaltet"]
    assert _ids(who["sicher"]) == ["ch:1.1.1/CH-4"]
    assert "ch:1.1.2/CH-1" not in _ids(who["sicher"]) + _ids(who["kannSenden"]) + _ids(who["empfaenger"])
    assert _ids(out["haEntitaeten"]) == ["ent:light.decke"]
    assert {"auto:automation.act", "auto:automation.call"} <= set(_ids(who["automationen"]))
    assert _ids(who["dashboards"]) == ["dash:home"]
    assert "auto:automation.trig" in _ids(out["status_geht_an"]["automationenLoesenAus"])
    assert _NO_CHAIN not in out["hinweis"]


_NO_CHAIN = x._NO_CHAIN_NOTE


def test_admin_note_passed_through_when_present():
    g = _view()
    for node in g["nodes"]:
        if node["id"] == "ch:1.1.1/CH-4":
            node["attrs"]["note"] = "Taster am Eingang"
    out = x.explain(g, _node(g, "light.decke"))
    assert out["wer_schaltet"]["sicher"]["items"][0]["notiz"] == "Taster am Eingang"
    assert "notiz" not in x.explain(_view(), _node(_view(), "light.decke"))["wer_schaltet"]["sicher"]["items"][0]


def test_dali_label_with_ko_number_and_question_mark():
    src = sources()
    src["project"]["communication_objects"]["ko3"]["number"] = 7
    g = _view(src)
    out = x.explain(g, _node(g, "light.decke"))
    assert "Schalten ? (KO 7)" in out["wer_schaltet"]["empfaenger"]["items"][0]["zusammenfassung"]


def test_logic_inputs_followed_with_depth():
    src = sources()
    src["project"]["communication_objects"]["ko5"]["group_address_links"] = ["1/1/1"]  # logic sends on 1/1/1
    src["project"]["communication_objects"]["ko7"] = {
        "text": "Praesenz", "channel": "CH-1", "device_address": "1.1.2", "flags": {"transmit": True},
        "group_address_links": ["1/1/9"]}  # sends on the logic block's input GA
    g = _view(src)
    deep = x.explain(g, _node(g, "light.decke"), depth=2)
    assert "logic:1.1.1/CH-9" in _ids(deep["wer_schaltet"]["kannSenden"]) + _ids(deep["wer_schaltet"]["sicher"])
    inputs = deep["wer_schaltet"]["logikEingaenge"]["items"]
    assert inputs and all(i["ueber"].startswith("Logik ") for i in inputs)
    shallow = x.explain(g, _node(g, "light.decke"), depth=1)
    assert shallow["wer_schaltet"]["logikEingaenge"]["items"] == []


def test_resolve_sender():
    g = _view()
    assert x.resolve_sender(g, "1.1.1", "1/1/1") == {
        "geraet": "BE1", "kanaele": ["BE1 · Eingang 4: Taster 000 (Umschalten)"]}
    assert x.resolve_sender(g, "1.1.2", "1/1/1") == {"geraet": "Aktor", "kanaele": []}
    assert x.resolve_sender(g, "9.9.9", "1/1/1") is None


def _central_src():
    """Actuator KO ko3 (switch GA 1/1/1) also receives the central GA 15/7/5; a logic block sends on it. A second
    KO of the same channel (lock object) receives 15/7/9, which a further channel sends on."""
    src = sources()
    ga = src["project"]["group_addresses"]
    for addr in ("15/7/5", "15/7/9"):
        ga[addr] = {"name": f"Zentral {addr}", "address": addr, "identifier": f"G-{addr}"}
    cos = src["project"]["communication_objects"]
    cos["ko3"]["group_address_links"].append("15/7/5")
    cos["ko8"] = {"text": "Sperren", "channel": "CH-1", "device_address": "1.1.2",
                  "flags": {"write": True, "communication": True}, "group_address_links": ["15/7/9"]}
    cos["ko6"] = {"text": "Zentral Aus", "channel": "CH-9", "device_address": "1.1.1",
                  "flags": {"transmit": True, "communication": True}, "group_address_links": ["15/7/5"]}
    cos["ko9"] = {"text": "Sperrsender", "channel": "CH-5", "device_address": "1.1.1",
                  "flags": {"transmit": True, "communication": True}, "group_address_links": ["15/7/9"]}
    dev = src["project"]["devices"]
    dev["1.1.1"]["channels"]["CH-5"] = {"identifier": "CH-5", "name": "Sperre"}
    dev["1.1.1"]["communication_object_ids"] += ["ko6", "ko9"]
    dev["1.1.2"]["communication_object_ids"].append("ko8")
    return src


def _all_senders(out):
    who = out["wer_schaltet"]
    return {i["nodeId"]: i for i in who["sicher"]["items"] + who["kannSenden"]["items"]}


def test_entity_follows_extra_gas_of_the_switching_ko():
    g = _view(_central_src())
    out = x.explain(g, _node(g, "light.decke"))
    senders = _all_senders(out)
    assert senders["logic:1.1.1/CH-9"]["ueber"].startswith("Zusatz-GA 15/7/5")
    assert "ueber" not in senders["ch:1.1.1/CH-4"]  # direct sender stays unmarked
    assert "ch:1.1.1/CH-5" not in senders  # other KO of the channel: not a switching GA
    assert out["hinweis"].count("Zusatz-GA") == 1


def test_sender_on_direct_and_extra_ga_listed_once_without_ueber():
    src = _central_src()
    src["project"]["communication_objects"]["ko10"] = {  # same channel, second KO: sends on the central GA
        "text": "Zentral", "channel": "CH-4", "device_address": "1.1.1",
        "flags": {"transmit": True, "communication": True}, "group_address_links": ["15/7/5"]}
    src["project"]["devices"]["1.1.1"]["communication_object_ids"].append("ko10")
    g = _view(src)
    entry = _all_senders(x.explain(g, _node(g, "light.decke")))["ch:1.1.1/CH-4"]
    assert "ueber" not in entry
    assert any(t.startswith("1/1/1") for t in entry["ga"]) and any(t.startswith("15/7/5") for t in entry["ga"])


def test_extra_gas_missing_viako_adds_nothing():
    g = _view(_central_src())
    assert "logic:1.1.1/CH-9" in _all_senders(x.explain(g, _node(g, "light.decke")))
    for edge in g["edges"]:
        edge["attrs"].pop("viaKo", None)
    out = x.explain(g, _node(g, "light.decke"))
    assert "logic:1.1.1/CH-9" not in _all_senders(out)
    assert "Zusatz-GA" not in out["hinweis"]


def test_extra_gas_target_not_listed_as_own_sender_and_note_added():
    src = _central_src()
    src["project"]["communication_objects"]["ko11"] = {  # the actuator channel itself sends on the central GA
        "text": "Rueck", "channel": "CH-1", "device_address": "1.1.2",
        "flags": {"transmit": True, "communication": True}, "group_address_links": ["15/7/5"]}
    src["project"]["devices"]["1.1.2"]["communication_object_ids"].append("ko11")
    g = _view(src)
    out = x.explain(g, _node(g, "light.decke"))
    assert "ch:1.1.2/CH-1" not in _all_senders(out)
    assert out["hinweis"].count("Zusatz-GA") == 1


def test_telegram_gas_direct_before_extra_before_status():
    g = _view(_central_src())
    _, gas = x.explain_full(g, _node(g, "light.decke"))
    assert [(a["address"], a["rolle"]) for a in gas] == [
        ("1/1/1", "sender"), ("15/7/5", "sender"), ("1/1/2", "status")]


def test_extra_gas_senders_respect_section_and_size_limits():
    src = _central_src()
    for i in range(40):
        ch = f"CH-{20 + i}"
        src["project"]["devices"]["1.1.1"]["channels"][ch] = {"identifier": ch, "name": "N" * 150}
        src["project"]["communication_objects"][f"kx{i}"] = {
            "text": "S" * 100, "channel": ch, "device_address": "1.1.1",
            "flags": {"transmit": True, "communication": True}, "group_address_links": ["15/7/5"]}
        src["project"]["devices"]["1.1.1"]["communication_object_ids"].append(f"kx{i}")
    g = _view(src)
    out = x.explain(g, _node(g, "light.decke"))
    sicher = out["wer_schaltet"]["sicher"]
    assert len(sicher["items"]) <= 25 and sicher["total"] > 25 and sicher["truncated"] is True
    assert len(json.dumps(out, ensure_ascii=False)) <= 12000


def test_extra_gas_logic_sender_respects_depth():
    src = _central_src()
    src["project"]["communication_objects"]["ko7"] = {
        "text": "Praesenz", "channel": "CH-5", "device_address": "1.1.1", "flags": {"transmit": True},
        "group_address_links": ["1/1/9"]}  # sends on the logic block's input GA
    g = _view(src)
    shallow = x.explain(g, _node(g, "light.decke"), depth=1)
    deep = x.explain(g, _node(g, "light.decke"), depth=2)
    assert _all_senders(shallow)["logic:1.1.1/CH-9"]["ueber"].startswith("Zusatz-GA")
    assert _ids(shallow["wer_schaltet"]["logikEingaenge"]) == []
    assert "ch:1.1.1/CH-5" in _ids(deep["wer_schaltet"]["logikEingaenge"])


def test_extra_ga_with_only_the_actuator_itself_sending_is_no_telegram_ga():
    src = _central_src()
    cos = src["project"]["communication_objects"]
    cos["ko6"]["group_address_links"] = []  # nobody else sends on 15/7/5
    cos["ko11"] = {"text": "Rueck", "channel": "CH-1", "device_address": "1.1.2",
                   "flags": {"transmit": True, "communication": True}, "group_address_links": ["15/7/5"]}
    src["project"]["devices"]["1.1.2"]["communication_object_ids"].append("ko11")
    g = _view(src)
    out, gas = x.explain_full(g, _node(g, "light.decke"))
    assert "ch:1.1.2/CH-1" not in _all_senders(out)
    assert [a["address"] for a in gas] == ["1/1/1", "1/1/2"]


def _button_src():
    """A button KO (write + transmit) hangs on the entity's GA and on 2/2/2, which switches another light."""
    src = _central_src()
    project = src["project"]
    project["group_addresses"]["2/2/2"] = {"name": "Licht Garten", "address": "2/2/2", "identifier": "G-2/2/2"}
    project["devices"]["1.1.1"]["channels"].update({
        "CH-6": {"identifier": "CH-6", "name": "Taster A"}, "CH-7": {"identifier": "CH-7", "name": "Taster Garten"}})
    project["communication_objects"].update({
        "ko12": {"text": "Taster A", "channel": "CH-6", "device_address": "1.1.1",
                 "flags": {"write": True, "transmit": True, "communication": True},
                 "group_address_links": ["1/1/1", "2/2/2"]},
        "ko13": {"text": "Taster Garten", "channel": "CH-7", "device_address": "1.1.1",
                 "flags": {"transmit": True, "communication": True}, "group_address_links": ["2/2/2"]}})
    project["devices"]["1.1.1"]["communication_object_ids"] += ["ko12", "ko13"]
    return src


def test_other_gas_of_a_listening_button_are_no_extra_gas():
    g = _view(_button_src())
    out, gas = x.explain_full(g, _node(g, "light.decke"))
    senders = _all_senders(out)
    assert "ch:1.1.1/CH-7" not in senders
    assert "2/2/2" not in [a["address"] for a in gas]
    # the button does not need to hear the central GA for that one to count
    assert senders["logic:1.1.1/CH-9"]["ueber"].startswith("Zusatz-GA 15/7/5")


def test_central_entity_does_not_list_senders_of_single_lights():
    src = _central_src()
    cos = src["project"]["communication_objects"]
    cos["ko14"] = {"text": "Schalten 2", "channel": "CH-2", "device_address": "1.1.2",  # second light
                   "flags": {"write": True, "communication": True}, "group_address_links": ["1/1/4", "15/7/5"]}
    src["project"]["group_addresses"]["1/1/4"] = {"name": "Licht 2", "address": "1/1/4", "identifier": "G-1/1/4"}
    src["project"]["devices"]["1.1.2"]["channels"]["CH-2"] = {"identifier": "CH-2", "name": "Ausgang 2"}
    src["project"]["devices"]["1.1.2"]["communication_object_ids"].append("ko14")
    src["entitiesByGroup"]["15/7/5"] = [{"platform": "knx", "unique_id": "u-central", "ui": False}]
    src["entityRegistry"].append(
        {"entity_id": "button.zentral", "platform": "knx", "unique_id": "u-central", "name": "Zentral"})
    g = _view(src)
    out, gas = x.explain_full(g, _node(g, "button.zentral"))
    senders = _all_senders(out)
    assert "ueber" not in senders["logic:1.1.1/CH-9"]  # sends on the central GA itself
    assert "ch:1.1.1/CH-4" not in senders  # switches one light only, not the central function
    assert [a["address"] for a in gas] == ["15/7/5"]
    assert "Zusatz-GA" not in out["hinweis"]
    # the other direction still works: the central GA reaches every receiver of the light's GA
    assert "logic:1.1.1/CH-9" in _all_senders(x.explain(g, _node(g, "light.decke")))


def test_hint_says_that_a_telegram_on_an_extra_ga_reaches_the_target():
    # live on #284: the chat read the old text as "listens on 15/7/5" and "not on this light"
    g = _view(_central_src())
    hinweis = x.explain(g, _node(g, "light.decke"))["hinweis"]
    assert "sendet auf die GA in `ga`" in hinweis
    assert "erreicht auch dieses Ziel" in hinweis


def test_hint_says_that_a_logic_input_is_no_direct_sender():
    # live on #284: an input of the logic block was listed as a switch of the light
    g = _view()
    for target in ("light.decke", "Ausgang"):  # the same for an entity and an actuator channel
        hinweis = x.explain(g, _node(g, target))["hinweis"]
        assert "Eingang des genannten Logikbausteins, nicht auf das Ziel" in hinweis


def test_ueber_itself_says_direction_and_effect():
    # live on #284: the hint alone was not enough, the chat still mixed up "sends on" and "listens on"
    src = _central_src()
    src["project"]["communication_objects"]["ko7"] = {
        "text": "Praesenz", "channel": "CH-5", "device_address": "1.1.1", "flags": {"transmit": True},
        "group_address_links": ["1/1/9"]}  # sends on the logic block's input GA
    g = _view(src)
    out = x.explain(g, _node(g, "light.decke"), depth=2)
    assert _all_senders(out)["logic:1.1.1/CH-9"]["ueber"] == (
        'Zusatz-GA 15/7/5 am Kanal "Ausgang ?": sendet darauf, erreicht damit auch das Ziel')
    inputs = {i["nodeId"]: i for i in out["wer_schaltet"]["logikEingaenge"]["items"]}
    assert inputs["ch:1.1.1/CH-5"]["ueber"] == (
        "Logik Logik: sendet nur auf deren Eingang, schaltet das Ziel nicht direkt")


def _bind(src, address, entity_id):
    src["entitiesByGroup"][address] = [{"platform": "knx", "unique_id": f"u-{entity_id}", "ui": False}]
    src["entityRegistry"].append(
        {"entity_id": entity_id, "platform": "knx", "unique_id": f"u-{entity_id}", "name": entity_id})


def test_switch_ga_without_ets_sender_is_a_telegram_ga():
    # live on #284: Home Assistant switched on the GA, but nobody sends on it in the ETS project
    src = sources()
    src["project"]["communication_objects"]["ko1"]["group_address_links"] = ["1/1/9"]
    g = _view(src)
    _, gas = x.explain_full(g, _node(g, "light.decke"))
    assert [a["address"] for a in gas] == ["1/1/1", "1/1/2"]


def test_extra_ga_bound_in_home_assistant_is_a_telegram_ga_after_ets_senders():
    src = _central_src()
    cos = src["project"]["communication_objects"]
    for addr in ("15/7/1", "15/7/2"):  # both reach the light, nobody sends on them in the ETS project
        src["project"]["group_addresses"][addr] = {"name": addr, "address": addr, "identifier": f"G-{addr}"}
        cos["ko3"]["group_address_links"].append(addr)
    _bind(src, "15/7/1", "button.zentral")  # Home Assistant can send here, but not on 15/7/2
    g = _view(src)
    _, gas = x.explain_full(g, _node(g, "light.decke"))
    assert [a["address"] for a in gas] == ["1/1/1", "15/7/5", "15/7/1", "1/1/2"]


def test_ga_bound_only_to_a_sensor_is_none_home_assistant_sends_on():
    for entity, expected in (("button.zentral", True), ("sensor.zentral", False)):  # a sensor only reads
        src = _central_src()
        src["project"]["group_addresses"]["15/7/1"] = {"name": "Z", "address": "15/7/1", "identifier": "G-15/7/1"}
        src["project"]["communication_objects"]["ko3"]["group_address_links"].append("15/7/1")
        _bind(src, "15/7/1", entity)
        g = _view(src)
        _, gas = x.explain_full(g, _node(g, "light.decke"))
        assert ("15/7/1" in [a["address"] for a in gas]) is expected


def test_direct_gas_come_before_extra_gas_even_without_ets_sender():
    src = _central_src()
    src["project"]["communication_objects"]["ko1"]["group_address_links"] = ["1/1/9"]
    g = _view(src)
    _, gas = x.explain_full(g, _node(g, "light.decke"))
    assert [a["address"] for a in gas] == ["1/1/1", "15/7/5", "1/1/2"]


def test_channel_target_asks_gas_home_assistant_can_send_on_but_no_others():
    src = sources()
    src["project"]["communication_objects"]["ko1"]["group_address_links"] = ["1/1/9"]
    g = _view(src)  # the actuator receives 1/1/1 (bound to light.decke) and 1/1/3 (not bound, no sender)
    _, gas = x.explain_full(g, x.resolve(g, node_id="ch:1.1.2/CH-1")["node"])
    assert [a["address"] for a in gas] == ["1/1/1"]


def _logic_input_src(*extra_links, write=False):
    """CH-5 sends on the input GA (1/1/9) of the logic block that sends on the central GA 15/7/5. Each entry of
    `extra_links` is one more KO of CH-5 that sends on that GA."""
    src = _central_src()
    for i, links in enumerate((["1/1/9"], *[[a] for a in extra_links])):
        src["project"]["communication_objects"][f"kl{i}"] = {
            "text": "Praesenz", "channel": "CH-5", "device_address": "1.1.1",
            "flags": {"transmit": True, "write": write}, "group_address_links": links}
        src["project"]["devices"]["1.1.1"]["communication_object_ids"].append(f"kl{i}")
    return src


def test_logic_input_is_listed_apart_from_senders():
    for write, confidence in ((False, "sicher"), (True, "kannSenden")):
        g = _view(_logic_input_src(write=write))
        out = x.explain(g, _node(g, "light.decke"))
        assert "ch:1.1.1/CH-5" not in _all_senders(out)
        entry = next(i for i in out["wer_schaltet"]["logikEingaenge"]["items"] if i["nodeId"] == "ch:1.1.1/CH-5")
        assert entry["sendet"] == confidence


def test_sender_that_is_also_a_logic_input_stays_a_sender():
    for extra in ("1/1/1", "15/7/5"):  # directly and through the extra GA, whatever is found first
        g = _view(_logic_input_src(extra))
        out = x.explain(g, _node(g, "light.decke"))
        assert "ch:1.1.1/CH-5" in _all_senders(out)
        assert "ch:1.1.1/CH-5" not in _ids(out["wer_schaltet"]["logikEingaenge"])


def test_logic_block_that_feeds_itself_is_only_a_sender():
    src = _central_src()
    src["project"]["communication_objects"]["kself"] = {
        "text": "Ausgang B", "channel": "CH-9", "device_address": "1.1.1", "flags": {"transmit": True},
        "group_address_links": ["1/1/9"]}  # the logic block sends on its own input GA
    src["project"]["devices"]["1.1.1"]["communication_object_ids"].append("kself")
    g = _view(src)
    out = x.explain(g, _node(g, "light.decke"))
    assert "logic:1.1.1/CH-9" in _all_senders(out)
    assert "logic:1.1.1/CH-9" not in _ids(out["wer_schaltet"]["logikEingaenge"])


def test_target_is_not_its_own_logic_input():
    src = _logic_input_src()
    src["project"]["communication_objects"]["ko9"]["group_address_links"] = []  # CH-5 is no sender for CH-1 itself
    src["project"]["communication_objects"]["kout"] = {  # the logic block switches CH-1 ...
        "text": "Ausgang C", "channel": "CH-9", "device_address": "1.1.1", "flags": {"transmit": True},
        "group_address_links": ["1/1/1"]}
    src["project"]["communication_objects"]["kstat"] = {  # ... and CH-1 reports back on the block's input
        "text": "Rueck", "channel": "CH-1", "device_address": "1.1.2", "flags": {"transmit": True},
        "group_address_links": ["1/1/9"]}
    src["project"]["devices"]["1.1.1"]["communication_object_ids"].append("kout")
    src["project"]["devices"]["1.1.2"]["communication_object_ids"].append("kstat")
    g = _view(src)
    out = x.explain(g, x.resolve(g, node_id="ch:1.1.2/CH-1")["node"])
    inputs = _ids(out["wer_schaltet"]["logikEingaenge"])
    assert "ch:1.1.1/CH-5" in inputs and "ch:1.1.2/CH-1" not in inputs


def test_logic_inputs_respect_section_and_size_limits():
    src = _logic_input_src()
    for i in range(40):
        ch = f"CH-{20 + i}"
        src["project"]["devices"]["1.1.1"]["channels"][ch] = {"identifier": ch, "name": "N" * 150}
        src["project"]["communication_objects"][f"kx{i}"] = {
            "text": "S" * 100, "channel": ch, "device_address": "1.1.1", "flags": {"transmit": True},
            "group_address_links": ["1/1/9"]}
        src["project"]["devices"]["1.1.1"]["communication_object_ids"].append(f"kx{i}")
    g = _view(src)
    out = x.explain(g, _node(g, "light.decke"))
    inputs = out["wer_schaltet"]["logikEingaenge"]
    assert len(inputs["items"]) <= 25 and inputs["total"] > 25 and inputs["truncated"] is True
    assert len(json.dumps(out, ensure_ascii=False)) <= 12000
    assert "ch:1.1.1/CH-4" in _all_senders(out)  # shortened before the senders, which answer the question


def test_logic_inputs_are_shortened_before_possible_senders():
    src = _logic_input_src()
    for i in range(45):  # 5 that can send on the light's GA, 40 that only send on the logic block's input
        ch, can_send = f"CH-{20 + i}", i < 5
        src["project"]["devices"]["1.1.1"]["channels"][ch] = {"identifier": ch, "name": "N" * 150}
        src["project"]["communication_objects"][f"kx{i}"] = {
            "text": "S" * 100, "channel": ch, "device_address": "1.1.1",
            "flags": {"transmit": True, "write": can_send}, "group_address_links": ["1/1/1" if can_send else "1/1/9"]}
        src["project"]["devices"]["1.1.1"]["communication_object_ids"].append(f"kx{i}")
    g = _view(src)
    who = x.explain(g, _node(g, "light.decke"))["wer_schaltet"]
    assert len(who["logikEingaenge"]["items"]) < 25  # the answer was too long, something had to go
    assert len(who["kannSenden"]["items"]) == who["kannSenden"]["total"] == 5


# --- manual notes (#275) -------------------------------------------------------------------------

def _noted(notes):
    return knx_graph.collapse_channels(knx_graph.apply_notes(knx_graph.build_graph(_rich()), notes))


def _hint_count(out):
    return out["hinweis"].count("manuelle Notiz")


def test_explain_hint_marks_manual_note_once():
    g = _noted({"ch:1.1.1/CH-4": "Taster Flur", "auto:automation.trig": "Auslöser-Notiz"})
    out = x.explain(g, _node(g, "light.decke"))
    sender = out["wer_schaltet"]["sicher"]["items"][0]
    assert sender["notiz"] == "Taster Flur" and _hint_count(out) == 1
    near = x.explain(g, _node(g, "1/1/1"))  # neighbours branch
    assert _hint_count(near) == 1


def test_explain_without_note_has_no_note_hint():
    g = _noted({})
    for query in ("light.decke", "1/1/1"):
        assert "manuelle Notiz" not in x.explain(g, _node(g, query))["hinweis"]


def test_note_hint_survives_bound_truncation():
    src = _rich()
    g = _noted({"ch:1.1.1/CH-4": "n" * 1000})
    out = x.explain(g, _node(g, "light.decke"))
    assert _hint_count(out) == 1 and len(json.dumps(out, ensure_ascii=False)) <= x._RESULT_MAX_CHARS
    assert src  # fixture only


def test_target_note_is_returned():
    notes = {"ch:1.1.1/CH-4": "a", "dev:1.1.1": "b", "ga:1/1/1": "c", "ent:light.decke": "d"}
    g = _noted(notes)
    for query, nid in (("light.decke", "ent:light.decke"), ("1/1/1", "ga:1/1/1"), ("1.1.1", "dev:1.1.1")):
        out = x.explain(g, _node(g, query))
        assert out["ziel"]["notiz"] == notes[nid] and _hint_count(out) == 1
    out = x.explain(g, x.resolve(g, node_id="ch:1.1.1/CH-4")["node"])
    assert out["ziel"]["notiz"] == "a"


def test_neighbour_note_is_returned():
    g = _noted({"dev:1.1.1": "Gerät-Notiz", "ent:light.decke": "Entität-Notiz"})
    out = x.explain(g, _node(g, "1/1/1"))
    rows = out["nachbarn"]["eingehend"]["items"] + out["nachbarn"]["ausgehend"]["items"]
    assert {r["notiz"] for r in rows if "notiz" in r} & {"Gerät-Notiz", "Entität-Notiz"}


def test_hint_present_when_only_target_has_note():
    g = _noted({"ga:1/1/2": "nur Ziel"})
    out = x.explain(g, _node(g, "1/1/2"))
    assert not any("notiz" in r for r in out["nachbarn"]["eingehend"]["items"] + out["nachbarn"]["ausgehend"]["items"])
    assert out["ziel"]["notiz"] == "nur Ziel" and _hint_count(out) == 1
