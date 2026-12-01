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
