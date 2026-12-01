"""Documentation chapters "KNX & Verknüpfungen": an overview plus one chapter per ETS floor (#275, ADR-0031).

The overview (`OVERVIEW_SLUG`) lists the floor chapters and holds the logic blocks and the other manual notes. Each
ETS floor with content gets a chapter `knx-<floor>` with its rooms (the floor of a room comes from the ETS building
structure, space -contains-> space); middle groups, "Zentral", HA areas that match no single ETS room ("<area> (HA)",
ADR-0032: their HA floor is not matched to an ETS floor) and rooms under no floor go into `CENTRAL_SLUG`. One
chapter for the whole house was cut at 60 000 characters after a third of a real project; per floor each fits.

A pure function over the stored graph and the manual notes: no network, no database, no LLM (the chapter is the
renderer's output, also with `use_llm=True`). The graph is the DISPLAY level (`collapse_channels`) with the manual
notes mixed in by `apply_notes`, which redacts them: the chapter is readable by members, so a note appears here only in
its redacted form, whoever triggers the generation.

Each manual note is printed exactly ONCE, in full (up to the 1000 characters `apply_notes` keeps), as a quote: at the
entity or group address it belongs to, else in "Logikbausteine" or "Weitere manuelle Notizen". Where a noted node
only appears as a sender or receiver, the entry points to that section instead of repeating the text (a logic block
can drive dozens of lights; repeating its note would multiply the chapter). Both note sections are in the overview,
apart from the rooms, so the size cap of a floor never drops a note.

Per room (`knx_rooms.RoomFinder`: ETS function, GA prefix, HA area of the entity, middle group, else "Zentral"): the entities with their
senders (sure / may send), automations, scripts, scenes, dashboards and the receivers of their status, taken from
`knx_explain.explain_full` at depth 1; then the group addresses no entity is bound to. Logic blocks follow in a section
of their own (with device and address, because they often share one name) and notes on other nodes; both are
in the overview.

Rules that matter:

- The room is the place of the effect, never of the hardware (`knx_rooms`). Where a device is built in is shown
  separately ("verbaut in ...") and decides nothing.
- Everything that is third-party text (names, notes) is escaped: table and markup characters, HTML, and a note's lines
  are quoted so none of them can open a heading or a list. Inside code spans (entity ids, addresses) nothing is
  escaped, Markdown would show the backslash there; a backtick is replaced instead.
- Bounded: `MAX_CHARS` per chapter; the cut falls between entries and is flagged in the text.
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
           "ha-bereich": "Bereich der Entität in Home Assistant",
           "mittelgruppe": "Mittelgruppe der Gruppenadresse", "zentral": "keine Zuordnung möglich"}
EMPTY = ("_Noch keine KNX-Verknüpfungen eingelesen. Sobald Home Assistant mit einem ETS-Projekt erreichbar ist und "
         "ein Scan lief (oder unter „Verknüpfungen neu einlesen“), erscheinen sie hier._\n")
_INTRO = ("Die Räume stehen je Geschoss in eigenen Kapiteln (unten aufgelistet). Der Raum ist der Ort der Wirkung, nicht "
          "der Ort des Aktors (der sitzt oft im Verteiler).\n")
_FLOOR_INTRO = ("Pro Raum steht, was dort schaltet und wohin der Status geht. „Raum laut“ sagt, woher der Raum stammt: "
                "Er ist der Ort der Wirkung, nicht der Ort des Aktors. Logikbausteine und manuelle Notizen stehen im "
                "Kapitel „KNX & Verknüpfungen“.\n")
OVERVIEW_SLUG = "knx-verknuepfungen"
CENTRAL_SLUG = "knx-zentral-und-uebergreifend"
CENTRAL_TITLE = "KNX: Zentral und übergreifend"
LOGIC_HEAD = "Logikbausteine"
OTHER_HEAD = "Weitere manuelle Notizen"
_MARKUP = re.compile(r"([\\*_\[\]|#])")


def _cut(text: str, limit: int) -> str:
    """Shortens to `limit` with an ellipsis and closes a bracket the cut left open."""
    if len(text) <= limit:
        return text
    text = text[:limit - 1].rstrip() + "…"
    return text + ")" * max(0, text.count("(") - text.count(")"))


def _t(value: object, limit: int = _NAME_MAX) -> str:
    """One line of third-party text, safe inline: no newline, no table/markup/HTML characters."""
    text = _cut(re.sub(r"\s+", " ", str(value or "")).strip(), limit)
    text = text.replace("`", "'").replace("<", "‹").replace(">", "›")
    return _MARKUP.sub(r"\\\1", text) or "-"


def _code(value: object) -> str:
    """Inside a code span: no escaping (it would show), only no backtick and no newline."""
    return _cut(re.sub(r"\s+", " ", str(value or "")).strip(), _NAME_MAX).replace("`", "'") or "-"


def _quote(note: str, indent: str = "  ") -> list[str]:
    """A note as a quote, line by line and in full (never cut here: `apply_notes` already bounds it)."""
    lines = [_t(line, 10**6) if line.strip() else "" for line in str(note).split("\n")]
    return [f"{indent}> Manuelle Notiz: {lines[0]}"] + [f"{indent}> {line}".rstrip() for line in lines[1:]]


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
        # entities with a block of their own (bound to a GA): their note is printed there
        self.own_block = {e["dst"] for e in graph["edges"] if e["type"] == "binds"}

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

    def note_ref(self, entry: dict) -> str:
        """A pointer to where the node's note is printed, never the note itself (it is printed once)."""
        if not entry.get("notiz"):
            return ""
        node = self.nodes.get(entry.get("nodeId", "")) or {}
        if node.get("type") == "logic":
            return f" (Manuelle Notiz unter „{LOGIC_HEAD}“ im Kapitel „KNX & Verknüpfungen“)"
        if node.get("id") in self.own_block:
            return " (Manuelle Notiz an deren Eintrag)"
        return f" (Manuelle Notiz unter „{OTHER_HEAD}“ im Kapitel „KNX & Verknüpfungen“)"

    def sender_text(self, entry: dict) -> str:
        text = _t(entry.get("zusammenfassung") or entry.get("label"))
        place = self.installed_in(entry.get("nodeId", ""))
        if place:
            text += f" (verbaut in {_t(place)})"
        return text + self.note_ref(entry)

    def plain(self, entry: dict) -> str:
        return _t(entry.get("label")) + self.note_ref(entry)


