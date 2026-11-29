"""KNX links graph: who switches this lamp? (ADR-0028)

A pure function over the raw sources `probe_auth.ha_read_knx_sources` returns -- no network, no
database, so the same input always gives the same output and the content hash used for
versioning is stable. It joins two worlds Home Assistant itself does not connect: the ETS project
(device -> channel -> communication object (KO) -> group address (GA)) and HA (entity ->
automation/script/scene/dashboard).

Rules that matter and are easy to break:

- **Everything is stored KO-exact**, the display level (one box per device channel) is derived by
  `collapse_channels`. Both levels must stay derivable from the stored graph.
- **KO flags -> edges.** `transmit` -> the KO *sends*, and only on the FIRST linked GA (the KNX
  send address; the order of `group_address_links` is taken over unchanged, never sorted).
  `write` -> the KO *receives* on ALL linked GAs. `read`/`update` are only kept as flags.
- **GA <-> entity role is not in the data.** Derived (GA has a KNX receiver -> HA can switch; GA has
  a KNX sender -> HA reads) and marked `derived`; UI entities (`knx/get_entity_config`) give the real role.
- **Automations/scripts: only structured fields** (`entity_id`, `target.entity_id`, `device_id`
  via the registry). Templates, `data` blocks and template sensors with an indirect relation are
  not evaluated -- guessing there would produce confident-looking wrong edges.
- **Placeholders** such as `{{ChNo}}`/`{{GRP_NO}}` in manufacturer texts are resolved when the
  value is known: `{{ChNo}}` from the channel name xknxproject resolved (never from the `CH-<n>` of
  the channel id, see `_resolve`), `{{GRP_NO}}` from the module-instance number `MI-<n>`
  (matches the G1..G12 numbering of a real DALI gateway). Otherwise the raw text stays. Not an error.
- **Positive list of stored fields** (ids, names redacted via `ha_redact`, type, DPT, KO flags,
  role/derived, automation mode/enabled). Raw configs, `last_triggered`, states, webhook ids,
  tokens and action `data` never enter the graph.
- Empty ETS locations/functions are the normal case and must not break anything.
"""
from __future__ import annotations

import json
import re
from typing import Any

from .probe_auth import ha_redact, knx_entity_links

NODE_TYPES = ("device", "channel", "ko", "ga", "logic", "ha_entity", "automation", "script", "scene",
              "group", "dashboard", "ets_function", "room")
_ENTITY_ID = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")
_PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z_]+)\s*\}\}")
_MI_NO = re.compile(r"MI-(\d+)")
_FLAGS = ("read", "write", "communication", "transmit", "update", "read_on_init")
_LABEL_MAX = 200
_PREFIX = {"automation": "auto", "script": "script", "scene": "scene"}


def _label(value: object) -> str:
    return ha_redact(str(value or "").strip())[:_LABEL_MAX]


def _items(value: object) -> list[tuple[str, dict]]:
    """dict {key: item} or list of items (key from `identifier`) -> [(key, item)]."""
    if isinstance(value, dict):
        return [(str(k), v) for k, v in value.items() if isinstance(v, dict)]
    if isinstance(value, list):
        return [(str(v.get("identifier") or v.get("id") or i), v) for i, v in enumerate(value)
                if isinstance(v, dict)]
    return []


def _chno_from_channel_name(raw: str, match: re.Match, channel: dict | None) -> str | None:
    """`{{ChNo}}` taken from the channel name xknxproject already resolved with the module arguments.

    The KO text and the channel name come from the same template (`Kanal {{ChNo}}: 003 Licht` vs.
    `Kanal B`), so the literal text before the placeholder must start the channel name and is
    followed by the value. No such prefix (a channel named by the user) -> unknown, raw text stays.
    """
    prefix = raw[:match.start()].rsplit("}}", 1)[-1]
    name = str((channel or {}).get("name") or "")
    if not prefix.strip() or not name:
        return None
    found = re.match(re.escape(prefix) + r"([A-Za-z0-9]{1,4})(?![A-Za-z0-9])", name)
    return found.group(1) if found else None


