import asyncio


from app import db, docs, knx_doc, knx_graph
from tests.knx_helpers import rooms_sources, sources

SLUG = "knx-verknuepfungen"
FLOOR = "knx-eg"  # the fixture's floor "EG"
LOGIC = "logic:1.1.1/CH-9"


def _all(graph, notes=None):
    """Overview and every floor chapter as one text, for checks that do not care which chapter holds a line."""
    built = knx_doc.build(graph, notes or {})
    return "\n".join([built["overview"], *(p["body"] for p in built["pages"])])


def _gen(only=None):
    return asyncio.run(docs.generate(db.get_settings(), use_llm=False, only_slug=only))


def _store(src=None):
    return db.save_graph_if_changed(knx_graph.build_graph(src or rooms_sources()))


def _body():
    return db.get_doc_page(SLUG)["bodyMd"]


def test_chapter_grouped_by_room_from_prefix(temp_db):
    _store()
    _gen()
    floor = db.get_doc_page(FLOOR)
    assert floor["title"] == "KNX: EG"
    body = floor["bodyMd"]
    assert "## 102 - Wohnzimmer" in body and "**Decke** (`light.decke`)" in body
    assert "Raum laut: Nummer im Namen der Gruppenadresse" in body
    assert "verbaut in" in body  # the button sits in the living room, shown apart from the room of the light
    # the overview lists the floor chapters and holds the logic blocks; the rooms are not in it
    overview = _body()
    assert "- KNX: EG" in overview and "## Logikbausteine" in overview and "## 102 - Wohnzimmer" not in overview
    # GAs without a room go into the chapter for the middle groups / "Zentral"
    assert "## Zentral" in db.get_doc_page(knx_doc.CENTRAL_SLUG)["bodyMd"]


def test_chapter_shows_manual_note(temp_db):
    _store()
    db.set_knx_note(LOGIC, "UND aus Präsenz und Dämmerung, 5 min Nachlauf")
    _gen()
    assert "Manuelle Notiz: UND aus Präsenz und Dämmerung, 5 min Nachlauf" in _body()
    # printed once in all chapters; where the logic block sends, the entry points to the overview instead
    pages = [p["bodyMd"] for p in db.list_doc_pages() if p["slug"].startswith("knx-")]
    assert sum(b.count("UND aus Präsenz") for b in pages) == 1
    assert any("(Manuelle Notiz unter „Logikbausteine“ im Kapitel „KNX & Verknüpfungen“)" in b for b in pages)


def test_chapter_without_graph_is_short_hint(temp_db):
    _gen()
    assert "Noch keine KNX-Verknüpfungen" in _body()
    assert knx_doc.build(None, {}) == {"overview": knx_doc.EMPTY, "pages": []}
    assert knx_doc.build({"nodes": [], "edges": []}) == {"overview": knx_doc.EMPTY, "pages": []}


def test_chapter_empty_graph_and_graph_without_rooms():
    out = _all(knx_graph.build_graph(sources()), {})
    assert "## Zentral" in out and "Raum laut: keine Zuordnung möglich" in out


def test_chapter_escapes_markdown_in_names_and_notes():
    src = rooms_sources(rename={"1/1/1": "102_Licht|`<b>x</b>\n# Kopf"})
    graph = knx_graph.build_graph(src)
    out = _all(graph, {LOGIC: "# Überschrift\n- Liste |`<i>\n[l](http://x)"})
    assert "<b>" not in out and "<i>" not in out and "|`" not in out
    assert not [ln for ln in out.splitlines() if ln.startswith("# ") or ln.startswith("- Liste")]
    note_lines = [ln for ln in out.splitlines() if "Liste" in ln or "Überschrift" in ln]
    assert len(note_lines) == 2 and all(ln.lstrip().startswith(">") for ln in note_lines)
    assert "> Manuelle Notiz: \\# Überschrift" in out


def test_chapter_redacts_secrets_in_notes():
    out = _all(knx_graph.build_graph(rooms_sources()), {LOGIC: "token: eyJhbGciOiJIUzI1NiJ9.abcdefghijklmnop.qrstuvwxyz"})
    assert "eyJhbGci" not in out


def test_chapter_keeps_long_note():
    note = "a" * 500 + "\n" + "b" * 499
    out = _all(knx_graph.build_graph(rooms_sources()), {LOGIC: note})
    assert "a" * 500 in out and "b" * 499 in out


def test_long_note_on_entity_is_complete_and_printed_once():
    note = "a" * 500 + "\n" + "b" * 499
    graph = knx_graph.build_graph(rooms_sources())
    out = _all(graph, {"ent:light.decke": note})
    assert out.count("a" * 500) == 1 and out.count("b" * 499) == 1
    assert "  > Manuelle Notiz: " + "a" * 500 in out and "  > " + "b" * 499 in out


def test_code_spans_are_not_escaped():
    out = _all(knx_graph.build_graph(rooms_sources()), {})
    assert "(`light.decke`)" in out
    spans = [p for ln in out.splitlines() for p in ln.split("`")[1::2]]
    assert spans and not [p for p in spans if "\\" in p]


def test_cut_label_keeps_brackets_balanced():
    text = knx_doc._t("Eingänge (Umschalten; Status für Umschaltung; " + "x" * 200)
    assert text.endswith("…)") and text.count("(") == text.count(")")


