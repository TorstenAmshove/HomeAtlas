import copy

from app import knx_graph, knx_rooms
from tests.knx_helpers import rooms_sources, space


def _room(src, address="1/1/1"):
    graph = knx_graph.build_graph(src)
    ga = next(n for n in graph["nodes"] if n["id"] == f"ga:{address}")
    return knx_rooms.room_of_ga(graph, ga)


def test_actuator_in_distribution_never_sets_room():
    # the actuator 1.1.2 (KO -> 1/1/1) sits in the board; the light takes effect in the living room
    got = _room(rooms_sources())
    assert got["label"] == "102 - Wohnzimmer" and got["source"] == "praefix"
    src = rooms_sources(rename={"1/1/1": "Licht Decke"})  # no prefix: the board must still not win
    assert _room(src)["label"] != "Schaltschrank"


def test_function_in_distribution_board_is_ignored():
    fn = {"F-1": {"name": "Licht", "space_id": "D-1", "group_addresses": {"1/1/1": {}}}}
    got = _room(rooms_sources(functions=fn))
    assert got["label"] == "102 - Wohnzimmer" and got["source"] == "praefix"


def test_function_beats_prefix():
    spaces = {"EG": space("F-1", "EG", "Floor", spaces={
        "102 - Wohnzimmer": space("R-102", "102 - Wohnzimmer"), "103 - Kueche": space("R-103", "103 - Kueche")})}
    fn = {"F-1": {"name": "Licht", "space_id": "R-103", "group_addresses": {"1/1/1": {}}}}
    got = _room(rooms_sources(spaces=spaces, functions=fn))
    assert got == {"roomId": "room:R-103", "label": "103 - Kueche", "source": "ets-funktion"}


def test_function_without_effect_in_is_ignored():
    fn = {"F-1": {"name": "Licht", "group_addresses": {"1/1/1": {}}}}
    assert _room(rooms_sources(functions=fn))["source"] == "praefix"


def test_conflicting_functions_are_not_guessed():
    spaces = {"EG": space("F-1", "EG", "Floor", spaces={"102 - Wohnzimmer": space("R-102", "102 - Wohnzimmer"),
                                                       "103 - Kueche": space("R-103", "103 - Kueche")})}
    fn = {"F-1": {"name": "A", "space_id": "R-103", "group_addresses": {"1/1/1": {}}},
          "F-2": {"name": "B", "space_id": "R-102", "group_addresses": {"1/1/1": {}}}}
    # the functions disagree -> next source: the prefix (102)
    got = _room(rooms_sources(spaces=spaces, functions=fn))
    assert got["source"] == "praefix" and got["roomId"] == "room:R-102"


def test_prefix_leading_zero_or_suffix_does_not_match():
    for name in ("0102_Licht", "102a_Licht", "012_Licht"):
        assert _room(rooms_sources(rename={"1/1/1": name}))["source"] != "praefix"


def test_placeholder_and_multi_room_prefixes_use_group_path():
    for name in ("1xx_Licht", "xxx_Licht", "102-103_Licht"):
        got = _room(rooms_sources(rename={"1/1/1": name}))
        assert got == {"roomId": None, "label": "EG", "source": "mittelgruppe"}


def test_prefix_without_ets_room_falls_back_to_group_path():
    got = _room(rooms_sources(rename={"1/1/1": "205_Licht"}))
    assert got["source"] == "mittelgruppe" and got["label"] == "EG"


def test_partial_ets_next_source_wins():
    src = rooms_sources(rename={"1/1/1": "102_A", "1/1/3": "205_B"})
    assert _room(src)["source"] == "praefix" and _room(src, "1/1/3")["source"] != "praefix"


def test_ga_without_prefix_uses_middle_group():
    assert _room(rooms_sources(rename={"1/1/1": "Licht"}))["label"] == "EG"


def test_ga_without_prefix_and_group_path_goes_to_zentral():
    got = _room(rooms_sources(rename={"1/1/1": "Licht"}), "1/1/3")
    assert got == {"roomId": None, "label": "Zentral", "source": "zentral"}


def test_duplicate_room_number_is_not_guessed():
    spaces = {"EG": space("F-1", "EG", "Floor", spaces={"102 - Wohnzimmer": space("R-1", "102 - Wohnzimmer"),
                                                       "102 - Bad": space("R-2", "102 - Bad")})}
    assert _room(rooms_sources(spaces=spaces))["source"] == "mittelgruppe"


