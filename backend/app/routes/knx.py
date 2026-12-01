"""KNX links graph (ADR-0028): read-only JSON for every signed-in role.

The graph itself is built at scan time (`pipeline.read_knx_graph` -> `knx_graph.build_graph`) and
stored versioned; these routes only serve it. The JSON is the interface for the assistant tool,
the documentation chapter, the anomaly checks and the picture. Manual notes on nodes (#275, ADR-0030) live in
their own table: everyone signed in reads them redacted (also mixed into the graph by `knx_graph.apply_notes`), only
an admin reads the original text (`GET /api/knx/notes`) and writes them. `POST /api/knx/refresh`
re-reads the graph right after an ETS upload without a full scan; it ignores
`scanUseCredentials` on purpose (an explicit admin action), but still uses only Home Assistant accounts released
for reading (`allowProbe`), the same read-only path as the scan. The assistant reads the stored graph
through `tools.explain_links` / `knx_explain.py` (ADR-0029), not through these routes. Findings of the graph
(#276, ADR-0033): everyone signed in reads them (reasons redacted for non-admins), only an admin acknowledges with a
reason and withdraws it. Imports no other route module."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .. import auth, db, docs, knx_chain, knx_explain, knx_graph, pipeline
from ..deps import current_user, require_admin
from .. import knx_findings
from ..knx_notes import NOTE_MAX, REASON_MAX, clean_note

# Node types an admin may annotate: boxes and entities, never single KOs (they fold into their channel).
NOTE_TYPES = frozenset({"logic", "channel", "device", "room", "ga", "ha_entity", "automation", "script", "scene",
                        "dashboard"})

router = APIRouter()


@router.get("/api/knx/graph")
async def get_knx_graph(detail: Literal["channel", "ko"] = "channel", version: str | None = None,
                        _: dict = Depends(current_user)) -> dict:
    record = db.get_graph(version)
    if record is None:
        if version:
            raise HTTPException(404, "Unbekannte Version.")
        return {"available": False, "nodes": [], "edges": []}
    graph = knx_graph.apply_notes(record["graph"], db.list_knx_notes())
    if detail == "channel":
        graph = knx_graph.collapse_channels(graph)
    return {"available": True, "versionId": record["id"], "createdAt": record["createdAt"],
            "meta": record["meta"], "detail": detail, "nodes": graph["nodes"], "edges": graph["edges"]}


@router.get("/api/knx/chain")
async def get_knx_chain(query: str = Query("", max_length=200), nodeId: str = Query("", max_length=200),
                        depth: str | None = Query(None, max_length=10), _: dict = Depends(current_user)) -> dict:
    """Chain around one object for the picture (#277): same entry point (`knx_explain.resolve`) and depth as the
    assistant, computed from the newest stored graph in channel view with redacted notes. Several hits give a
    candidate list instead of a guess. Always the newest version; reads only, no tool for the model."""
    if not query.strip() and not nodeId:
        raise HTTPException(422, "Es fehlt query oder nodeId.")
    record = db.get_graph()
    if record is None:
        return {"available": False}
    graph = knx_graph.collapse_channels(knx_graph.apply_notes(record["graph"], db.list_knx_notes()))
    if nodeId and nodeId not in {n["id"] for n in graph["nodes"]}:
        raise HTTPException(404, "Diesen Knoten gibt es im aktuellen Verknüpfungsgraphen nicht.")
    hit = knx_explain.resolve(graph, query, nodeId)
    if "error" in hit:
        return {"available": True, "found": False, "query": query}
    if "candidates" in hit:
        return {"available": True, "found": True, "candidates": hit["candidates"], "total": hit["total"],
                "note": hit["note"]}
    return {"available": True, "found": True, "versionId": record["id"], "createdAt": record["createdAt"],
            **knx_chain.chain(graph, hit["node"], depth)}


@router.get("/api/knx/graph/versions")
async def list_knx_graph_versions(_: dict = Depends(current_user)) -> list[dict]:
    return db.list_graph_versions()


class NoteBody(BaseModel):
    nodeId: str = Field(min_length=1, max_length=200)
    note: str = Field(max_length=5000)  # raw input; the limit of NOTE_MAX counts after cleaning


@router.get("/api/knx/notes")
async def list_knx_notes(user: dict = Depends(current_user)) -> dict:
    """{nodeId: {note, orphaned}}; `orphaned` = the node is not in the newest graph (ETS changed address/channel).
    Only an admin gets the stored text (editing a redacted one would overwrite the original); everyone else gets
    the same redacted form as in the graph."""
    is_admin = user.get("role") == auth.ROLE_ADMIN
    record = db.get_graph()
    present = {n["id"] for n in (record["graph"].get("nodes") or [])} if record else set()
    return {node_id: {"note": note if is_admin else knx_graph.redact_note(note), "orphaned": node_id not in present}
            for node_id, note in db.list_knx_notes().items()}


@router.put("/api/knx/notes")
async def put_knx_note(body: NoteBody, _: dict = Depends(require_admin)) -> dict:
    """Saves (or, with empty text, deletes) the manual note of a node of the newest graph. An existing note of an
    orphaned node can still be deleted. Does not regenerate the chapter: that happens on refresh or the next scan."""
    text = clean_note(body.note)
    if len(text) > NOTE_MAX:
        raise HTTPException(422, f"Die Notiz darf höchstens {NOTE_MAX} Zeichen lang sein.")
    if not (text == "" and body.nodeId in db.list_knx_notes()):
        record = db.get_graph()
        node = next((n for n in (record["graph"].get("nodes") or []) if n["id"] == body.nodeId), None) if record else None
        if node is None or node["type"] not in NOTE_TYPES:
            raise HTTPException(404, "Diesen Knoten gibt es im aktuellen Verknüpfungsgraphen nicht.")
    db.set_knx_note(body.nodeId, text)
    return {"nodeId": body.nodeId, "note": text}


@router.post("/api/knx/refresh")
async def refresh_knx(_: dict = Depends(require_admin)) -> dict:
    """Rebuilds the graph now (after an ETS upload), without a network scan. A new graph version only on changed
    content (`changed`). As soon as a stored graph exists the chapter "KNX & Verknüpfungen" is rewritten, also when
    nothing changed or Home Assistant is not reachable: a manual note is not part of the graph hash, this is how it
    reaches the chapter. No LLM; a new documentation version only if the text differs. 200 with `available: false` /
    `warnings` when Home Assistant is not reachable or has no project."""
    if db.running_scan() or docs.is_generating():
        raise HTTPException(409, "Es läuft gerade ein Scan oder die Dokumentation wird erzeugt. Bitte danach erneut versuchen.")
    result = await pipeline.read_knx_graph(lambda _line: None)
    if db.get_graph() is not None:
        await docs.generate(db.get_settings(), use_llm=False, only_slug="knx-verknuepfungen")
    return {"changed": result["changed"], "available": result["available"], "warnings": result["warnings"]}


class AckBody(BaseModel):
    key: str = Field(min_length=1, max_length=300)
    reason: str = Field(max_length=5000)  # raw input; 1..REASON_MAX counts after cleaning


@router.get("/api/knx/findings")
async def list_knx_findings(status: Literal["open", "acknowledged", "all"] = "open",
                            kind: Literal[knx_findings.KINDS] | None = None,  # type: ignore[valid-type]
                            user: dict = Depends(current_user)) -> dict:
    """Findings of the newest graph version with their state. `counts` ignore `kind` (the filter chips need them)."""
    record = db.get_graph()
    if record is None:
        return {"available": False, "counts": {"open": 0, "acknowledged": 0, "byKind": {}}, "items": []}
    is_admin = user.get("role") == auth.ROLE_ADMIN
    merged = knx_findings.merge(record["findings"], db.list_finding_acks())
    counts = knx_findings.counts(merged)
    items = [i for i in merged if (status == "all" or i["state"] == status) and (kind is None or i["kind"] == kind)]
    if not is_admin:
        items = [{**i, "ack": {**i["ack"], "reason": knx_graph.redact_note(i["ack"]["reason"])}} if i["ack"] else i
                 for i in items]
    return {"available": True, "versionId": record["id"], "counts": counts, "items": items}


@router.put("/api/knx/findings/ack")
async def ack_knx_finding(body: AckBody, user: dict = Depends(require_admin)) -> dict:
    """Acknowledges a finding of the newest graph with a reason (1..REASON_MAX characters); overwrites an earlier one."""
    reason = clean_note(body.reason)
    if not reason or len(reason) > REASON_MAX:
        raise HTTPException(422, f"Die Begründung muss 1 bis {REASON_MAX} Zeichen lang sein.")
    record = db.get_graph()
    item = next((f for f in record["findings"] if f["key"] == body.key), None) if record else None
    if item is None:
        raise HTTPException(404, "Diese Auffälligkeit gibt es im aktuellen Verknüpfungsgraphen nicht.")
    db.set_finding_ack(item["key"], item["kind"], item["subject"], item["fingerprint"], reason,
                       str(user.get("username") or ""))
    return {"key": item["key"], "reason": reason}


@router.delete("/api/knx/findings/ack")
async def unack_knx_finding(key: str, _: dict = Depends(require_admin)) -> dict:
    """Withdraws an acknowledgement (also one whose finding is gone)."""
    if not db.delete_finding_ack(key):
        raise HTTPException(404, "Diese Auffälligkeit ist nicht quittiert.")
    return {"key": key}
