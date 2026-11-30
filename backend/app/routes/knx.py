"""KNX links graph (ADR-0028): read-only JSON for every signed-in role.

The graph itself is built at scan time (`pipeline._read_knx_graph` -> `knx_graph.build_graph`) and
stored versioned; these routes only serve it. The JSON is the interface for the assistant tool,
the documentation chapter, the anomaly checks and the picture. The assistant reads the stored graph
through `tools.explain_links` / `knx_explain.py` (ADR-0029), not through these routes. Imports no other
route module."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException

from .. import db, knx_graph
from ..deps import current_user

router = APIRouter()


@router.get("/api/knx/graph")
async def get_knx_graph(detail: Literal["channel", "ko"] = "channel", version: str | None = None,
                        _: dict = Depends(current_user)) -> dict:
    record = db.get_graph(version)
    if record is None:
        if version:
            raise HTTPException(404, "Unbekannte Version.")
        return {"available": False, "nodes": [], "edges": []}
    graph = record["graph"]
    if detail == "channel":
        graph = knx_graph.collapse_channels(graph)
    return {"available": True, "versionId": record["id"], "createdAt": record["createdAt"],
            "meta": record["meta"], "detail": detail, "nodes": graph["nodes"], "edges": graph["edges"]}


@router.get("/api/knx/graph/versions")
async def list_knx_graph_versions(_: dict = Depends(current_user)) -> list[dict]:
    return db.list_graph_versions()
