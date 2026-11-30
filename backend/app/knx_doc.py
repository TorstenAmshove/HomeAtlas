"""Documentation chapter "KNX & Verknüpfungen", sorted by room (#275, ADR-0031).

A pure function over the stored graph and the manual notes: no network, no database, no LLM (the chapter is the
renderer's output, also with `use_llm=True`). The graph is the DISPLAY level (`collapse_channels`) with the manual
notes mixed in by `apply_notes`, which redacts them: the chapter is readable by members, so a note appears here only in
its redacted form, whoever triggers the generation.

Per room (`knx_rooms.RoomFinder`: ETS function, GA prefix, middle group, else "Zentral"): the entities with their
senders (sure / may send), automations, scripts, scenes, dashboards and the receivers of their status, taken from
`knx_explain.explain_full` at depth 1; then the group addresses no entity is bound to. Logic blocks follow in a section
of their own (with device and address, because they often share one name), then notes on other nodes.

Rules that matter:

- The room is the place of the effect, never of the hardware (`knx_rooms`). Where a device is built in is shown
  separately ("verbaut in ...") and decides nothing.
- Everything that is third-party text (names, notes) is escaped: table and markup characters, HTML, and a note's lines
  are quoted so none of them can open a heading or a list.
- Bounded: `MAX_CHARS`; the cut falls between entries and is flagged in the text.
- Deterministic: same input, same text (rooms by number, then by name, "Zentral" last), so an unchanged graph creates
  no new documentation version.
"""
from __future__ import annotations

import re

from .knx_explain import explain_full
from .knx_graph import apply_notes, collapse_channels
from .knx_rooms import ZENTRAL, RoomFinder

MAX_CHARS = 60000
_LIST_MAX = 6
_NAME_MAX = 120
_NUMBER = re.compile(r"^\s*(\d{2,3})\s*-")
_SOURCE = {"ets-funktion": "ETS-Funktion", "praefix": "Nummer im Namen der Gruppenadresse",
           "mittelgruppe": "Mittelgruppe der Gruppenadresse", "zentral": "keine Zuordnung möglich"}
EMPTY = ("_Noch keine KNX-Verknüpfungen eingelesen. Sobald Home Assistant mit einem ETS-Projekt erreichbar ist und "
         "ein Scan lief (oder unter „Verknüpfungen neu einlesen“), erscheinen sie hier._\n")
_INTRO = ("Pro Raum steht, was die Geräte dort schaltet und wohin ihr Status geht. „Raum laut“ sagt, woher der Raum "
          "stammt: Er ist der Ort der Wirkung, nicht der Ort des Aktors (der sitzt oft im Verteiler). "
          "Von Hand gepflegte Angaben heißen „Manuelle Notiz“.\n")
_MARKUP = re.compile(r"([\\*_\[\]|#])")


def _t(value: object, limit: int = _NAME_MAX) -> str:
    """One line of third-party text, safe inline: no newline, no table/markup/HTML characters."""
    text = re.sub(r"\s+", " ", str(value or "")).strip()[:limit]
    text = text.replace("`", "'").replace("<", "‹").replace(">", "›")
    return _MARKUP.sub(r"\\\1", text) or "-"


def _note_lines(note: str) -> list[str]:
    return [_t(line, 1000) if line.strip() else "" for line in str(note).split("\n")]


def _names(items: list[str]) -> str:
    shown = ", ".join(items[:_LIST_MAX])
    return f"{shown} und {len(items) - _LIST_MAX} weitere" if len(items) > _LIST_MAX else shown


class _View:
    def __init__(self, graph: dict) -> None:
        self.graph = graph
        self.nodes = {n["id"]: n for n in graph["nodes"]}
        self.ins: dict[str, list[dict]] = {}
        self.outs: dict[str, list[dict]] = {}
        for edge in graph["edges"]:
            self.ins.setdefault(edge["dst"], []).append(edge)
            self.outs.setdefault(edge["src"], []).append(edge)
        self.rooms = RoomFinder(graph)

    def device_of(self, node_id: str) -> dict | None:
        for edge in self.ins.get(node_id, []):
            src = self.nodes.get(edge["src"])
            if edge["type"] == "contains" and src is not None and src["type"] == "device":
                return src
        return None

    def installed_in(self, node_id: str) -> str:
        """Where the hardware sits (never the place of the effect)."""
        node = self.nodes.get(node_id)
        device = node if node is not None and node["type"] == "device" else self.device_of(node_id)
        if device is None:
            return ""
        places = sorted({self.nodes[e["dst"]]["label"] for e in self.outs.get(device["id"], [])
                         if e["type"] == "installed_in" and e["dst"] in self.nodes})
        return ", ".join(places)

    def sender_text(self, entry: dict) -> str:
        text = _t(entry.get("zusammenfassung") or entry.get("label"))
        place = self.installed_in(entry.get("nodeId", ""))
        if place:
            text += f" (verbaut in {_t(place)})"
        if entry.get("notiz"):
            text += f" – Manuelle Notiz: {_t(' / '.join(str(entry['notiz']).split(chr(10))), 1000)}"
        return text


