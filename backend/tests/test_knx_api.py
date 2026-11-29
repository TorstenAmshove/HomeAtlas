import pytest
from fastapi.testclient import TestClient

from app import auth, db, knx_graph, main
from tests.knx_helpers import sources


@pytest.fixture()
def client(temp_db):
    main.app.dependency_overrides[main.current_user] = lambda: {"role": auth.ROLE_MEMBER, "username": "m"}
    try:
        yield TestClient(main.app)
    finally:
        main.app.dependency_overrides.clear()


def _store(src=None):
    return db.save_graph_if_changed(knx_graph.build_graph(src or sources()))["id"]


def test_member_and_admin_allowed(client):
    _store()
    assert client.get("/api/knx/graph").status_code == 200
    main.app.dependency_overrides[main.current_user] = lambda: {"role": auth.ROLE_ADMIN, "username": "a"}
    assert client.get("/api/knx/graph/versions").status_code == 200


def test_unauthenticated_rejected(temp_db):
    main.app.dependency_overrides.clear()
    c = TestClient(main.app)
    assert c.get("/api/knx/graph").status_code == 401 and c.get("/api/knx/graph/versions").status_code == 401


def test_invalid_detail_422(client):
    assert client.get("/api/knx/graph?detail=bogus").status_code == 422


def test_unknown_version_404(client):
    _store()
    assert client.get("/api/knx/graph?version=nope").status_code == 404


def test_empty_db_unavailable(client):
    resp = client.get("/api/knx/graph")
    assert resp.status_code == 200 and resp.json() == {"available": False, "nodes": [], "edges": []}
    assert client.get("/api/knx/graph/versions").json() == []


def test_detail_ko_vs_channel(client):
    version = _store()
    by_channel = client.get("/api/knx/graph").json()
    by_ko = client.get(f"/api/knx/graph?detail=ko&version={version}").json()
    assert by_channel["detail"] == "channel" and by_ko["detail"] == "ko" and by_ko["versionId"] == version
    assert not [n for n in by_channel["nodes"] if n["type"] == "ko"]
    assert [n for n in by_ko["nodes"] if n["type"] == "ko"]
    assert by_ko["meta"]["xknxprojectVersion"] == "3.10.0"
