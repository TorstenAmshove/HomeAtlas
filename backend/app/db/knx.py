"""Persistence for the KNX links graph (ADR-0028, see db/__init__ for the package rules).

A new version row exists only when the content changed: the hash covers the normalised nodes,
edges and ETS meta (`project_info.last_modified`, `xknxproject_version`), never the scan time.
Older versions stay retrievable like the documentation versions; the newest `_KNX_VERSION_KEEP`
are kept and the current one is never deleted.
"""
from __future__ import annotations

import hashlib
import json

from .. import knx_findings
from ..knx_notes import NOTE_MAX, REASON_MAX, clean_note
from ._core import _conn, _dump, _new_id, _now, _row, _rows

_KNX_VERSION_KEEP = 20


def graph_hash(graph: dict, findings: list | None = None) -> str:
    """Hash of nodes, edges, ETS meta and (ADR-0033) the computed findings: a changed rule makes a new version."""
    canonical = {
        "meta": graph.get("meta") or {},
        "nodes": sorted(graph.get("nodes") or [], key=lambda n: n["id"]),
        "edges": sorted(graph.get("edges") or [], key=lambda e: (e["src"], e["dst"], e["type"],
                                                                  json.dumps(e.get("attrs") or {}, sort_keys=True))),
    }
    if findings is not None:
        canonical["findings"] = findings
    return hashlib.sha256(json.dumps(canonical, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def save_graph_if_changed(graph: dict, account_id: str = "", findings: list | None = None) -> dict:
    """Stores `graph` with its findings as a new version unless the newest one has the same content hash.
    `findings` default to `knx_findings.compute(graph)`. Returns {changed, id}. (`id` is the newest version either way.)"""
    if findings is None:
        findings = knx_findings.compute(graph)
    content_hash = graph_hash(graph, findings)
    with _conn() as conn:
        newest = conn.execute(
            "SELECT id, contentHash FROM knxGraphVersions ORDER BY createdAt DESC, rowid DESC LIMIT 1"
        ).fetchone()
        if newest is not None and newest["contentHash"] == content_hash:
            return {"changed": False, "id": newest["id"]}
        version_id = _new_id()
        conn.execute(
            "INSERT INTO knxGraphVersions(id, createdAt, contentHash, accountId, meta, graphJson, nodeCount, edgeCount, "
            "findingsJson) VALUES(?,?,?,?,?,?,?,?,?)",
            (version_id, _now(), content_hash, account_id, _dump(graph.get("meta") or {}), _dump(graph),
             len(graph.get("nodes") or []), len(graph.get("edges") or []), _dump(findings)))
        conn.execute(
            "DELETE FROM knxGraphVersions WHERE id NOT IN "
            "(SELECT id FROM knxGraphVersions ORDER BY createdAt DESC, rowid DESC LIMIT ?)",
            (_KNX_VERSION_KEEP,))
    return {"changed": True, "id": version_id}


def get_graph(version_id: str | None = None) -> dict | None:
    """`{id, createdAt, meta, graph, findings}` of the given version, or the newest; None when there is none."""
    with _conn() as conn:
        if version_id:
            row = conn.execute("SELECT * FROM knxGraphVersions WHERE id = ?", (version_id,)).fetchone()
        else:
            row = conn.execute("SELECT * FROM knxGraphVersions ORDER BY createdAt DESC, rowid DESC LIMIT 1").fetchone()
    record = _row(row)
    if record is None:
        return None
    graph = record["graphJson"] or {"nodes": [], "edges": []}
    findings = record.get("findingsJson")
    if findings is None:  # a version stored before #276: computed on read, not stored
        findings = knx_findings.compute(graph)
    return {"id": record["id"], "createdAt": record["createdAt"], "meta": record["meta"] or {},
            "graph": graph, "findings": findings}


def list_graph_versions() -> list[dict]:
    with _conn() as conn:
        return _rows(conn.execute(
            "SELECT id, createdAt, nodeCount, edgeCount, contentHash FROM knxGraphVersions "
            "ORDER BY createdAt DESC, rowid DESC"))


def set_knx_note(node_id: str, note: str) -> str:
    """Stores the manual note of a graph node (#275, ADR-0030); empty text deletes it. The note lives in its own
    table, never in the graph JSON, so it is neither part of the content hash nor touched by a scan or by
    `_KNX_VERSION_KEEP`. Returns the cleaned text; raises ValueError when it is longer than NOTE_MAX characters
    (counted after cleaning)."""
    text = clean_note(note)
    if len(text) > NOTE_MAX:
        raise ValueError(f"Die Notiz darf höchstens {NOTE_MAX} Zeichen lang sein.")
    with _conn() as conn:
        if not text:
            conn.execute("DELETE FROM knxNotes WHERE nodeId = ?", (node_id,))
        else:
            conn.execute(
                "INSERT INTO knxNotes(nodeId, note, updatedAt) VALUES(?,?,?) "
                "ON CONFLICT(nodeId) DO UPDATE SET note = excluded.note, updatedAt = excluded.updatedAt",
                (node_id, text, _now()))
    return text


def list_knx_notes() -> dict[str, str]:
    """{nodeId: note}, including notes whose node is not in the newest graph (orphaned, kept on purpose)."""
    with _conn() as conn:
        return {r["nodeId"]: r["note"] for r in conn.execute("SELECT nodeId, note FROM knxNotes ORDER BY nodeId")}


def set_finding_ack(key: str, kind: str, subject: str, fingerprint: str, reason: str, acked_by: str) -> str:
    """Acknowledges a finding with a reason (#276, ADR-0033); overwrites an earlier acknowledgement of the key.
    Returns the cleaned reason; raises ValueError when it is empty or longer than REASON_MAX (after cleaning)."""
    text = clean_note(reason)
    if not text or len(text) > REASON_MAX:
        raise ValueError(f"Die Begründung muss 1 bis {REASON_MAX} Zeichen lang sein.")
    with _conn() as conn:
        conn.execute(
            "INSERT INTO knxFindingAcks(key, kind, subject, fingerprint, reason, ackedBy, ackedAt) VALUES(?,?,?,?,?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET kind = excluded.kind, subject = excluded.subject, "
            "fingerprint = excluded.fingerprint, reason = excluded.reason, ackedBy = excluded.ackedBy, "
            "ackedAt = excluded.ackedAt",
            (key, kind, subject, fingerprint, text, acked_by, _now()))
    return text


def delete_finding_ack(key: str) -> bool:
    with _conn() as conn:
        return conn.execute("DELETE FROM knxFindingAcks WHERE key = ?", (key,)).rowcount > 0


def list_finding_acks() -> dict[str, dict]:
    """{key: {fingerprint, reason, ackedBy, ackedAt}}, including acknowledgements of findings that are gone."""
    with _conn() as conn:
        return {r["key"]: {"fingerprint": r["fingerprint"], "reason": r["reason"], "ackedBy": r["ackedBy"],
                           "ackedAt": r["ackedAt"]}
                for r in conn.execute("SELECT * FROM knxFindingAcks ORDER BY key")}