def _resolve(text: object, channel_key: str, channel: dict | None) -> str:
    """Resolves `{{ChNo}}` / `{{GRP_NO}}`; an unknown number or placeholder keeps the raw token.

    `{{ChNo}}` never comes from the digits in the channel id: `CH-4` is the id of the channel
    *definition* in the application program, shared by every module instance (MDT AKS: all 23
    module channels are `..._CH-4`), not the channel number shown in the ETS.
    """
    raw = str(text or "")
    number = None
    if channel and str(channel.get("number") or "").isdigit():
        number = str(channel["number"])
    module = (_MI_NO.search(channel_key or "") or [None, None])[1]

    def sub(match: re.Match) -> str:
        name = match.group(1).lower()
        value = (number or _chno_from_channel_name(raw, match, channel)) if name == "chno" else (
            module if name == "grp_no" else None)
        return value if value is not None else match.group(0)
    return _PLACEHOLDER.sub(sub, raw)


class _Graph:
    def __init__(self) -> None:
        self.nodes: dict[str, dict] = {}
        self.edges: dict[str, dict] = {}

    def node(self, node_id: str, node_type: str, label: str, **attrs: Any) -> dict:
        existing = self.nodes.get(node_id)
        if existing is None:
            existing = {"id": node_id, "type": node_type, "label": _label(label) or node_id, "attrs": {}}
            self.nodes[node_id] = existing
        elif label and existing["label"] == node_id:
            existing["label"] = _label(label)
        existing["attrs"].update({k: v for k, v in attrs.items() if v not in (None, "")})
        return existing

    def edge(self, src: str, dst: str, edge_type: str, **attrs: Any) -> None:
        attrs = {k: v for k, v in attrs.items() if v not in (None, "")}
        key = json.dumps([src, dst, edge_type, attrs], sort_keys=True, ensure_ascii=False)
        self.edges[key] = {"src": src, "dst": dst, "type": edge_type, "attrs": attrs}

    def result(self, meta: dict) -> dict:
        edges = sorted(self.edges.values(),
                       key=lambda e: (e["src"], e["dst"], e["type"], json.dumps(e["attrs"], sort_keys=True)))
        return {"meta": meta, "nodes": sorted(self.nodes.values(), key=lambda n: n["id"]), "edges": edges}


# --- ETS side -----------------------------------------------------------------------------------

def _build_ets(g: _Graph, project: dict) -> tuple[dict[str, str], dict[str, set[str]], dict[str, set[str]]]:
    """Returns (GA identifier/address -> address, GAs with a KNX receiver, GAs with a KNX sender)."""
    gas = project.get("group_addresses") if isinstance(project.get("group_addresses"), (dict, list)) else {}
    ga_alias: dict[str, str] = {}
    for key, ga in _items(gas):
        address = str(ga.get("address") or key)
        ga_alias[key] = ga_alias[address] = address
        if ga.get("identifier"):
            ga_alias[str(ga["identifier"])] = address
        dpt = ga.get("dpt") if isinstance(ga.get("dpt"), dict) else {}
        g.node(f"ga:{address}", "ga", ga.get("name") or address, address=address,
               dpt=f"{dpt['main']}.{dpt.get('sub') or 0:03d}" if isinstance(dpt.get("main"), int) else "")

    receivers: dict[str, set[str]] = {}
    senders: dict[str, set[str]] = {}
    devices = _items(project.get("devices"))
    device_of_ko: dict[str, str] = {}
    # Channel ids are only unique WITHIN a device: every MDT AKS has `MD-1_M-1_MI-1_CH-4`, every
    # binary input `CH-4`. Keyed by the channel id alone, the last device would take every KO.
    channels: dict[tuple[str, str], dict] = {}  # (device address, channel key) -> channel
    for address, device in devices:
        g.node(f"dev:{address}", "device", device.get("name") or address, address=address,
               manufacturer=_label(device.get("manufacturer_name")), product=_label(device.get("product_name")))
        for ch_key, channel in _items(device.get("channels")):
            channels[(address, ch_key)] = channel
        for ko_id in device.get("communication_object_ids") or []:
            device_of_ko[str(ko_id)] = address

    for (address, ch_key), channel in channels.items():
        name = _resolve(channel.get("name"), ch_key, channel)
        is_logic = "logik" in name.lower()
        g.node(f"{'logic' if is_logic else 'ch'}:{address}/{ch_key}", "logic" if is_logic else "channel",
               name or ch_key, channel=ch_key, number=channel.get("number"))
        g.edge(f"dev:{address}", f"{'logic' if is_logic else 'ch'}:{address}/{ch_key}", "contains")

    for ko_id, ko in _items(project.get("communication_objects")):
        device_address = str(ko.get("device_address") or device_of_ko.get(ko_id) or "")
        ch_key = str(ko.get("channel") or "")
        channel = channels.get((device_address, ch_key))
        flags = ko.get("flags") if isinstance(ko.get("flags"), dict) else {}
        flag_names = sorted(f for f in _FLAGS if flags.get(f))
        text = _resolve(ko.get("text"), ch_key, channel)
        function_text = _resolve(ko.get("function_text"), ch_key, channel)
        dpts = ko.get("dpts") if isinstance(ko.get("dpts"), list) else []
        dpt = ",".join(f"{d['main']}.{d.get('sub') or 0:03d}" for d in dpts
                       if isinstance(d, dict) and isinstance(d.get("main"), int))
        node_id = f"ko:{ko_id}"
        g.node(node_id, "ko", f"{text} {function_text}".strip() or ko_id, text=_label(text),
               functionText=_label(function_text), number=ko.get("number"), flags=flag_names, dpt=dpt)
        if channel is not None:
            prefix = "logic" if "logik" in _resolve(channel.get("name"), ch_key, channel).lower() else "ch"
            container = f"{prefix}:{device_address}/{ch_key}"
        else:
            container = f"dev:{device_address}" if device_address else ""
        if container in g.nodes:
            g.edge(container, node_id, "contains")
        links = [ga_alias.get(str(link), str(link)) for link in ko.get("group_address_links") or []]
        for position, address in enumerate(links):
            g.node(f"ga:{address}", "ga", address, address=address)
            if flags.get("transmit") and position == 0:
                g.edge(node_id, f"ga:{address}", "sends")
                senders.setdefault(address, set()).add(node_id)
            if flags.get("write"):
                g.edge(f"ga:{address}", node_id, "receives")
                receivers.setdefault(address, set()).add(node_id)

    _build_rooms(g, project, devices, ga_alias)
    return ga_alias, receivers, senders


