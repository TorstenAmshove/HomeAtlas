"""Chain around one KNX/HA object for the picture "Verknüpfungen" (#277): a pure function over the DISPLAY graph.

Like `knx_explain` this module imports nothing but `knx_explain` (entry point `resolve`, depth `parse_depth`, the
`Index` and the notes): no database, no source module, no network. The caller hands in the graph that
`knx_graph.collapse_channels` produced (one box per device channel, notes already mixed in and redacted), so the
picture shows exactly what the stored graph says and nothing the assistant could not also learn. The browser only
draws; the traversal lives here so that it cannot differ from the assistant's.

Rules that matter:

- **Signal direction decides the column.** Every edge is turned into `from -> to` (a button `sends` on a GA, the GA
  `receives` at the actuator, an automation acts on an entity, an entity's state is sent to its status GA, ...).
  The column is the number of such steps from the centre, negative upstream (who acts), positive downstream
  (status, consequences). Who is reached both ways keeps the smaller distance, upstream on a tie.
- **One level = one actor.** Channel boxes, logic blocks, automations, scripts and scenes cost one level, GAs and
  entities are connectors and cost nothing. The depth is parsed by `knx_explain.parse_depth` (default 2).
  Logic inputs are never senders of the target: they are simply further upstream of the logic block.
- **Never a warning.** `derived` ("can send") is passed on to `sends` edges only; the picture marks it neutrally.
- **A status reader is an end point.** A channel that only *reads* a GA (`liest`, e.g. a toggle button that needs the
  light's status) did not cause anything: the walk shows it but goes on neither upstream into the status GAs it
  reads nor downstream into what it switches (live: one binary input box reads the status of every light and pulled
  the whole house into each chain). Logic blocks are not affected, their inputs are real causes. The centre itself
  is exempt, so a button's own chain still shows what it reads.
- **Behind an actor of the last level only its direct GAs/entities are drawn** (an automation's trigger, an
  actuator's status GA), nothing further: GAs and entities cost no level and would otherwise fan out, e.g. behind
  every actuator of a central-off GA.
- **At most `2 * depth + 2` columns per side**, because GAs and entities cost no level and could otherwise chain on.
- **Bounded and deterministic:** at most `NODES_MAX` nodes and `LAYER_MAX` per column; ranking = distance, type,
  label, id. The centre and its direct GAs/entities are never cut; what is cut is counted in `hidden`.
- Only a positive list of node fields leaves this module; edges without a kind below are left out (no rooms,
  no dashboard `shows`, which would flood every chain).
"""
from __future__ import annotations

from collections import deque

from .knx_explain import _NO_CHAIN_NOTE, _UNLINKED_CHANNEL_NOTE, Index, parse_depth

NODES_MAX = 80
LAYER_MAX = 12
ACTORS = frozenset({"channel", "logic", "automation", "script", "scene"})
_TYPE_ORDER = {"channel": 0, "logic": 0, "automation": 1, "script": 2, "scene": 3, "ga": 4, "ha_entity": 5,
               "group": 5, "dashboard": 6}
_NODE_ATTRS = ("address", "entityId", "enabled", "area")


def _signal_edges(index: Index) -> list[tuple[str, str, str, bool, int]]:
    """-> [(from, to, kind, derived, kos)] in signal direction, only for the edge types the picture shows.

    A GA counts as a status GA (its `receives` edges become `liest`) only if every entity binds it as `state`. A GA
    that some entity also binds to command (HA `state_address` = `address`, live 49 of 306 state GAs) is a switch
    GA: the actuator receives a command there, and the `state` binding of that same pair is dropped, otherwise the
    actuator would be drawn downstream of the entity and the chain would run on through everything the actuator does.
    """
    roles: dict[str, set] = {}
    pair_roles: dict[tuple[str, str], set] = {}
    for e in index.edges:
        if e["type"] == "binds":
            role = e["attrs"].get("role")
            roles.setdefault(e["src"], set()).add(role)
            pair_roles.setdefault((e["src"], e["dst"]), set()).add(role)
    state_gas = {ga for ga, r in roles.items() if r == {"state"}}
    seen: dict[tuple[str, str, str], tuple[str, str, str, bool, int]] = {}
    for e in index.edges:
        src, dst, typ, attrs = e["src"], e["dst"], e["type"], e["attrs"]
        if src not in index.nodes or dst not in index.nodes:
            continue
        derived, kos = False, len(attrs.get("viaKo") or [])
        if typ == "sends":
            row, derived = (src, dst, "schaltet"), bool(attrs.get("derived"))
        elif typ == "receives":
            row = (src, dst, "liest" if src in state_gas else "schaltet")
        elif typ == "binds":
            if attrs.get("role") == "state" and pair_roles[(src, dst)] - {"state"}:
                continue  # the same entity commands on this GA: one switch edge, no loop back
            row = (dst, src, "liest") if attrs.get("role") == "state" else (src, dst, "schaltet")
        elif typ == "trigger":
            row = (dst, src, "loest_aus")
        elif typ == "condition":
            row = (dst, src, "bedingung")
        elif typ in ("action", "calls"):
            row = (src, dst, "schaltet")
        elif typ == "contains" and index.nodes[src]["type"] in ("scene", "group") and index.nodes[dst]["type"] == "ha_entity":
            row = (src, dst, "enthaelt")
        elif typ == "operates":
            row = (src, dst, "enthaelt")
        else:
            continue
        seen.setdefault(row, (*row, derived, kos))
    return sorted(seen.values())