def _room_key(room: dict) -> tuple:
    if room["source"] == "zentral":
        return ("zentral", "", ZENTRAL)
    if room["source"] == "ha-bereich" and not room["roomId"]:
        return ("area", room.get("areaId") or "", room["label"])  # never merged with a middle group of the same name
    return ("room" if room["roomId"] else "grp", room["roomId"] or "", room["label"])


def _sort_key(key: tuple) -> tuple:
    kind, room_id, label = key
    if kind == "zentral":
        return (2, 0, "", "")
    found = _NUMBER.match(label) if kind == "room" else None
    if found:
        return (0, int(found.group(1)), label.lower(), room_id)
    return (1, 0, label.lower(), room_id)


def _source_note(source: str, section_source: str) -> str:
    """The source of the room per entry only where it differs from the one named under the section heading."""
    return "" if source == section_source else f" – Raum laut: {_SOURCE[source]}"


def _entity_block(view: _View, node: dict, source_note: str) -> str | None:
    """None: no link and no note, the entity goes into the section's "Ohne Verknüpfung" line."""
    result, _ = explain_full(view.graph, node, 1)
    who, status = result.get("wer_schaltet") or {}, result.get("status_geht_an") or {}

    def items(section: dict | None) -> list[dict]:
        return list((section or {}).get("items") or [])

    lines = [f"- **{_t(node['label'])}** (`{_code(node['attrs'].get('entityId') or node['id'])}`){source_note}"]
    for title, entries, sender in (
            ("Sendet", items(who.get("sicher")), True), ("Kann senden", items(who.get("kannSenden")), True),
            ("Automationen", items(who.get("automationen")), False), ("Skripte", items(who.get("skripte")), False),
            ("Szenen", items(who.get("szenen")), False), ("Dashboards", items(who.get("dashboards")), False),
            ("Status geht an", items(status.get("empfaenger")), True),
            ("Status löst aus", items(status.get("automationenLoesenAus")), False)):
        if entries:
            lines.append(f"  - {title}: " + _names([view.sender_text(e) if sender else view.plain(e) for e in entries]))
    if len(lines) == 1 and not node["attrs"].get("note"):
        return None
    if len(lines) == 1:
        lines.append("  - Keine Verknüpfung im Projekt bekannt.")
    if node["attrs"].get("note"):
        lines += _quote(node["attrs"]["note"])
    return "\n".join(lines)