def _build_rooms(g: _Graph, project: dict, devices: list[tuple[str, dict]], ga_alias: dict[str, str]) -> None:
    def walk(spaces: object, parent: str | None) -> None:
        for key, space in _items(spaces):
            node_id = f"room:{key}"
            g.node(node_id, "room", space.get("name") or key, kind=str(space.get("type") or "").lower())
            if parent:
                g.edge(parent, node_id, "contains")
            for address in space.get("devices") or []:
                if f"dev:{address}" in g.nodes:
                    g.edge(f"dev:{address}", node_id, "installed_in")
            walk(space.get("spaces"), node_id)

    locations = project.get("locations")
    walk(locations.get("spaces") if isinstance(locations, dict) and "spaces" in locations else locations, None)
    for key, function in _items(project.get("functions")):
        node_id = f"func:{key}"
        g.node(node_id, "ets_function", function.get("name") or key, usage=_label(function.get("usage_text")))
        space = function.get("space_id")
        if space and f"room:{space}" in g.nodes:
            g.edge(node_id, f"room:{space}", "effect_in")
        group_addresses = function.get("group_addresses")
        refs = list(group_addresses.keys()) if isinstance(group_addresses, dict) else (
            [str(x.get("address") if isinstance(x, dict) else x) for x in group_addresses or []])
        for ref in refs:
            address = ga_alias.get(str(ref))
            if address and f"ga:{address}" in g.nodes:
                g.edge(node_id, f"ga:{address}", "contains")


# --- HA side ------------------------------------------------------------------------------------

def _config_roles(config: object, found: dict[str, set[str]]) -> None:
    """UI entity config -> {ga: {"switch", "state"}} (`write` addresses switch, `state` ones are read)."""
    if isinstance(config, dict):
        for key, role in (("write", "switch"), ("state", "state")):
            if isinstance(config.get(key), str) and config[key]:
                found.setdefault(config[key], set()).add(role)
        for value in config.values():
            _config_roles(value, found)
    elif isinstance(config, list):
        for value in config:
            _config_roles(value, found)


