import copy
import sqlite3

import pytest

from app import db, knx_findings, knx_graph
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


# --- manual notes (#275, ADR-0030) ---------------------------------------------------------------

def _g(modified="2026-11-01T10:00:00Z"):
    from app import knx_graph
    from tests.knx_helpers import sources
    src = sources()
    src["base"]["project_info"]["last_modified"] = modified
    return knx_graph.build_graph(src)


def test_note_survives_new_graph_version(temp_db):
    db.save_graph_if_changed(_g())
    db.set_knx_note("logic:1.1.1/CH-9", "UND aus Präsenz und Dämmerung")
    assert db.save_graph_if_changed(_g("2026-12-01T10:00:00Z"))["changed"]
    assert db.list_knx_notes() == {"logic:1.1.1/CH-9": "UND aus Präsenz und Dämmerung"}


def test_blank_note_deletes(temp_db):
    db.set_knx_note("x", "a")
    db.set_knx_note("x", " \n\t ")
    assert db.list_knx_notes() == {}


def test_note_limits_and_control_chars(temp_db):
    assert db.set_knx_note("x", "ä😀" * 500) == "ä😀" * 500
    with pytest.raises(ValueError):
        db.set_knx_note("x", "a" * 1001)
    assert db.set_knx_note("x", "a\r\nb\x00c​d‮\x07") == "a\nbcd"
    assert db.set_knx_note("x", " " + "a" * 1000 + " ") == "a" * 1000  # counted after cleaning


def test_note_tab_becomes_space(temp_db):
    assert db.set_knx_note("x", "a\tb\nc") == "a b\nc"


def test_note_does_not_change_graph_hash(temp_db):
    db.save_graph_if_changed(_g())
    db.set_knx_note("logic:1.1.1/CH-9", "n")
    assert db.save_graph_if_changed(_g())["changed"] is False


def test_table_created_on_existing_db(temp_db):
    with db._conn() as conn:
        conn.execute("DROP TABLE knxNotes")
    db.init_db()
    db.set_knx_note("x", "a")
    assert db.list_knx_notes() == {"x": "a"}


def test_orphan_note_reattaches_when_node_returns(temp_db):
    db.set_knx_note("logic:1.1.1/CH-9", "n")  # no graph yet: orphan
    db.save_graph_if_changed(_g())
    from app import knx_graph
    out = knx_graph.apply_notes(db.get_graph()["graph"], db.list_knx_notes())
    assert next(n for n in out["nodes"] if n["id"] == "logic:1.1.1/CH-9")["attrs"]["note"] == "n"


# --- findings (#276) ---------------------------------------------------------------------------------

def test_findings_stored_with_version(temp_db):
    graph = _graph()
    db.save_graph_if_changed(graph)
    assert db.get_graph()["findings"] == knx_findings.compute(graph)
    with db._conn() as conn:
        assert conn.execute("SELECT findingsJson FROM knxGraphVersions").fetchone()[0] is not None


def test_rule_change_new_version(temp_db):
    graph = _graph()
    assert db.save_graph_if_changed(graph, "", [])["changed"]
    assert db.save_graph_if_changed(graph, "", [])["changed"] is False
    assert db.save_graph_if_changed(graph, "", [{"key": "x"}])["changed"]


def test_same_graph_same_findings_no_new_version(temp_db):
    db.save_graph_if_changed(_graph())
    assert db.save_graph_if_changed(_graph())["changed"] is False


def test_column_added_to_existing_db(temp_db):
    with db._conn() as conn:
        conn.execute("ALTER TABLE knxGraphVersions DROP COLUMN findingsJson")
    db.init_db()
    with db._conn() as conn:
        assert "findingsJson" in {r["name"] for r in conn.execute("PRAGMA table_info(knxGraphVersions)")}


def test_null_findings_computed_on_read(temp_db):
    graph = _graph()
    db.save_graph_if_changed(graph)
    with db._conn() as conn:
        conn.execute("UPDATE knxGraphVersions SET findingsJson = NULL")
    assert db.get_graph()["findings"] == knx_findings.compute(graph)


def test_ack_roundtrip_survives_retention(temp_db, monkeypatch):
    db.set_finding_ack("ga_ohne_ko|ga:1/1/1", "ga_ohne_ko", "ga:1/1/1", "abc", "  gewollt \n", "admin")
    monkeypatch.setattr("app.db.knx._KNX_VERSION_KEEP", 1)
    for stamp in ("2026-12-01T10:00:00Z", "2026-12-01T11:00:00Z"):
        src = sources()
        src["base"]["project_info"]["last_modified"] = stamp
        db.save_graph_if_changed(knx_graph.build_graph(src))
    ack = db.list_finding_acks()["ga_ohne_ko|ga:1/1/1"]
    assert ack["reason"] == "gewollt" and ack["fingerprint"] == "abc" and ack["ackedBy"] == "admin"
    assert db.delete_finding_ack("ga_ohne_ko|ga:1/1/1") and not db.delete_finding_ack("ga_ohne_ko|ga:1/1/1")
    with pytest.raises(ValueError):
        db.set_finding_ack("k", "k", "s", "f", "   ", "a")
    with pytest.raises(ValueError):
        db.set_finding_ack("k", "k", "s", "f", "x" * 501, "a")
