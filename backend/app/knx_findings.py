"""Anomalies in the KNX links graph: computed at scan time, stored with the graph version, acknowledged by an admin
(#276, ADR-0033).

A pure function over the stored **KO-exact** graph (no network, no database), like `knx_rooms.py`. The only
module imports are `knx_rooms` (room of a GA) and the stdlib; in particular no source module, so the assistant
tool that reads findings cannot reach a device through here.

Kinds (severity in brackets). Every finding is keyed `<kind>|<subject>`, one per GA except `praefix_ohne_raum`
(one per prefix) and `raum_abweichung` (one per pair of ETS room and HA area):

- `mehrere_sender_status` (warnung): a status GA with >= 2 SURE senders (`sends` edge without `derived`, counted per
  KO). A status GA is a `binds` edge with the real UI role `state` (not `derived`) or a name containing
  status / rückmeld(ung) on the GA or on a sender KO. Derived senders (write + transmit flag, may never send) are
  only named in the detail and never trigger the finding.
- `ga_ohne_ko` (warnung): `attrs.koCount == 0`. Skipped for a graph from before `koCount` existed.
- `ha_ohne_gegenstelle` (warnung): a bound entity switches (role `switch`) but the GA has no receiver, reads
  (role `state`) but the GA has no sender (derived ones count), or has role `unknown`.
- `schalt_ga_ohne_sender` (hinweis): a GA with a receiver that HA switches and no `sends` edge at all. The HA filter
  keeps the ~340 GAs that nobody switches out.
- `sender_unklar` (info): the same, but every `sends` edge is `derived` ("can send").
  Rule 3 on a GA suppresses these two (no double report).
- `raum_abweichung` (warnung): the ETS room (ETS function or GA prefix, never HA area/group) differs from the HA
  area of a bound entity (compared without the room number, case-insensitive). ONE finding per pair (ETS room, HA
  area), listing its GAs and entities: per GA, every light with a switch and a status GA would be reported twice or
  more, and a naming difference ("Badezimmer" / "Bad") hit dozens of GAs on the real project (#276 live check). The
  fingerprint is the pair only, so a further light in an acknowledged pair does not revive it.
- `praefix_ohne_raum` (hinweis): GA names `NNN_...` but no ETS room `NNN - ...`; skipped without any room.

The fingerprint is a hash over the kind and the sorted STABLE ids involved (`ga:`, the container of a sender KO
`ch:`/`logic:`/`dev:`, `room:`, `ent:`, `area:`), never labels: labels carry "?" and "(KO n)" and change when the
owner renames things. It changes exactly when the cause changes, which is what revives an acknowledgement.
`merge` joins findings with the acknowledgements; the stored text is never redacted here (the caller does).
"""
from __future__ import annotations

import hashlib
import json
import re

from .knx_rooms import _GA_PREFIX, _ROOM_NUMBER, RoomFinder

SEVERITIES = ("warnung", "hinweis", "info")
KINDS = ("mehrere_sender_status", "ga_ohne_ko", "ha_ohne_gegenstelle", "schalt_ga_ohne_sender", "sender_unklar",
         "raum_abweichung", "praefix_ohne_raum")
_SEVERITY = {"mehrere_sender_status": "warnung", "ga_ohne_ko": "warnung", "ha_ohne_gegenstelle": "warnung",
             "schalt_ga_ohne_sender": "hinweis", "sender_unklar": "info", "raum_abweichung": "warnung",
             "praefix_ohne_raum": "hinweis"}
_STATUS_WORD = re.compile(r"status|r(?:ü|ue)ckmeld", re.IGNORECASE)


