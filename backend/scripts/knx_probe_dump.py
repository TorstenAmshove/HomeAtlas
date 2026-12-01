"""Prints non-critical facts of what `ha_read_knx_sources` reads, to check assumptions on a real
instance (ADR-0028): order of `group_address_links` (only where a KO sends), placeholder resolution
per device channel, blueprint substitution.

Usage (from backend/): HOMEATLAS_DB_PATH=... HOMEATLAS_KEY_PATH=... python scripts/knx_probe_dump.py
In the container (the image has no scripts/): `docker cp` it to /app/scripts/ and run it with `-w /app`.
`--find <text>` additionally prints the channel-view chain around matching GAs/entities.
The section "HA-Bereiche" (#292, ADR-0032) gives only counts: bound entities with an area of their own / via the HA
device / none, and the room source of every GA.
`--telegrams <GA>` runs one example `knx/query_telegrams` (last 5 on that GA, values redacted) for the live
acceptance of #274 (ADR-0029); nothing is stored.
Prints only ids, names, flags and placeholder texts -- no tokens, no raw configurations."""
import asyncio
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import db, knx_graph, knx_rooms, probe_auth  # noqa: E402


async def main(find: str = "", telegrams: str = "") -> int:
    accounts = [a for a in db.list_accounts(None) if a.get("category") == "homeassistant" and a.get("allowProbe")]
    if not accounts:
        print("Kein freigegebener Home-Assistant-Zugang.")
        return 1
    account = accounts[0]
    system = db.get_system(account.get("systemId") or "") or {}
    result = await probe_auth.ha_read_knx_sources(account.get("url") or system.get("url") or "", account)
    print(f"ok={result['ok']} available={result['available']} error={result['error']!r}")
    for warning in result["warnings"]:
        print("Warnung:", warning)
    if not result["available"]:
        return 0
    src = result["sources"]
    project = src["project"]
    kos = project.get("communication_objects") or {}
    print("\n== Sendende KOs mit mehreren GAs (nur hier zählt die Reihenfolge; die erste ist die Sende-GA) ==")
    for ko_id, ko in kos.items():
        links = ko.get("group_address_links") or []
        if len(links) > 1 and (ko.get("flags") or {}).get("transmit"):
            print(ko_id, ko.get("text"), "GAs:", links)
    print("\n== Platzhalter je Gerät und Kanal: Kanalname (von xknxproject) | Beispiel Rohtext -> aufgelöst ==")
    graph = knx_graph.build_graph(src)
    resolved = {n["id"]: n["attrs"].get("text") for n in graph["nodes"] if n["type"] == "ko"}
    devices = project.get("devices") or {}
    seen: set[tuple[str, str]] = set()
    for ko_id, ko in kos.items():
        raw = ko.get("text") or ""
        key = (str(ko.get("device_address") or ""), str(ko.get("channel") or ""))
        if "{{" not in raw or key in seen:
            continue
        seen.add(key)
        channel = ((devices.get(key[0]) or {}).get("channels") or {}).get(key[1]) or {}
        print(f"{key[0]} {key[1]}: Kanal {channel.get('name')!r} | {raw!r} -> {resolved.get('ko:' + ko_id)!r}")
    print("\n== Blueprint-Automationen ==")
    blueprints = [item for item in src["automations"] if item.get("blueprint")]
    for item in blueprints:
        print(item["entityId"], "Rückfall (nur Eingaben)" if item.get("blueprintFallback") else "aufgelöst")
    if not blueprints:
        print("keine")
    print("\n== Zahlen (#280) ==")
    types = Counter(n["type"] for n in graph["nodes"])
    print(f"Kanal- und Logikknoten: {types['channel'] + types['logic']} (davon Logik: {types['logic']})")
    print("Logikbausteine:", sorted(n["id"] for n in graph["nodes"] if n["type"] == "logic"))
    print(f"Räume: {types['room']}, ETS-Funktionen: {types['ets_function']}")
    edges = Counter(e["type"] for e in graph["edges"])
    sends = [e for e in graph["edges"] if e["type"] == "sends"]
    derived = sum(1 for e in sends if e["attrs"].get("derived"))
    print(f"effect_in: {edges['effect_in']}, installed_in: {edges['installed_in']}, "
          f"sends: {len(sends) - derived} sicher + {derived} 'kann senden'")
    print("\n== HA-Seite ==")
    print(f"HA-Entitäten: {types['ha_entity']}, Automationen: {types['automation']}, Skripte: {types['script']}, "
          f"Szenen: {types['scene']}, Dashboards: {types['dashboard']}")
    binds = [e for e in graph["edges"] if e["type"] == "binds"]
    roles = Counter((e["attrs"].get("role"), "abgeleitet" if e["attrs"].get("derived") else "aus HA") for e in binds)
    print("GA -> Entität (binds):", dict(sorted(roles.items())))
    pairs = Counter((e["src"], e["dst"]) for e in binds)
    print(f"GA/Entität-Paare mit 'switch' UND 'state' zugleich: {sum(1 for n in pairs.values() if n > 1)}")
    print("Automationen/Skripte -> Entität:", {t: edges[t] for t in ("trigger", "condition", "action", "calls", "input")})
    print("Szenen/Gruppen/Dashboards:", {t: edges[t] for t in ("operates", "shows")})
    print("\n== HA-Bereiche (#292) ==")
    areas, device_areas = src.get("areas"), src.get("deviceAreas") or {}
    if areas is None:
        print("Bereiche nicht gelesen (siehe Warnungen)")
    else:
        bound = {e["dst"] for e in binds}
        rows = {r.get("entity_id"): r for r in src["entityRegistry"] if isinstance(r, dict)}
        via = Counter()
        for node in graph["nodes"]:
            if node["id"] in bound and node["type"] == "ha_entity":
                row = rows.get(node["attrs"].get("entityId")) or {}
                via["direkt" if row.get("area_id") in areas else
                    "über Gerät" if device_areas.get(row.get("device_id")) else "ohne"] += 1
        print(f"Bereiche: {len(areas)}, Geräte mit Bereich: {len(device_areas)}, gebundene Entitäten: {dict(via)}")
        finder = knx_rooms.RoomFinder(graph)
        print("Raumquelle je GA:", dict(Counter(finder.of(n)["source"] for n in graph["nodes"] if n["type"] == "ga")))
    per_device = Counter(n["id"].split("/", 1)[0] for n in graph["nodes"] if n["type"] == "channel")
    print("Kanalknoten je Gerät (die 5 größten):", per_device.most_common(5))
    if find:
        _print_chains(graph, find)
    if telegrams:
        await _print_telegrams(account, system, telegrams)
    print(f"\nKnoten: {len(graph['nodes'])}, Kanten: {len(graph['edges'])}")
    return 0


