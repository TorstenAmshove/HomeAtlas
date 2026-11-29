"""Prints non-critical facts of what `ha_read_knx_sources` reads, to check assumptions on a real
instance (ADR-0028): order of `group_address_links` (only where a KO sends), placeholder resolution
per device channel, blueprint substitution.

Usage (from backend/): HOMEATLAS_DB_PATH=... HOMEATLAS_KEY_PATH=... python scripts/knx_probe_dump.py
In the container (the image has no scripts/): `docker cp` it to /app/scripts/ and run it with `-w /app`.
Prints only ids, names, flags and placeholder texts -- no tokens, no raw configurations."""
import asyncio
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import db, knx_graph, probe_auth  # noqa: E402


async def main() -> int:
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
    print(f"\nKnoten: {len(graph['nodes'])}, Kanten: {len(graph['edges'])}")
    return 0


if __name__ == "__main__":
    db.init_db()
    sys.exit(asyncio.run(main()))
