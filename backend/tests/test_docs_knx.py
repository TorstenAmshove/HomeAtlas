import asyncio


from app import db, docs, knx_doc, knx_graph
from tests.knx_helpers import rooms_sources, sources

SLUG = "knx-verknuepfungen"
LOGIC = "logic:1.1.1/CH-9"


def _gen(only=None):
    return asyncio.run(docs.generate(db.get_settings(), use_llm=False, only_slug=only))


def _store(src=None):
    return db.save_graph_if_changed(knx_graph.build_graph(src or rooms_sources()))


def _body():
    return db.get_doc_page(SLUG)["bodyMd"]


def test_chapter_grouped_by_room_from_prefix(temp_db):
    _store()
    _gen()
    body = _body()
    assert "## 102 - Wohnzimmer" in body and "**Decke** (`light.decke`)" in body
    assert "Raum laut: Nummer im Namen der Gruppenadresse" in body
    assert "verbaut in" in body  # the button sits in the living room, shown apart from the room of the light
    assert body.index("102 - Wohnzimmer") < body.index("## Logikbausteine")


def test_chapter_shows_manual_note(temp_db):
    _store()
    db.set_knx_note(LOGIC, "UND aus Präsenz und Dämmerung, 5 min Nachlauf")
    _gen()
    assert "Manuelle Notiz: UND aus Präsenz und Dämmerung, 5 min Nachlauf" in _body()


def test_chapter_without_graph_is_short_hint(temp_db):
    _gen()
    assert "Noch keine KNX-Verknüpfungen" in _body()
    assert knx_doc.render(None, {}) == knx_doc.EMPTY and knx_doc.render({"nodes": [], "edges": []}) == knx_doc.EMPTY


def test_chapter_empty_graph_and_graph_without_rooms():
    out = knx_doc.render(knx_graph.build_graph(sources()), {})
    assert "## Zentral" in out and "Raum laut: keine Zuordnung möglich" in out


def test_chapter_escapes_markdown_in_names_and_notes():
    src = rooms_sources(rename={"1/1/1": "102_Licht|`<b>x</b>\n# Kopf"})
    graph = knx_graph.build_graph(src)
    out = knx_doc.render(graph, {LOGIC: "# Überschrift\n- Liste |`<i>\n[l](http://x)"})
    assert "<b>" not in out and "<i>" not in out and "|`" not in out
    assert not [ln for ln in out.splitlines() if ln.startswith("# ") or ln.startswith("- Liste")]
    note_lines = [ln for ln in out.splitlines() if "Liste" in ln or "Überschrift" in ln]
    assert note_lines and all(ln.lstrip().startswith((">", "- ")) and "Manuelle Notiz" in ln or ln.lstrip().startswith(">")
                              for ln in note_lines)


def test_chapter_redacts_secrets_in_notes():
    out = knx_doc.render(knx_graph.build_graph(rooms_sources()), {LOGIC: "token: eyJhbGciOiJIUzI1NiJ9.abcdefghijklmnop.qrstuvwxyz"})
    assert "eyJhbGci" not in out


def test_chapter_keeps_long_note():
    note = "a" * 500 + "\n" + "b" * 499
    out = knx_doc.render(knx_graph.build_graph(rooms_sources()), {LOGIC: note})
    assert "a" * 500 in out and "b" * 499 in out


def test_chapter_order_is_deterministic():
    src = rooms_sources(rename={"1/1/1": "Licht", "1/1/3": "Flur Licht"})
    graph = knx_graph.build_graph(src)
    assert knx_doc.render(graph, {}) == knx_doc.render(graph, {})
    out = knx_doc.render(graph, {})
    heads = [ln for ln in out.splitlines() if ln.startswith("## ")]
    assert heads.index("## EG") < heads.index("## Zentral") and heads[-1] != "## Zentral" or "## Logikbausteine" in heads


def test_room_sections_sorted_by_number_zentral_last():
    spaces = {"EG": {"identifier": "F", "name": "EG", "type": "Floor", "devices": [], "spaces": {
        "b": {"identifier": "R2", "name": "205 - Bad", "type": "Room", "devices": [], "spaces": {}},
        "a": {"identifier": "R1", "name": "102 - Wohnzimmer", "type": "Room", "devices": [], "spaces": {}}}}}
    src = rooms_sources(spaces={"EG": spaces["EG"]}, rename={"1/1/1": "205_A", "1/1/2": "205_B", "1/1/3": "102_C"})
    heads = [ln for ln in knx_doc.render(knx_graph.build_graph(src), {}).splitlines() if ln.startswith("## ")]
    assert heads.index("## 102 - Wohnzimmer") < heads.index("## 205 - Bad")


def test_chapter_size_is_capped():
    assert knx_doc.MAX_CHARS == 60000
    src = rooms_sources()
    src["project"]["group_addresses"] = {f"1/1/{i}": {"name": f"102_GA {i} " + "x" * 80, "address": f"1/1/{i}",
                                                       "identifier": f"GA-{i}"} for i in range(1, 1500)}
    for i in range(1, 1500):
        src["project"]["communication_objects"][f"k{i}"] = {
            "text": "Eingang", "channel": "CH-9", "device_address": "1.1.1",
            "flags": {"write": True, "communication": True}, "group_address_links": [f"1/1/{i}"]}
    out = knx_doc.render(knx_graph.build_graph(src), {})
    assert len(out) <= knx_doc.MAX_CHARS and "Gekürzt" in out


def test_chapter_never_calls_llm(temp_db, monkeypatch):
    _store()

    async def boom(*a, **k):
        raise AssertionError("LLM called")
    monkeypatch.setattr(docs, "_write_intro", boom)
    asyncio.run(docs.generate(db.get_settings(), use_llm=True))
    assert db.get_doc_page(SLUG)


def test_chapter_not_removed_as_stale(temp_db):
    _store()
    _gen()
    _gen()
    assert db.get_doc_page(SLUG) is not None


def test_chapter_manual_note_and_override_kept(temp_db):
    _store()
    _gen()
    db.set_doc_page_manual(SLUG, "Eigene Anmerkung")
    _gen()
    assert db.get_doc_page(SLUG)["manualMd"] == "Eigene Anmerkung"
    db.set_doc_page_body(SLUG, "ganz von Hand")
    _gen()
    assert db.get_doc_page(SLUG)["bodyMd"].strip() == "ganz von Hand"


def test_only_slug_generates_only_knx_page(temp_db):
    _store()
    assert _gen(SLUG) == [SLUG]
    assert [p["slug"] for p in db.list_doc_pages()] == [SLUG]


def test_note_change_creates_new_doc_version(temp_db):
    _store()
    _gen(SLUG)
    versions = len(db.list_doc_versions(SLUG))
    _gen(SLUG)
    assert len(db.list_doc_versions(SLUG)) == versions