def _ga_has_links(view: _View, ga: dict) -> bool:
    return any(e["type"] == "sends" and e["src"] in view.nodes for e in view.ins.get(ga["id"], [])) or any(
        e["type"] == "receives" and e["dst"] in view.nodes for e in view.outs.get(ga["id"], []))


def _ga_block(view: _View, ga: dict, source_note: str) -> str | None:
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
    lines = [f"- Gruppenadresse `{_code(address)}` **{_t(ga['label'])}**{source_note}"]
    for title, entries in (("Sendet", sure), ("Kann senden", may), ("Empfängt", receivers)):
        if entries:
            lines.append(f"  - {title}: " + _names(sorted(set(entries))))
    if ga["attrs"].get("note"):
        lines += _quote(ga["attrs"]["note"])
    return "\n".join(lines)


def _logic_section(view: _View) -> list[str]:
    blocks = []
    logic = sorted((n for n in view.nodes.values() if n["type"] == "logic"),
                   key=lambda n: ((view.device_of(n["id"]) or {}).get("label", ""), n["label"], n["id"]))
    for node in logic:
        device = view.device_of(node["id"])
        where = (f"Gerät {_t(device['label'])}, `{_code(device['attrs'].get('address') or device['id'])}`, "
                 f"Kanal `{_code(node['attrs'].get('channel') or node['id'])}`") if device else f"`{_code(node['id'])}`"
        lines = [f"- **{_t(node['label'])}** ({where})"]
        if view.installed_in(node["id"]):
            lines[0] += f", verbaut in {_t(view.installed_in(node['id']))}"
        if node["attrs"].get("note"):
            lines += _quote(node["attrs"]["note"])
        blocks.append("\n".join(lines))
    return blocks


def _floor_of(view: _View, room_id: str) -> dict | None:
    """The ETS floor a room sits in (space -contains-> space, upwards); None if it hangs under no floor."""
    seen, current = set(), room_id
    while current not in seen:
        seen.add(current)
        parent = next((view.nodes[e["src"]] for e in view.ins.get(current, [])
                       if e["type"] == "contains" and view.nodes.get(e["src"], {}).get("type") == "room"), None)
        if parent is None:
            return None
        if parent["attrs"].get("kind") == "floor":
            return parent
        current = parent["id"]
    return None


def _slug(text: str) -> str:
    text = text.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:60] or "geschoss"


def _bounded(head: str, parts: list[tuple[str, list[str]]]) -> str:
    """`head` and then the sections, cut between entries at `MAX_CHARS` with a note in the text."""
    out, total, cut = [head], len(head), False
    for heading, blocks in parts:
        for i, block in enumerate(blocks):
            chunk = (heading + "\n\n" if i == 0 else "") + block + "\n"
            if total + len(chunk) > MAX_CHARS - 300:
                cut = True
                break
            out.append(chunk)
            total += len(chunk) + 1  # the newline that joins the chunks
        if cut:
            break
    if cut:
        out.append("\n_Gekürzt: Das Kapitel ist zu groß für die Dokumentation. Den Rest zeigt der Assistent auf Nachfrage._\n")
    return "\n".join(out)