def _plain(entry: dict) -> str:
    text = _t(entry.get("label"))
    if entry.get("notiz"):
        text += f" – Manuelle Notiz: {_t(' / '.join(str(entry['notiz']).split(chr(10))), 1000)}"
    return text


def _room_key(room: dict) -> tuple:
    if room["source"] == "zentral":
        return ("zentral", "", ZENTRAL)
    return ("room" if room["roomId"] else "grp", room["roomId"] or "", room["label"])


def _sort_key(key: tuple) -> tuple:
    kind, room_id, label = key
    if kind == "zentral":
        return (2, 0, "", "")
    found = _NUMBER.match(label) if kind == "room" else None
    if found:
        return (0, int(found.group(1)), label.lower(), room_id)
    return (1, 0, label.lower(), room_id)


def _entity_block(view: _View, node: dict, source: str) -> str:
    result, _ = explain_full(view.graph, node, 1)
    who, status = result.get("wer_schaltet") or {}, result.get("status_geht_an") or {}

    def items(section: dict | None) -> list[dict]:
        return list((section or {}).get("items") or [])

    lines = [f"- **{_t(node['label'])}** (`{_t(node['attrs'].get('entityId') or node['id'])}`) – Raum laut: "
             f"{_SOURCE[source]}"]
    for title, entries, sender in (
            ("Sendet", items(who.get("sicher")), True), ("Kann senden", items(who.get("kannSenden")), True),
            ("Automationen", items(who.get("automationen")), False), ("Skripte", items(who.get("skripte")), False),
            ("Szenen", items(who.get("szenen")), False), ("Dashboards", items(who.get("dashboards")), False),
            ("Status geht an", items(status.get("empfaenger")), True),
            ("Status löst aus", items(status.get("automationenLoesenAus")), False)):
        if entries:
            lines.append(f"  - {title}: " + _names([view.sender_text(e) if sender else _plain(e) for e in entries]))
    if len(lines) == 1:
        lines.append("  - Keine Verknüpfung im Projekt bekannt.")
    if node["attrs"].get("note"):
        lines.append("  - Manuelle Notiz: " + _t(" / ".join(node["attrs"]["note"].split("\n")), 1000))
    return "\n".join(lines)


def _ga_block(view: _View, ga: dict, source: str) -> str | None:
    sure, may = [], []
    for edge in view.ins.get(ga["id"], []):
        node = view.nodes.get(edge["src"])
        if edge["type"] == "sends" and node is not None:
            (may if edge["attrs"].get("derived") else sure).append(
                view.sender_text({"nodeId": node["id"], "zusammenfassung": node["attrs"].get("summary") or node["label"],
                                  "notiz": node["attrs"].get("note")}))
    receivers = [view.sender_text({"nodeId": view.nodes[e["dst"]]["id"], "label": view.nodes[e["dst"]]["label"],
                                   "zusammenfassung": view.nodes[e["dst"]]["attrs"].get("summary"),
                                   "notiz": view.nodes[e["dst"]]["attrs"].get("note")})
                 for e in view.outs.get(ga["id"], []) if e["type"] == "receives" and e["dst"] in view.nodes]
    if not (sure or may or receivers):
        return None
    address = ga["attrs"].get("address") or ga["id"]
    lines = [f"- Gruppenadresse `{_t(address)}` **{_t(ga['label'])}** – Raum laut: {_SOURCE[source]}"]
    for title, entries in (("Sendet", sure), ("Kann senden", may), ("Empfängt", receivers)):
        if entries:
            lines.append(f"  - {title}: " + _names(sorted(set(entries))))
    if ga["attrs"].get("note"):
        lines.append("  - Manuelle Notiz: " + _t(" / ".join(ga["attrs"]["note"].split("\n")), 1000))
    return "\n".join(lines)


