"""Where does a KNX group address take effect? The room of a GA, from the stored graph (#275, ADR-0031, ADR-0032).

A pure function over the graph (no network, no database). The room is the place of the EFFECT, never the place of
the hardware: an actuator sits in the distribution board, the light it switches in the living room. So
`installed_in` (device -> space) is **never** read here; the caller may show it separately ("verbaut in ...").

Order, the first source with an unambiguous answer wins:

1. **ETS function** (`ets_function` -contains-> GA, -effect_in-> `room:`), only when the space is a real room
   (`attrs.kind == "room"`: a distribution board, floor or building is not a place of effect). Several functions
   pointing at different rooms are a conflict: not guessed, the next source decides.
2. **GA name prefix**: `NNN_...` against the ETS room `NNN - Name` with the same number (2-3 digits, compared as
   text, so `012` is not `12`). A number that two rooms share is not guessed. `1xx_`, `xxx_`, `102-103_` or `101a_` have
   no valid prefix.
3. **Home Assistant area** (#292, ADR-0032) of the entities bound to the GA (`ga -binds-> entity`, `attrs.area` /
   `attrs.areaId`, stored at scan time: the entity's own area, else its HA device's). Entities without an area are
   ignored; two different areas are a conflict and the next source decides. Only the entity's area is read, never
   anything of an ETS device, so an actuator in the distribution board still decides nothing. The area goes into the
   ETS room whose name without the number (`102 - Wohnzimmer` -> `Wohnzimmer`) equals it exactly, ignoring case,
   when exactly ONE room matches; otherwise (none, or e.g. "Bad" on two floors) it is a section of its own
   "<area> (HA)" -- no similarity search. A graph from before ADR-0032 has no areas: the step simply finds nothing.
4. **Middle group** (`attrs.groupPath` of the GA), only with exactly two levels and the address style `ThreeLevel`
   (`meta.groupAddressStyle`; with `Free` two levels do not mean main/middle group). Otherwise "Zentral".
"""
from __future__ import annotations

import re

_GA_PREFIX = re.compile(r"^(\d{2,3})_")
_ROOM_NUMBER = re.compile(r"^\s*(\d{2,3})\s*-\s*")
ZENTRAL = "Zentral"
HA_SUFFIX = " (HA)"


class RoomFinder:
    """Indexes the graph once; `of(ga_node)` is then cheap enough to call for every GA."""

    def __init__(self, graph: dict) -> None:
        nodes = {n["id"]: n for n in graph.get("nodes") or []}
        self.style = str((graph.get("meta") or {}).get("groupAddressStyle") or "")
        self.rooms = {i: n for i, n in nodes.items() if n["type"] == "room" and n["attrs"].get("kind") == "room"}
        self.by_number: dict[str, list[str]] = {}
        self.by_name: dict[str, list[str]] = {}  # ETS room name without the number, lower case -> rooms
        for room_id, room in self.rooms.items():
            found = _ROOM_NUMBER.match(room["label"])
            if found:
                self.by_number.setdefault(found.group(1), []).append(room_id)
            name = room["label"][found.end():] if found else room["label"]
            if name.strip():
                self.by_name.setdefault(name.strip().casefold(), []).append(room_id)
        self.areas: dict[str, dict[str, str]] = {}  # GA id -> {area id: area name} of its bound entities
        self.function_rooms: dict[str, set[str]] = {}  # GA id -> rooms of the functions that contain it
        effect: dict[str, set[str]] = {}
        for edge in graph.get("edges") or []:
            if edge["type"] == "effect_in" and nodes.get(edge["src"], {}).get("type") == "ets_function":
                effect.setdefault(edge["src"], set()).add(edge["dst"])
        for edge in graph.get("edges") or []:
            if edge["type"] == "contains" and edge["src"] in effect and nodes.get(edge["dst"], {}).get("type") == "ga":
                self.function_rooms.setdefault(edge["dst"], set()).update(effect[edge["src"]])
            if edge["type"] == "binds" and edge["dst"] in nodes:
                attrs = nodes[edge["dst"]].get("attrs") or {}
                area, area_id = attrs.get("area"), attrs.get("areaId") or attrs.get("area")
                if isinstance(area, str) and area.strip() and isinstance(area_id, str):
                    self.areas.setdefault(edge["src"], {})[area_id] = area.strip()

    def of(self, ga: dict) -> dict:
        """-> {"roomId": id | None, "label": text, "source": ets-funktion | praefix | ha-bereich | mittelgruppe | zentral}

        With source `ha-bereich` also `"areaId"`; `roomId` is then the matching ETS room, or None for "<area> (HA)"."""
        rooms = {r for r in self.function_rooms.get(ga["id"], ()) if r in self.rooms}
        if len(rooms) == 1:
            room = self.rooms[next(iter(rooms))]
            return {"roomId": room["id"], "label": room["label"], "source": "ets-funktion"}
        prefix = _GA_PREFIX.match(ga.get("label") or "")
        candidates = self.by_number.get(prefix.group(1), []) if prefix else []
        if len(candidates) == 1:
            room = self.rooms[candidates[0]]
            return {"roomId": room["id"], "label": room["label"], "source": "praefix"}
        areas = self.areas.get(ga["id"], {})
        if len(areas) == 1:
            area_id, area = next(iter(areas.items()))
            same = self.by_name.get(area.casefold(), [])
            if len(same) == 1:
                room = self.rooms[same[0]]
                return {"roomId": room["id"], "label": room["label"], "source": "ha-bereich", "areaId": area_id}
            return {"roomId": None, "label": area + HA_SUFFIX, "source": "ha-bereich", "areaId": area_id}
        path = ga["attrs"].get("groupPath")
        if (self.style == "ThreeLevel" and isinstance(path, list) and len(path) == 2
                and all(isinstance(p, str) and p for p in path)):
            return {"roomId": None, "label": path[1], "source": "mittelgruppe"}
        return {"roomId": None, "label": ZENTRAL, "source": "zentral"}


def room_of_ga(graph: dict, ga: dict) -> dict:
    return RoomFinder(graph).of(ga)
