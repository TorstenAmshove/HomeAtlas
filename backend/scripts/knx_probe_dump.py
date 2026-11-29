"""Prints non-critical facts of what `ha_read_knx_sources` reads, to check assumptions on a real
instance (ADR-0028): order of `group_address_links`, placeholder resolution, blueprint substitution.

Usage (from backend/): HOMEATLAS_DB_PATH=... HOMEATLAS_KEY_PATH=... python scripts/knx_probe_dump.py
Prints only ids, names, flags and placeholder texts -- no tokens, no raw configurations."""
import asyncio
import sys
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
    print("\n== KOs mit mehreren GAs (Reihenfolge wie geliefert; die erste ist die Sende-GA) ==")
    for ko_id, ko in list((project.get("communication_objects") or {}).items()):
        links = ko.get("group_address_links") or []
        if len(links) > 1:
            print(ko_id, ko.get("text"), "flags:", [k for k, v in (ko.get("flags") or {}).items() if v], "GAs:", links)
    print("\n== Platzhalter: Rohtext -> aufgelöst ==")
    graph = knx_graph.build_graph(src)
    resolved = {n["id"]: n["attrs"].get("text") for n in graph["nodes"] if n["type"] == "ko"}
    for ko_id, ko in (project.get("communication_objects") or {}).items():
        raw = ko.get("text") or ""
        if "{{" in raw:
            print(f"{ko.get('channel')}: {raw!r} -> {resolved.get('ko:' + ko_id)!r}")
    print("\n== Blueprint-Automationen ==")
    for item in src["automations"]:
        print(item["entityId"], "Rückfall" if item.get("blueprintFallback") else
              ("aufgelöst" if not (item["config"].get("use_blueprint")) else "?"))
    print(f"\nKnoten: {len(graph['nodes'])}, Kanten: {len(graph['edges'])}")
    return 0


if __name__ == "__main__":
    db.init_db()
    sys.exit(asyncio.run(main()))