def _logic_section(view: _View) -> list[str]:
    blocks = []
    logic = sorted((n for n in view.nodes.values() if n["type"] == "logic"),
                   key=lambda n: ((view.device_of(n["id"]) or {}).get("label", ""), n["label"], n["id"]))
    for node in logic:
        device = view.device_of(node["id"])
        where = (f"Gerät {_t(device['label'])}, `{_t(device['attrs'].get('address') or device['id'])}`, "
                 f"Kanal `{_t(node['attrs'].get('channel') or node['id'])}`") if device else f"`{_t(node['id'])}`"
        lines = [f"- **{_t(node['label'])}** ({where})"]
        if view.installed_in(node["id"]):
            lines[0] += f", verbaut in {_t(view.installed_in(node['id']))}"
        if node["attrs"].get("note"):
            quoted = _note_lines(node["attrs"]["note"])
            lines.append(f"  > Manuelle Notiz: {quoted[0]}")
            lines += [f"  > {line}".rstrip() for line in quoted[1:]]
        blocks.append("\n".join(lines))
    return blocks


def render(graph: dict | None, notes: dict[str, str] | None = None) -> str:
    """Stored graph + manual notes -> the chapter body (Markdown, without the chapter title)."""
    if not graph or not graph.get("nodes"):
        return EMPTY
    view = _View(collapse_channels(apply_notes(graph, notes or {})))
    sections: dict[tuple, list[tuple[str, str]]] = {}
    bound_gas: set[str] = set()
    shown_gas: set[str] = set()
    for edge in view.graph["edges"]:
        if edge["type"] == "binds":
            bound_gas.add(edge["src"])

    for node in view.graph["nodes"]:
        if node["type"] not in ("ha_entity", "group"):
            continue
        bound = [(view.nodes[e["src"]], e["attrs"].get("role")) for e in view.ins.get(node["id"], [])
                 if e["type"] == "binds" and e["src"] in view.nodes]
        if not bound:
            continue  # no KNX entity
        votes: dict[tuple, list[dict]] = {}
        for ga, role in sorted(bound, key=lambda b: (b[1] == "state", b[0]["id"])):
            room = view.rooms.of(ga)
            votes.setdefault(_room_key(room), []).append(room)
        best = sorted(votes.items(), key=lambda kv: (-len(kv[1]), _sort_key(kv[0])))[0]
        sections.setdefault(best[0], []).append((node["label"].lower() + node["id"],
                                                 _entity_block(view, node, best[1][0]["source"])))
    for node in view.graph["nodes"]:
        if node["type"] != "ga" or node["id"] in bound_gas:
            continue
        room = view.rooms.of(node)
        block = _ga_block(view, node, room["source"])
        if block:
            shown_gas.add(node["id"])
            sections.setdefault(_room_key(room), []).append(("~" + node["label"].lower() + node["id"], block))

    parts: list[tuple[str, list[str]]] = []
    for key in sorted(sections, key=_sort_key):
        parts.append((f"## {_t(key[2])}", [b for _, b in sorted(sections[key], key=lambda x: x[0])]))
    logic = _logic_section(view)
    if logic:
        parts.append(("## Logikbausteine", logic))
    other = [f"- {_t(n['label'])} (`{_t(n['id'])}`)\n  > Manuelle Notiz: " + "\n  > ".join(_note_lines(n["attrs"]["note"]))
             for n in sorted(view.graph["nodes"], key=lambda n: (n["type"], n["label"], n["id"]))
             if n["attrs"].get("note") and n["type"] not in ("logic", "ha_entity", "group", "ko")
             and not (n["type"] == "ga" and n["id"] in shown_gas)]
    if other:
        parts.append(("## Weitere manuelle Notizen", other))
    if not parts:
        return EMPTY

    out, total, cut = [_INTRO], len(_INTRO), False
    for heading, blocks in parts:
        for i, block in enumerate(blocks):
            chunk = (heading + "\n\n" if i == 0 else "") + block + "\n"
            if total + len(chunk) > MAX_CHARS - 300:
                cut = True
                break
            out.append(chunk)
            total += len(chunk)
        if cut:
            break
    if cut:
        out.append("\n_Gekürzt: Das Kapitel ist zu groß für die Dokumentation. Den Rest zeigt der Assistent auf Nachfrage._\n")
    return "\n".join(out)