def test_chapter_order_is_deterministic():
    src = rooms_sources(rename={"1/1/1": "Licht", "1/1/3": "Flur Licht"})
    graph = knx_graph.build_graph(src)
    assert _all(graph, {}) == _all(graph, {})
    out = _all(graph, {})
    built = knx_doc.build(graph, {})
    assert [p["slug"] for p in built["pages"]] == [knx_doc.CENTRAL_SLUG]  # no GA has a room prefix
    heads = [ln for ln in built["pages"][0]["body"].splitlines() if ln.startswith("## ")]
    assert heads == ["## EG", "## Zentral"]
    assert "## Logikbausteine" in out


def test_room_sections_sorted_by_number_zentral_last():
    spaces = {"EG": {"identifier": "F", "name": "EG", "type": "Floor", "devices": [], "spaces": {
        "b": {"identifier": "R2", "name": "205 - Bad", "type": "Room", "devices": [], "spaces": {}},
        "a": {"identifier": "R1", "name": "102 - Wohnzimmer", "type": "Room", "devices": [], "spaces": {}}}}}
    src = rooms_sources(spaces={"EG": spaces["EG"]}, rename={"1/1/1": "205_A", "1/1/2": "205_B", "1/1/3": "102_C"})
    heads = [ln for ln in _all(knx_graph.build_graph(src), {}).splitlines() if ln.startswith("## ")]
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
    pages = knx_doc.build(knx_graph.build_graph(src), {})["pages"]
    assert all(len(p["body"]) <= knx_doc.MAX_CHARS for p in pages) and any("Gekürzt" in p["body"] for p in pages)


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


def test_only_slug_generates_only_knx_pages(temp_db):
    _store()
    assert _gen(SLUG) == [SLUG, FLOOR, knx_doc.CENTRAL_SLUG]
    assert {p["slug"] for p in db.list_doc_pages()} == {SLUG, FLOOR, knx_doc.CENTRAL_SLUG}


def test_floor_chapters_sit_between_overview_and_emergency(temp_db):
    _store()
    _gen()
    order = [p["slug"] for p in db.list_doc_pages()]
    assert order.index(SLUG) < order.index(FLOOR) < order.index(knx_doc.CENTRAL_SLUG) < order.index("notfall")


def test_reset_of_a_floor_chapter_regenerates_only_it(temp_db):
    _store()
    _gen()
    db.set_doc_page_body(FLOOR, "von Hand")
    db.reset_doc_page(FLOOR)
    assert _gen(FLOOR) == [FLOOR]
    assert "## 102 - Wohnzimmer" in db.get_doc_page(FLOOR)["bodyMd"]


def test_vanished_floor_chapter_is_removed(temp_db):
    _store()
    _gen()
    spaces = {"OG": {"identifier": "F-2", "name": "OG", "type": "Floor", "devices": [], "spaces": {
        "102 - Wohnzimmer": {"identifier": "R-102", "name": "102 - Wohnzimmer", "type": "Room", "devices": ["1.1.1"],
                             "spaces": {}}}}}
    _store(rooms_sources(spaces=spaces))
    _gen(SLUG)
    slugs = {p["slug"] for p in db.list_doc_pages()}
    assert "knx-og" in slugs and FLOOR not in slugs


def test_floor_of_room_comes_from_ets_structure_not_from_the_name():
    spaces = {"Oben": {"identifier": "F-9", "name": "Oben", "type": "Floor", "devices": [], "spaces": {
        "102 - Wohnzimmer": {"identifier": "R-102", "name": "102 - Wohnzimmer", "type": "Room", "devices": [],
                             "spaces": {}}}}}
    built = knx_doc.build(knx_graph.build_graph(rooms_sources(spaces=spaces)), {})
    assert [p["title"] for p in built["pages"]] == ["KNX: Oben", knx_doc.CENTRAL_TITLE]


def test_note_change_creates_new_doc_version(temp_db):
    _store()
    _gen(SLUG)
    versions = len(db.list_doc_versions(SLUG))
    _gen(SLUG)
    assert len(db.list_doc_versions(SLUG)) == versions


def test_room_source_named_once_per_section():
    out = _all(knx_graph.build_graph(rooms_sources()), {})
    assert "## 102 - Wohnzimmer\n\n_Raum laut: Nummer im Namen der Gruppenadresse_" in out
    assert "– Raum laut:" not in out  # every entry has the section's source, none repeats it
    assert knx_doc._source_note("mittelgruppe", "praefix") == " – Raum laut: Mittelgruppe der Gruppenadresse"



def _area_sources(area_id, name):
    src = rooms_sources(rename={"1/1/1": "Licht", "1/1/2": "Licht Status"})
    src["areas"], src["deviceAreas"] = {area_id: name}, {}
    src["entityRegistry"][0]["area_id"] = area_id
    return src


def test_ha_area_without_ets_room_is_its_own_section_in_the_central_chapter():
    built = knx_doc.build(knx_graph.build_graph(_area_sources("kueche", "Küche")), {})
    central = next(p for p in built["pages"] if p["slug"] == knx_doc.CENTRAL_SLUG)["body"]
    assert "## Küche (HA)\n\n_Raum laut: Bereich der Entität in Home Assistant_" in central
    assert "**Decke** (`light.decke`)" in central.split("## Küche (HA)")[1]


def test_ha_area_with_the_name_of_an_ets_room_shares_its_section():
    built = knx_doc.build(knx_graph.build_graph(_area_sources("wz", "Wohnzimmer")), {})
    floor = next(p for p in built["pages"] if p["slug"] == FLOOR)["body"]
    assert "## 102 - Wohnzimmer" in floor and "**Decke** (`light.decke`)" in floor
    assert "Bereich der Entität in Home Assistant" in floor and "(HA)" not in floor