def build(graph: dict | None, notes: dict[str, str] | None = None) -> dict:
    """Stored graph + manual notes -> {"overview": Markdown, "pages": [{"slug", "title", "body"}]}.

    The overview is the body of the chapter `OVERVIEW_SLUG` (intro, the list of the floor chapters, the logic blocks
    and the other manual notes). Every ETS floor with content gets a chapter of its own; rooms that hang under no
    floor and every section that is no ETS room (middle group, "Zentral") go into one chapter `CENTRAL_SLUG`: a
    middle group named "EG" is not matched to a floor by its name, that would be a guess."""
    if not graph or not graph.get("nodes"):
        return {"overview": EMPTY, "pages": []}
    view = _View(collapse_channels(apply_notes(graph, notes or {})))
    # room key -> [(sort key, node, source of the room, "entity" | "ga")]; blocks are built per section, because the
    # source of the room is named once under the heading and per entry only where it differs.
    sections: dict[tuple, list[tuple[str, dict, str, str]]] = {}
    bound_gas: set[str] = set()
    shown_gas: set[str] = set()
    shown_entities: set[str] = set()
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
        shown_entities.add(node["id"])
        sections.setdefault(best[0], []).append((node["label"].lower() + node["id"], node, best[1][0]["source"],
                                                 "entity"))
    for node in view.graph["nodes"]:
        if node["type"] != "ga" or node["id"] in bound_gas:
            continue
        if _ga_has_links(view, node):
            room = view.rooms.of(node)
            shown_gas.add(node["id"])
            sections.setdefault(_room_key(room), []).append(("~" + node["label"].lower() + node["id"], node,
                                                             room["source"], "ga"))

    # floor chapters: (sort key, slug, title) -> sections
    floors: dict[tuple[str, str, str], list[tuple[str, list[str]]]] = {}
    central = ("~", CENTRAL_SLUG, CENTRAL_TITLE)
    used = {OVERVIEW_SLUG, CENTRAL_SLUG}
    floor_keys: dict[str, tuple[str, str, str]] = {}
    for key in sorted(sections, key=_sort_key):
        floor = _floor_of(view, key[1]) if key[0] == "room" else None
        if floor is None:
            target = central
        elif floor["id"] in floor_keys:
            target = floor_keys[floor["id"]]
        else:
            slug, n = "knx-" + _slug(floor["label"]), 2
            while slug in used:
                slug, n = f"knx-{_slug(floor['label'])}-{n}", n + 1
            used.add(slug)
            target = floor_keys[floor["id"]] = (floor["label"].lower(), slug, f"KNX: {_t(floor['label'])}")
        entries = sorted(sections[key], key=lambda x: x[0])
        counts: dict[str, int] = {}
        for _, _, source, _ in entries:
            counts[source] = counts.get(source, 0) + 1
        main = sorted(counts, key=lambda src: (-counts[src], src))[0]
        blocks, unlinked = [], []
        for _, node, source, kind in entries:
            note = _source_note(source, main)
            block = _entity_block(view, node, note) if kind == "entity" else _ga_block(view, node, note)
            if block:
                blocks.append(block)
            else:
                unlinked.append(f"{_t(node['label'])} (`{_code(node['attrs'].get('entityId') or node['id'])}`){note}")
        if unlinked:
            blocks.append("- Ohne Verknüpfung im Projekt: " + ", ".join(unlinked))
        floors.setdefault(target, []).append((f"## {_t(key[2])}\n\n_Raum laut: {_SOURCE[main]}_", blocks))

    pages = [{"slug": slug, "title": title, "body": _bounded(_FLOOR_INTRO, parts)}
             for (_, slug, title), parts in sorted(floors.items(), key=lambda kv: kv[0][0])]

    parts: list[tuple[str, list[str]]] = []
    if pages:
        parts.append(("## Kapitel nach Geschoss", [f"- {page['title']}" for page in pages]))
    logic = _logic_section(view)
    if logic:
        parts.append((f"## {LOGIC_HEAD}", logic))
    other = ["\n".join([f"- {_t(n['label'])} (`{_code(n['id'])}`)", *_quote(n["attrs"]["note"])])
             for n in sorted(view.graph["nodes"], key=lambda n: (n["type"], n["label"], n["id"]))
             if n["attrs"].get("note") and n["type"] not in ("logic", "ko")
             and n["id"] not in shown_gas and n["id"] not in shown_entities]
    if other:
        parts.append((f"## {OTHER_HEAD}", other))
    if not parts:
        return {"overview": EMPTY, "pages": []}
    return {"overview": _bounded(_INTRO, parts), "pages": pages}