def _rank(node: dict, layer: int) -> tuple:
    return (abs(layer), _TYPE_ORDER.get(node["type"], 7), str(node["label"]).lower(), node["id"])


def chain(graph: dict, node: dict, depth: object = None) -> dict:
    index = Index(graph)
    levels = parse_depth(depth)
    edges = _signal_edges(index)
    outs: dict[str, list] = {}
    ins: dict[str, list] = {}
    for edge in edges:
        outs.setdefault(edge[0], []).append(edge)
        ins.setdefault(edge[1], []).append(edge)
    centre = node["id"]
    max_hops = 2 * levels + 2

    def walk(adjacent: dict[str, list], other: int) -> dict[str, int]:
        """-> {node id: hops}; BFS that follows one direction and stops after `levels` actors.

        The BFS runs over (node, actors so far): a node reached first over a path with more actors is expanded
        again when a cheaper path reaches it later, otherwise what lies behind it would be cut although it is
        within the depth. `hops` keeps the first (= fewest steps) arrival, which decides the column.
        """
        hops, best = {centre: 0}, {centre: 0}
        queue = deque([(centre, 0, 0)])
        while queue:
            current, steps, spent = queue.popleft()
            if steps >= max_hops:
                continue
            for edge in adjacent.get(current, []):
                nxt = edge[other]
                reader = edge[2] == "liest" and index.nodes[edge[1]]["type"] == "channel"
                if reader and other == 0 and current != centre:
                    continue  # upstream: a channel's status inputs are not its causes
                price = spent + (1 if index.nodes[nxt]["type"] in ACTORS else 0)
                if price > levels or price >= best.get(nxt, levels + 1):
                    continue
                best[nxt] = price
                hops.setdefault(nxt, steps + 1)
                # end points, shown but not followed: a status reader downstream, and what an actor of the
                # last level is directly wired to (its trigger, its output GA)
                behind_last = spent == levels and index.nodes[current]["type"] in ACTORS and current != centre
                if not behind_last and not (reader and other == 1):
                    queue.append((nxt, steps + 1, price))
        return hops

    layers: dict[str, int] = {}
    for nid, hop in walk(outs, 1).items():
        layers[nid] = hop
    for nid, hop in walk(ins, 0).items():
        if nid not in layers or hop <= layers[nid]:  # a tie goes upstream
            layers[nid] = -hop if hop else 0
    # the actuators next to a switch GA (reached upstream, one step before the centre) sit in the centre's column,
    # even if a detour already reached them further out (live: a button that reads the actuator's status GA would
    # put the actuator at -4, where the cap cuts it)
    for ga_id, layer in list(layers.items()):
        if layer == -1 and index.nodes[ga_id]["type"] == "ga" and levels >= 1:
            for edge in outs.get(ga_id, []):
                if edge[2] == "schaltet" and index.nodes[edge[1]]["type"] in ("channel", "logic") and edge[1] != centre:
                    layers[edge[1]] = 0

    protected = {centre} | {n for e in edges if centre in e[:2] for n in e[:2]
                            if index.nodes[n]["type"] in ("ga", "ha_entity", "group")}
    ranked = sorted(layers, key=lambda n: (n not in protected, _rank(index.nodes[n], layers[n])))
    kept: dict[int, list[str]] = {}
    hidden: dict[int, int] = {}
    total = 0
    for nid in ranked:
        layer = layers[nid]
        if nid not in protected and (total >= NODES_MAX or len(kept.get(layer, [])) >= LAYER_MAX):
            hidden[layer] = hidden.get(layer, 0) + 1
            continue
        kept.setdefault(layer, []).append(nid)
        total += 1
    shown = {n for ids in kept.values() for n in ids}
    out_nodes = []
    for layer in sorted(kept):
        for row, nid in enumerate(sorted(kept[layer], key=lambda n: _rank(index.nodes[n], layer))):
            n = index.nodes[nid]
            attrs = n["attrs"]
            item = {"id": nid, "type": n["type"], "label": n["label"], "summary": str(attrs.get("summary") or n["label"]),
                    "layer": layer, "row": row}
            if attrs.get("note"):
                item["note"] = attrs["note"]
            item.update({k: attrs[k] for k in _NODE_ATTRS if attrs.get(k) not in (None, "")})
            out_nodes.append(item)
    out_edges = [{"src": a, "dst": b, "kind": kind, "derived": derived, "kos": kos}
                 for a, b, kind, derived, kos in edges
                 if a in shown and b in shown and a != b]
    result = {"center": centre, "depth": levels, "nodes": out_nodes, "edges": out_edges,
              "hidden": [{"layer": k, "count": v} for k, v in sorted(hidden.items())], "truncated": bool(hidden)}
    if not out_edges:
        result["hinweis"] = (_UNLINKED_CHANNEL_NOTE if node["type"] == "channel" else _NO_CHAIN_NOTE)
    return result