def _entity_node(g: _Graph, entity_id: str, names: dict[str, str]) -> str:
    domain = entity_id.split(".", 1)[0]
    kind = {"automation": "automation", "script": "script", "scene": "scene"}.get(domain, "ha_entity")
    node_id = f"{_PREFIX.get(domain, 'ent')}:{entity_id}"
    g.node(node_id, kind, names.get(entity_id) or entity_id, entityId=entity_id)
    return node_id


def _build_entities(g: _Graph, sources: dict, receivers: dict, senders: dict, ga_alias: dict) -> dict:
    """Binds GAs to HA entities. Returns the registry views the automation parser needs."""
    registry = [r for r in sources.get("entityRegistry") or [] if isinstance(r, dict)]
    names = dict(sources.get("names") or {})
    by_unique = {r["unique_id"]: r for r in registry
                 if r.get("platform") == "knx" and r.get("unique_id") and r.get("entity_id")}
    for row in registry:
        if row.get("entity_id") and not names.get(row["entity_id"]):
            names[row["entity_id"]] = row.get("name") or row.get("original_name") or ""
    by_device: dict[str, list[str]] = {}
    for row in registry:
        if row.get("device_id") and row.get("entity_id"):
            by_device.setdefault(str(row["device_id"]), []).append(row["entity_id"])

    ui_roles: dict[str, dict[str, set[str]]] = {}
    for entity_id, config in (sources.get("entityConfigs") or {}).items():
        found: dict[str, set[str]] = {}
        _config_roles(config, found)
        ui_roles[entity_id] = {ga_alias.get(ga, ga): roles for ga, roles in found.items()}

    for link in knx_entity_links(sources.get("entitiesByGroup")):
        row = by_unique.get(link["uniqueId"])
        address = ga_alias.get(link["ga"], link["ga"])
        if row is None or f"ga:{address}" not in g.nodes:
            continue
        entity_id = row["entity_id"]
        node_id = _entity_node(g, entity_id, names)
        known = ui_roles.get(entity_id, {}).get(address)
        if known:
            for role in sorted(known):
                g.edge(f"ga:{address}", node_id, "binds", role=role)
            continue
        roles = [r for r, present in (("switch", address in receivers), ("state", address in senders)) if present]
        for role in roles or ["unknown"]:
            g.edge(f"ga:{address}", node_id, "binds", role=role, derived=True)
    return {"names": names, "byDevice": by_device}


def _entity_ids(value: object) -> list[str]:
    if isinstance(value, str):
        return [value] if _ENTITY_ID.match(value) else []
    if isinstance(value, list):
        return [e for item in value for e in _entity_ids(item)]
    return []


_SKIP_KEYS = {"data", "data_template", "variables", "event_data", "service_template", "value_template",
              "description", "alias", "id", "use_blueprint"}


def _collect(node: object, role: str, out: list[tuple[str, str, str]], by_device: dict[str, list[str]]) -> None:
    """Walks a trigger/condition/action tree; collects (role, entity_id, service) from structured
    fields only. A nested `conditions`/`if` inside an action tree is a condition."""
    if isinstance(node, list):
        for item in node:
            _collect(item, role, out, by_device)
        return
    if not isinstance(node, dict):
        return
    step_service = ""
    for key in ("action", "service"):
        if isinstance(node.get(key), str):
            step_service = node[key]
    for key in ("entity_id", "target"):
        value = node.get(key)
        ids = _entity_ids(value) if key == "entity_id" else (
            _entity_ids(value.get("entity_id")) if isinstance(value, dict) else [])
        out += [(role, e, step_service) for e in ids]
    devices = node.get("device_id") or (node["target"].get("device_id") if isinstance(node.get("target"), dict) else None)
    for device_id in ([devices] if isinstance(devices, str) else devices if isinstance(devices, list) else []):
        out += [(role, e, step_service) for e in by_device.get(device_id, [])]
    if step_service and re.match(r"^script\.[a-z0-9_]+$", step_service) and step_service != "script.turn_on":
        out.append((role, step_service, "script.call"))
    for key, value in node.items():
        if key in _SKIP_KEYS or key in ("entity_id", "target", "device_id") or isinstance(value, str):
            continue
        child_role = ("condition" if key in ("conditions", "condition", "if") else
                      "trigger" if key in ("triggers", "trigger") and role == "trigger" else role)
        _collect(value, child_role, out, by_device)


