import copy
import sqlite3

from app import db, knx_graph
from tests.knx_helpers import sources


def _graph(src=None):
    return knx_graph.build_graph(src or sources())


def test_same_content_no_new_version(temp_db):
    first = db.save_graph_if_changed(_graph())
    second = db.save_graph_if_changed(_graph())
    assert first["changed"] and not second["changed"] and second["id"] == first["id"]
    assert len(db.list_graph_versions()) == 1


def test_changed_automation_new_version(temp_db):
    db.save_graph_if_changed(_graph())
    src = sources()
    src["automations"][0]["config"]["triggers"] = [{"entity_id": "light.other"}]
    assert db.save_graph_if_changed(_graph(src))["changed"]
    versions = db.list_graph_versions()
    assert len(versions) == 2 and versions[0]["nodeCount"] >= 1
    assert db.get_graph(versions[1]["id"])["graph"]["nodes"]  # older version stays retrievable


def test_new_ets_meta_new_version(temp_db):
    db.save_graph_if_changed(_graph())
    src = sources()
    src["base"]["project_info"]["last_modified"] = "2026-12-01T10:00:00Z"
    assert db.save_graph_if_changed(_graph(src))["changed"]
    assert db.get_graph()["meta"]["projectLastModified"] == "2026-12-01T10:00:00Z"


def test_input_order_irrelevant(temp_db):
    graph = _graph()
    db.save_graph_if_changed(graph)
    shuffled = copy.deepcopy(graph)
    shuffled["nodes"].reverse()
    shuffled["edges"].reverse()
    assert not db.save_graph_if_changed(shuffled)["changed"]


def test_retention_20_keeps_current(temp_db):
    for i in range(25):
        graph = _graph()
        graph["meta"]["projectLastModified"] = f"v{i}"
        db.save_graph_if_changed(graph)
    versions = db.list_graph_versions()
    assert len(versions) == 20
    assert db.get_graph()["id"] == versions[0]["id"] and db.get_graph()["meta"]["projectLastModified"] == "v24"


def test_empty_db_and_unknown_version(temp_db):
    assert db.get_graph() is None and db.get_graph("nope") is None and db.list_graph_versions() == []


def test_existing_db_gets_table(tmp_path, monkeypatch):
    path = str(tmp_path / "old.db")
    sqlite3.connect(path).execute("CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT)").connection.commit()
    monkeypatch.setattr(db, "DB_PATH", path)
    db.init_db()
    assert db.save_graph_if_changed(_graph())["changed"]