async def _print_telegrams(account: dict, system: dict, address: str) -> None:
    print(f"\n== Telegramme auf {address} (höchstens 5, Werte geschwärzt und gekürzt) ==")
    found = await probe_auth.ha_knx_telegrams(account.get("url") or system.get("url") or "", account, [address])
    print(f"ok={found['ok']} error={found['error']!r} Hinweise={found['errors']}")
    for row in found["telegrams"]:
        print(row)


def _print_chains(graph: dict, find: str) -> None:
    """Channel view around every GA/entity whose label or id contains `find` (at most 5)."""
    view = knx_graph.collapse_channels(graph)
    nodes = {n["id"]: n for n in view["nodes"]}
    hits = [n for n in view["nodes"] if n["type"] in ("ga", "ha_entity")
            and find.lower() in (n["label"] + " " + n["id"]).lower()]
    print(f"\n== Kette um '{find}' ({len(hits)} Treffer, höchstens 5) ==")
    for hit in hits[:5]:
        print(f"\n{hit['id']}  {hit['label']!r}")
        for edge in view["edges"]:
            if hit["id"] not in (edge["src"], edge["dst"]) or edge["type"] == "contains":
                continue
            other = nodes.get(edge["dst"] if edge["src"] == hit["id"] else edge["src"], {})
            arrow = "->" if edge["src"] == hit["id"] else "<-"
            extra = {k: v for k, v in edge["attrs"].items() if k in ("role", "derived")}
            label = (other.get("attrs") or {}).get("summary") or other.get("label")
            print(f"  {arrow} {edge['type']:<9} {other.get('type', '?'):<10} {label!r} {extra or ''}")


if __name__ == "__main__":
    db.init_db()
    args = sys.argv[1:]
    sys.exit(asyncio.run(main(args[args.index("--find") + 1] if "--find" in args[:-1] else "",
                              args[args.index("--telegrams") + 1] if "--telegrams" in args[:-1] else "")))