def _build_automations(g: _Graph, sources: dict, views: dict) -> None:
    names, by_device = views["names"], views["byDevice"]
    for source_key, kind in (("automations", "automation"), ("scripts", "script")):
        for item in sources.get(source_key) or []:
            entity_id = item.get("entityId") or ""
            if not _ENTITY_ID.match(entity_id):
                continue
            config = item.get("config") if isinstance(item.get("config"), dict) else {}
            node_id = f"{_PREFIX[kind]}:{entity_id}"
            g.node(node_id, kind, item.get("name") or entity_id, entityId=entity_id,
                   mode=str(item.get("mode") or config.get("mode") or ""),
                   enabled=bool(item.get("enabled", True)) if kind == "automation" else None)
            found: list[tuple[str, str, str]] = []
            if kind == "automation":
                _collect(config.get("triggers") or config.get("trigger") or [], "trigger", found, by_device)
                _collect(config.get("conditions") or config.get("condition") or [], "condition", found, by_device)
            _collect(config.get("actions") or config.get("action") or config.get("sequence") or [],
                     "action", found, by_device)
            if item.get("blueprintFallback"):
                inputs = (config.get("use_blueprint") or {}).get("input") or {}
                for target in sorted({e for v in inputs.values() for e in _entity_ids(v)}):
                    g.edge(node_id, _entity_node(g, target, names), "input", role="blueprint_input", derived=True)
            for role, target, service in found:
                domain = target.split(".", 1)[0]
                if target == entity_id:
                    continue
                if role == "action" and (domain in ("script", "scene", "automation") or service == "script.call"):
                    g.edge(node_id, _entity_node(g, target, names), "calls")
                else:
                    g.edge(node_id, _entity_node(g, target, names), role)
    for item in sources.get("scenes") or []:
        entity_id = item.get("entityId") or ""
        if not _ENTITY_ID.match(entity_id):
            continue
        node_id = _entity_node(g, entity_id, {entity_id: item.get("name")})
        config = item.get("config") if isinstance(item.get("config"), dict) else {}
        for target in sorted(config.get("entities") or []) if isinstance(config.get("entities"), (dict, list)) else []:
            if isinstance(target, str) and _ENTITY_ID.match(target):
                g.edge(node_id, _entity_node(g, target, names), "contains")


def _build_groups(g: _Graph, sources: dict, names: dict) -> None:
    """Helpers/groups: a referenced entity whose state carries an `entity_id` list contains them."""
    members = sources.get("members") or {}
    for node in list(g.nodes.values()):
        entity_id = node["attrs"].get("entityId")
        if node["type"] == "ha_entity" and entity_id in members and members[entity_id]:
            node["type"] = "group"
            for target in sorted(set(_entity_ids(members[entity_id]))):
                g.edge(node["id"], _entity_node(g, target, names), "contains")


def _cards(node: object, found: dict[str, bool], operated: bool = False) -> None:
    if isinstance(node, list):
        for item in node:
            _cards(item, found, operated)
    elif isinstance(node, dict):
        tap = node.get("tap_action")
        tap_action = tap.get("action") if isinstance(tap, dict) else None
        interactive = (tap_action not in (None, "none")) or node.get("type") in ("button", "light", "tile")
        for key in ("entity", "entity_id"):
            if isinstance(node.get(key), str) and _ENTITY_ID.match(node[key]):
                found[node[key]] = found.get(node[key], False) or interactive or operated
        for key, value in node.items():
            if key == "entities" and isinstance(value, list):
                for entry in value:
                    if isinstance(entry, str) and _ENTITY_ID.match(entry):
                        found[entry] = found.get(entry, False) or interactive
                    else:
                        _cards(entry, found, interactive)
            elif isinstance(value, (list, dict)) and key not in ("tap_action", "hold_action", "double_tap_action"):
                _cards(value, found, interactive and key == "card")


def _build_dashboards(g: _Graph, sources: dict, names: dict) -> None:
    for path, config in sorted((sources.get("dashboards") or {}).items()):
        if not isinstance(config, dict) or "strategy" in config:
            continue
        node_id = f"dash:{path or 'default'}"
        g.node(node_id, "dashboard", config.get("title") or path or "Standard-Dashboard", urlPath=path or "",
               role="Bedienstelle")
        found: dict[str, bool] = {}
        _cards(config.get("views") or [], found)
        for entity_id, operated in sorted(found.items()):
            g.edge(node_id, _entity_node(g, entity_id, names), "operates" if operated else "shows", derived=True)