def test_graph_without_rooms_only_zentral():
    src = rooms_sources(ranges=False, style="")
    src["project"]["locations"] = {}
    assert _room(src)["label"] == "Zentral"


def test_two_level_and_free_style_have_no_middle_group():
    for style in ("TwoLevel", "Free", ""):
        got = _room(rooms_sources(rename={"1/1/1": "Licht"}, style=style))
        assert got["source"] == "zentral"


def test_missing_group_address_style_is_zentral():
    graph = knx_graph.build_graph(rooms_sources(rename={"1/1/1": "Licht"}))
    graph = copy.deepcopy(graph)
    graph["meta"].pop("groupAddressStyle", None)
    ga = next(n for n in graph["nodes"] if n["id"] == "ga:1/1/1")
    assert knx_rooms.room_of_ga(graph, ga)["source"] == "zentral"


def test_cyclic_contains_terminates():
    graph = knx_graph.build_graph(rooms_sources())
    ids = [n["id"] for n in graph["nodes"] if n["type"] == "room"]
    graph["edges"] += [{"src": ids[0], "dst": ids[1], "type": "contains", "attrs": {}},
                       {"src": ids[1], "dst": ids[0], "type": "contains", "attrs": {}}]
    ga = next(n for n in graph["nodes"] if n["id"] == "ga:1/1/1")
    assert knx_rooms.room_of_ga(graph, ga)["source"] == "praefix"


# --- step 3: Home Assistant area of the entity (#292, ADR-0032) --------------------------------------

def _with_areas(src, entity_area=None, *, areas=None, device_areas=None, device=None, extra=None):
    """light.decke (bound to 1/1/1 and 1/1/2) gets `entity_area`; `extra` binds more entities to 1/1/1:
    [(entity_id, area_id or None, device_id or None)]."""
    src["areas"] = areas if areas is not None else {
        "kueche": "Küche", "wohnzimmer": "Wohnzimmer", "schaltschrank": "Schaltschrank", "bad": "Bad"}
    src["deviceAreas"] = device_areas or {}
    row = src["entityRegistry"][0]
    row["area_id"], row["device_id"] = entity_area, device
    for i, (entity_id, area, device_id) in enumerate(extra or []):
        src["entityRegistry"].append({"entity_id": entity_id, "platform": "knx", "unique_id": f"u-x{i}",
                                      "area_id": area, "device_id": device_id})
        src["entitiesByGroup"]["1/1/1"].append({"platform": "knx", "unique_id": f"u-x{i}", "ui": False})
    return src


def test_area_beats_middle_group_and_is_named_as_source():
    got = _room(_with_areas(rooms_sources(rename={"1/1/1": "Licht"}), "kueche"))
    assert got == {"roomId": None, "label": "Küche (HA)", "source": "ha-bereich", "areaId": "kueche"}


def test_area_with_the_name_of_exactly_one_ets_room_goes_into_that_room():
    for area in ("Wohnzimmer", "WOHNZIMMER"):
        src = _with_areas(rooms_sources(rename={"1/1/1": "Licht"}), "a", areas={"a": area})
        got = _room(src)
        assert got == {"roomId": "room:R-102", "label": "102 - Wohnzimmer", "source": "ha-bereich", "areaId": "a"}


def test_area_matching_several_ets_rooms_is_not_guessed():
    spaces = {"EG": space("F-1", "EG", "Floor", spaces={"105 - Bad": space("R-105", "105 - Bad")}),
              "OG": space("F-2", "OG", "Floor", spaces={"205 - Bad": space("R-205", "205 - Bad")})}
    got = _room(_with_areas(rooms_sources(rename={"1/1/1": "Licht"}, spaces=spaces), "bad"))
    assert got == {"roomId": None, "label": "Bad (HA)", "source": "ha-bereich", "areaId": "bad"}


def test_area_only_matches_by_exact_name():
    src = _with_areas(rooms_sources(rename={"1/1/1": "Licht"}), "a", areas={"a": "Wohnzimmer links"})
    assert _room(src)["label"] == "Wohnzimmer links (HA)"


def test_function_and_prefix_beat_area():
    assert _room(_with_areas(rooms_sources(), "kueche"))["source"] == "praefix"
    spaces = {"EG": space("F-1", "EG", "Floor", spaces={"103 - Kueche": space("R-103", "103 - Kueche")})}
    fn = {"F-1": {"name": "Licht", "space_id": "R-103", "group_addresses": {"1/1/1": {}}}}
    src = _with_areas(rooms_sources(rename={"1/1/1": "Licht"}, spaces=spaces, functions=fn), "wohnzimmer")
    assert _room(src)["source"] == "ets-funktion"