def fingerprint(kind: str, ids: object) -> str:
    return hashlib.sha256(json.dumps([kind, sorted({str(i) for i in ids})], ensure_ascii=False,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()[:16]


def _finding(kind: str, subject: str, title: str, detail: str, nodes: list[str], ids: object) -> dict:
    return {"key": f"{kind}|{subject}", "kind": kind, "severity": _SEVERITY[kind], "subject": subject,
            "title": title, "detail": detail, "nodes": sorted(set(nodes)), "fingerprint": fingerprint(kind, ids)}


def compute(graph: dict) -> list[dict]:
    """Findings of the stored KO-exact graph, sorted by severity, kind, subject (deterministic)."""
    nodes = {n["id"]: n for n in graph.get("nodes") or []}
    container: dict[str, str] = {}
    for edge in graph.get("edges") or []:
        if edge["type"] == "contains" and nodes.get(edge["dst"], {}).get("type") == "ko":
            container[edge["dst"]] = edge["src"]
    sends: dict[str, list[tuple[str, bool]]] = {}  # GA id -> [(ko id, derived)]
    receives: dict[str, list[str]] = {}
    binds: dict[str, list[tuple[str, str, bool]]] = {}  # GA id -> [(entity node id, role, derived)]
    for edge in graph.get("edges") or []:
        attrs = edge.get("attrs") or {}
        if edge["type"] == "sends":
            sends.setdefault(edge["dst"], []).append((edge["src"], bool(attrs.get("derived"))))
        elif edge["type"] == "receives":
            receives.setdefault(edge["src"], []).append(edge["dst"])
        elif edge["type"] == "binds" and edge["dst"] in nodes:
            binds.setdefault(edge["src"], []).append((edge["dst"], str(attrs.get("role") or ""), bool(attrs.get("derived"))))
    gas = sorted((n for n in nodes.values() if n["type"] == "ga"), key=lambda n: n["id"])

    def label(node_id: str) -> str:
        return (nodes.get(node_id) or {}).get("label") or node_id

    def where(ko_id: str) -> str:
        return container.get(ko_id) or ko_id

    found: list[dict] = []
    rule3: set[str] = set()

    for ga in gas:  # 1 mehrere_sender_status
        gid = ga["id"]
        sure = sorted({k for k, derived in sends.get(gid, []) if not derived})
        if len(sure) < 2:
            continue
        texts = [ga["label"]] + [str(nodes[k]["attrs"].get(a) or "") for k in sure if k in nodes
                                 for a in ("text", "functionText")]
        by_role = any(role == "state" and not derived for _, role, derived in binds.get(gid, []))
        if not (by_role or any(_STATUS_WORD.search(t) for t in texts)):
            continue
        maybe = sorted({k for k, derived in sends.get(gid, []) if derived})
        detail = f"{len(sure)} sichere Sender auf der Status-Gruppenadresse: " + ", ".join(label(where(k)) for k in sure)
        if maybe:
            detail += f". Zusätzlich 'kann senden' (nicht gezählt): {', '.join(label(where(k)) for k in maybe)}"
        found.append(_finding("mehrere_sender_status", gid, f"Mehrere Sender auf Status-GA {ga['label']}", detail,
                              [gid, *map(where, sure)], [gid, *map(where, sure)]))

    for ga in gas:  # 3 ha_ohne_gegenstelle (before 4/5, which it suppresses)
        gid = ga["id"]
        broken = sorted({(ent, role) for ent, role, _ in binds.get(gid, [])
                         if (role == "switch" and not receives.get(gid)) or (role == "state" and not sends.get(gid))
                         or role == "unknown"})
        if not broken:
            continue
        rule3.add(gid)
        reasons = {"switch": "schaltet, aber kein KNX-Empfänger", "state": "liest, aber kein KNX-Sender",
                   "unknown": "weder Empfänger noch Sender"}
        detail = "; ".join(f"{label(ent)} {reasons[role]}" for ent, role in broken)
        ents = [ent for ent, _ in broken]
        found.append(_finding("ha_ohne_gegenstelle", gid, f"HA-Entität ohne KNX-Gegenstelle an {ga['label']}", detail,
                              [gid, *ents], [gid, *ents]))

    for ga in gas:  # 4 schalt_ga_ohne_sender / 5 sender_unklar
        gid = ga["id"]
        switchers = sorted({ent for ent, role, _ in binds.get(gid, []) if role == "switch"})
        if gid in rule3 or not receives.get(gid) or not switchers:
            continue
        senders = sends.get(gid, [])
        if not senders:
            found.append(_finding("schalt_ga_ohne_sender", gid, f"Schalt-GA {ga['label']} ohne KNX-Sender",
                                  "Nur Home Assistant schaltet diese Gruppenadresse: " + ", ".join(map(label, switchers)),
                                  [gid, *switchers], [gid, *switchers]))
        elif all(derived for _, derived in senders):
            ko = sorted({where(k) for k, _ in senders})
            found.append(_finding("sender_unklar", gid, f"Sender von {ga['label']} unklar",
                                  "Nur 'kann senden'-Objekte (Schreib- und Übertragen-Flag): " + ", ".join(map(label, ko)),
                                  [gid, *ko, *switchers], [gid, *ko, *switchers]))

    if any("koCount" in ga["attrs"] for ga in gas):  # 2 ga_ohne_ko
        for ga in gas:
            if ga["attrs"].get("koCount") == 0:
                found.append(_finding("ga_ohne_ko", ga["id"], f"GA {ga['label']} ohne Kommunikationsobjekt",
                                      "Die Gruppenadresse ist keinem Kommunikationsobjekt zugeordnet.", [ga["id"]], [ga["id"]]))

    finder = RoomFinder(graph)
    pairs: dict[tuple[str, str], dict] = {}  # (room id, area id) -> {room, area, gas, ents}
    for ga in gas:  # 6 raum_abweichung, one per pair (ETS room, HA area)
        room = finder.of(ga)
        if room["source"] not in ("ets-funktion", "praefix") or not room["roomId"]:
            continue
        numbered = _ROOM_NUMBER.match(room["label"])
        wanted = room["label"][numbered.end() if numbered else 0:].strip().casefold()
        for ent, _, _ in binds.get(ga["id"], []):
            area = nodes[ent]["attrs"].get("area")
            if not (isinstance(area, str) and area.strip()) or area.strip().casefold() == wanted:
                continue
            area_id = str(nodes[ent]["attrs"].get("areaId") or area)
            pair = pairs.setdefault((room["roomId"], area_id), {"room": room["label"], "area": area.strip(),
                                                                 "gas": set(), "ents": set()})
            pair["gas"].add(ga["id"])
            pair["ents"].add(ent)
    for (room_id, area_id), pair in sorted(pairs.items()):
        ents = sorted(pair["ents"])
        shown = ", ".join(label(e) for e in ents[:10]) + (f" und {len(ents) - 10} weitere" if len(ents) > 10 else "")
        detail = (f"ETS-Raum '{pair['room']}', HA-Bereich '{pair['area']}': {len(ents)} Entität(en) an "
                  f"{len(pair['gas'])} Gruppenadresse(n): {shown}")
        found.append(_finding("raum_abweichung", f"{room_id}|area:{area_id}",
                              f"ETS-Raum {pair['room']} ≠ HA-Bereich {pair['area']}", detail,
                              [room_id, *sorted(pair["gas"]), *ents], [room_id, f"area:{area_id}"]))

    if finder.rooms:  # 7 praefix_ohne_raum
        by_prefix: dict[str, list[dict]] = {}
        for ga in gas:
            match = _GA_PREFIX.match(ga.get("label") or "")
            if match and not finder.by_number.get(match.group(1)):
                by_prefix.setdefault(match.group(1), []).append(ga)
        for number, members in sorted(by_prefix.items()):
            found.append(_finding("praefix_ohne_raum", f"prefix:{number}", f"Kein ETS-Raum zum GA-Präfix {number}",
                                  f"{len(members)} Gruppenadressen beginnen mit {number}_, aber es gibt keinen Raum "
                                  f"'{number} - ...': " + ", ".join(m["label"] for m in members[:10]),
                                  [m["id"] for m in members], [f"prefix:{number}"]))

    found.sort(key=lambda f: (SEVERITIES.index(f["severity"]), KINDS.index(f["kind"]), f["subject"]))
    return found


def merge(findings: list[dict], acks: dict[str, dict]) -> list[dict]:
    """Adds `state` (`open`/`acknowledged`), `revived` and `ack` ({reason, ackedBy, ackedAt}) to each finding.

    An acknowledgement counts only while its stored fingerprint equals the current one; otherwise the finding is
    open again (`revived`, the old reason is still delivered). A finding that disappeared keeps its acknowledgement
    in the table and applies again if it returns with the same fingerprint."""
    out = []
    for item in findings:
        ack = acks.get(item["key"])
        current = bool(ack) and ack["fingerprint"] == item["fingerprint"]
        out.append({**item, "state": "acknowledged" if current else "open",
                    "revived": bool(ack) and not current,
                    "ack": {"reason": ack["reason"], "ackedBy": ack["ackedBy"], "ackedAt": ack["ackedAt"]} if ack else None})
    return out


def counts(merged: list[dict]) -> dict:
    """{open, acknowledged, byKind} of merged findings; `byKind` counts only open ones (filter chips, tool)."""
    by_kind: dict[str, int] = {}
    for item in merged:
        if item["state"] == "open":
            by_kind[item["kind"]] = by_kind.get(item["kind"], 0) + 1
    return {"open": sum(by_kind.values()), "acknowledged": sum(1 for i in merged if i["state"] == "acknowledged"),
            "byKind": by_kind}