# --- entry points ---------------------------------------------------------------------------------

def build_graph(sources: dict) -> dict:
    """Raw HA/ETS sources -> {meta, nodes, edges}; deterministic (sorted, deduplicated)."""
    g = _Graph()
    project = sources.get("project") if isinstance(sources.get("project"), dict) else {}
    base = sources.get("base") if isinstance(sources.get("base"), dict) else {}
    info = base.get("project_info") if isinstance(base.get("project_info"), dict) else {}
    project_info = project.get("info") if isinstance(project.get("info"), dict) else {}
    meta = {"projectLastModified": str(info.get("last_modified") or project_info.get("last_modified") or ""),
            "xknxprojectVersion": str(base.get("xknxproject_version") or project_info.get("xknxproject_version") or "")}
    ga_alias, receivers, senders = _build_ets(g, project)
    views = _build_entities(g, sources, receivers, senders, ga_alias)
    _build_automations(g, sources, views)
    _build_groups(g, sources, views["names"])
    _build_dashboards(g, sources, views["names"])
    return g.result(meta)


def collapse_channels(graph: dict) -> dict:
    """Display level: folds KO nodes into their channel/logic box (or device). Parallel edges of the
    same type merge; `attrs.viaKo` lists the KOs, `attrs.flags` the union of their flags; each box gets
    a `summary` from its KO texts, e.g. "BE1 · Eingang 4: Taster 000 (Umschalten)"."""
    nodes = {n["id"]: n for n in graph["nodes"]}
    container: dict[str, str] = {}
    for edge in graph["edges"]:
        if edge["type"] == "contains" and edge["dst"] in nodes and nodes[edge["dst"]]["type"] == "ko":
            container[edge["dst"]] = edge["src"]
    parents = {e["dst"]: e["src"] for e in graph["edges"]
               if e["type"] == "contains" and nodes.get(e["dst"], {}).get("type") in ("channel", "logic")}
    texts: dict[str, list[str]] = {}
    for ko_id, box in container.items():
        text = (nodes[ko_id]["attrs"].get("functionText") or nodes[ko_id]["attrs"].get("text") or "")
        if text and text not in texts.setdefault(box, []):
            texts[box].append(text)

    out_nodes = []
    for node in graph["nodes"]:
        if node["type"] == "ko":
            continue
        copy = {**node, "attrs": dict(node["attrs"])}
        if node["type"] in ("channel", "logic"):
            device = nodes.get(parents.get(node["id"], ""), {}).get("label", "")
            summary = f"{device} · {node['label']}" if device else node["label"]
            if texts.get(node["id"]):
                summary += f" ({'; '.join(texts[node['id']])})"
            copy["attrs"]["summary"] = summary
        out_nodes.append(copy)

    merged: dict[tuple, dict] = {}
    for edge in graph["edges"]:
        if edge["type"] == "contains" and edge["dst"] in container:
            continue
        src, dst = container.get(edge["src"], edge["src"]), container.get(edge["dst"], edge["dst"])
        via = edge["src"] if edge["src"] in container else edge["dst"] if edge["dst"] in container else None
        key = (src, dst, edge["type"], json.dumps({k: v for k, v in edge["attrs"].items()}, sort_keys=True))
        entry = merged.setdefault(key, {"src": src, "dst": dst, "type": edge["type"],
                                        "attrs": dict(edge["attrs"])})
        if via:
            entry["attrs"].setdefault("viaKo", []).append(via)
            flags = set(entry["attrs"].get("flags", [])) | set(nodes[via]["attrs"].get("flags", []))
            entry["attrs"]["flags"] = sorted(flags)
    edges = sorted(merged.values(), key=lambda e: (e["src"], e["dst"], e["type"],
                                                   json.dumps(e["attrs"], sort_keys=True)))
    for edge in edges:
        if "viaKo" in edge["attrs"]:
            edge["attrs"]["viaKo"] = sorted(set(edge["attrs"]["viaKo"]))
    return {**graph, "nodes": out_nodes, "edges": edges}