def test_conflicting_areas_fall_back_to_the_middle_group():
    src = _with_areas(rooms_sources(rename={"1/1/1": "Licht"}), "kueche", extra=[("switch.x", "bad", None)])
    assert _room(src) == {"roomId": None, "label": "EG", "source": "mittelgruppe"}


def test_same_area_twice_and_entities_without_area_do_not_conflict():
    src = _with_areas(rooms_sources(rename={"1/1/1": "Licht"}), "kueche",
                      extra=[("switch.x", "kueche", None), ("switch.y", None, None)])
    assert _room(src)["label"] == "Küche (HA)"


def test_missing_area_falls_back_to_the_next_source():
    assert _room(_with_areas(rooms_sources(rename={"1/1/1": "Licht"}), None))["source"] == "mittelgruppe"
    # areas could not be read (None) -> nothing stored, nothing decided
    src = _with_areas(rooms_sources(rename={"1/1/1": "Licht"}), "kueche")
    src["areas"] = None
    assert _room(src)["source"] == "mittelgruppe"
    # an area id the area registry does not know counts as none
    assert _room(_with_areas(rooms_sources(rename={"1/1/1": "Licht"}), "weg"))["source"] == "mittelgruppe"


def test_graph_from_before_areas_falls_back_to_the_next_source():
    src = rooms_sources(rename={"1/1/1": "Licht"})
    for key in ("areas", "deviceAreas"):
        src.pop(key, None)
    graph = knx_graph.build_graph(src)
    assert not any("area" in n["attrs"] for n in graph["nodes"])
    ga = next(n for n in graph["nodes"] if n["id"] == "ga:1/1/1")
    assert knx_rooms.room_of_ga(graph, ga)["source"] == "mittelgruppe"


def test_area_of_the_ha_device_when_the_entity_has_none():
    src = _with_areas(rooms_sources(rename={"1/1/1": "Licht"}), None, device="d1", device_areas={"d1": "kueche"})
    assert _room(src)["label"] == "Küche (HA)"
    # the entity's own area wins over its device's
    src = _with_areas(rooms_sources(rename={"1/1/1": "Licht"}), "bad", device="d1", device_areas={"d1": "kueche"})
    assert _room(src)["label"] == "Bad (HA)"


def test_actuator_in_distribution_never_sets_room_via_ha_area():
    # The actuator 1.1.2 sits in the ETS distribution board; in HA its device (with one entity of its own) is in the
    # area "Schaltschrank". The light belongs to no HA device: the board decides nothing, neither via ETS nor via HA.
    src = _with_areas(rooms_sources(rename={"1/1/1": "Licht"}), None, device_areas={"d-akt": "schaltschrank"})
    src["entityRegistry"].append({"entity_id": "sensor.aktor_temp", "platform": "knx", "unique_id": "u-akt",
                                  "device_id": "d-akt"})
    graph = knx_graph.build_graph(src)
    ga = next(n for n in graph["nodes"] if n["id"] == "ga:1/1/1")
    assert knx_rooms.room_of_ga(graph, ga) == {"roomId": None, "label": "EG", "source": "mittelgruppe"}
    assert not any("area" in n["attrs"] for n in graph["nodes"] if n["type"] != "ha_entity")
    # even an entity the owner put into the area "Schaltschrank" is never placed into the ETS distribution board
    src = _with_areas(rooms_sources(rename={"1/1/1": "Licht"}), "schaltschrank")
    assert _room(src) == {"roomId": None, "label": "Schaltschrank (HA)", "source": "ha-bereich",
                          "areaId": "schaltschrank"}


def test_only_the_resolved_area_is_stored():
    src = _with_areas(rooms_sources(), "kueche")
    graph = knx_graph.build_graph(src)
    entity = next(n for n in graph["nodes"] if n["id"] == "ent:light.decke")
    assert entity["attrs"]["area"] == "Küche" and entity["attrs"]["areaId"] == "kueche"
    assert "deviceAreas" not in str(graph) and "schaltschrank" not in str(graph)  # no registry data


def test_area_name_is_redacted():
    src = _with_areas(rooms_sources(), "a", areas={"a": "Flur token=abcdefghijklmnopqrstuvwxyz123456"})
    entity = next(n for n in knx_graph.build_graph(src)["nodes"] if n["id"] == "ent:light.decke")
    assert "abcdefghijklmnopqrstuvwxyz123456" not in entity["attrs"]["area"]
