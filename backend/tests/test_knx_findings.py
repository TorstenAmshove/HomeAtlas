"""Graph findings (#276, ADR-0033) on small hand-built KO-exact graphs."""
from app import knx_findings as kf


def ga(addr, label=None, **attrs):
    return {"id": f"ga:{addr}", "type": "ga", "label": label or addr, "attrs": {"address": addr, **attrs}}


def ko(n, text="", fn="", **attrs):
    return {"id": f"ko:{n}", "type": "ko", "label": text, "attrs": {"text": text, "functionText": fn, **attrs}}


def ent(eid, **attrs):
    return {"id": f"ent:{eid}", "type": "ha_entity", "label": eid, "attrs": {"entityId": eid, **attrs}}


def room(rid, label, kind="room"):
    return {"id": f"room:{rid}", "type": "room", "label": label, "attrs": {"kind": kind}}


def E(src, dst, type_, **attrs):
    return {"src": src, "dst": dst, "type": type_, "attrs": attrs}


def contained(*kos):
    """Each KO in its own channel `ch:1.1.<n>/CH-1`."""
    nodes = [{"id": f"ch:1.1.{n}/CH-1", "type": "channel", "label": f"Kanal {n}", "attrs": {}} for n in kos]
    return nodes, [E(f"ch:1.1.{n}/CH-1", f"ko:{n}", "contains") for n in kos]


def graph(nodes, edges, meta=None):
    return {"meta": meta or {}, "nodes": nodes, "edges": edges}


def kinds(g):
    return [f["kind"] for f in kf.compute(g)]


def status_graph(third=False, derived=False):
    ids = [1, 2, 3] if third else [1, 2]
    nodes, edges = contained(*ids)
    nodes += [ga("1/0/1", "Licht_Status"), *[ko(n) for n in ids]]
    edges += [E(f"ko:{n}", "ga:1/0/1", "sends", **({"derived": True} if derived and n == 3 else {})) for n in ids]
    return graph(nodes, edges)


def test_multiple_sure_senders_on_status_ga():
    found = kf.compute(status_graph())
    assert [f["kind"] for f in found] == ["mehrere_sender_status"] and found[0]["key"] == "mehrere_sender_status|ga:1/0/1"


def test_status_by_name_without_binding():
    g = status_graph()
    g["nodes"][2]["label"] = "Licht"  # GA name no longer says status ...
    assert kinds(g) == []
    g["nodes"][3]["attrs"]["functionText"] = "Rückmeldung"  # ... but a sender KO does
    assert kinds(g) == ["mehrere_sender_status"]


def test_status_by_real_ui_role():
    g = status_graph()
    g["nodes"][2]["label"] = "Licht"
    g["nodes"].append(ent("light.a"))
    g["edges"].append(E("ga:1/0/1", "ent:light.a", "binds", role="state"))
    assert "mehrere_sender_status" in kinds(g)
    g["edges"][-1]["attrs"]["derived"] = True  # a role guessed from flags is not a status GA
    assert "mehrere_sender_status" not in kinds(g)


def test_derived_sender_only_in_detail():
    g = status_graph(third=True, derived=True)
    found = kf.compute(g)
    assert "2 sichere Sender" in found[0]["detail"] and "kann senden" in found[0]["detail"]
    assert found[0]["fingerprint"] == kf.compute(status_graph())[0]["fingerprint"]


def test_write_transmit_ko_alone_triggers_nothing():
    nodes, edges = contained(1)
    nodes += [ga("1/0/2", "Licht_Status"), ko(1), ent("light.a", area="Küche")]
    edges += [E("ko:1", "ga:1/0/2", "sends", derived=True), E("ga:1/0/2", "ko:1", "receives"),
              E("ga:1/0/2", "ent:light.a", "binds", role="switch", derived=True)]
    assert kinds(graph(nodes, edges)) == ["sender_unklar"]


def test_only_derived_senders_is_sender_unklar():
    nodes, edges = contained(1, 2)
    nodes += [ga("1/0/3"), ko(1), ko(2), ent("light.a")]
    edges += [E("ko:1", "ga:1/0/3", "sends", derived=True), E("ga:1/0/3", "ko:2", "receives"),
              E("ga:1/0/3", "ent:light.a", "binds", role="switch")]
    found = kf.compute(graph(nodes, edges))
    assert [f["kind"] for f in found] == ["sender_unklar"] and found[0]["severity"] == "info"


def test_ga_without_ko():
    g = graph([ga("1/0/1", koCount=0), ga("1/0/2", koCount=2)], [])
    found = kf.compute(g)
    assert [(f["kind"], f["subject"]) for f in found] == [("ga_ohne_ko", "ga:1/0/1")]


def test_old_graph_without_ko_count_skips():
    assert kinds(graph([ga("1/0/1"), ga("1/0/2")], [])) == []


def test_ha_binding_roles_each():
    nodes = [ga("1/0/1"), ga("1/0/2"), ga("1/0/3"), ga("1/0/4"), ko(1), ko(2), ent("light.a"), ent("light.b"),
             ent("light.c"), ent("light.d")]
    edges = [E("ga:1/0/1", "ent:light.a", "binds", role="switch"),   # no receiver
             E("ga:1/0/2", "ent:light.b", "binds", role="state"),    # no sender
             E("ga:1/0/3", "ent:light.c", "binds", role="unknown", derived=True),
             E("ga:1/0/4", "ent:light.d", "binds", role="state"), E("ko:1", "ga:1/0/4", "sends", derived=True)]
    found = kf.compute(graph(nodes, edges))
    assert sorted(f["subject"] for f in found if f["kind"] == "ha_ohne_gegenstelle") == ["ga:1/0/1", "ga:1/0/2", "ga:1/0/3"]


def test_switch_ga_without_sender_needs_ha_switch_bind():
    nodes, edges = contained(1)
    nodes += [ga("1/0/1"), ga("1/0/2"), ko(1), ent("light.a")]
    edges += [E("ga:1/0/1", "ko:1", "receives"), E("ga:1/0/2", "ko:1", "receives"),
              E("ga:1/0/1", "ent:light.a", "binds", role="switch")]
    found = kf.compute(graph(nodes, edges))
    assert [(f["kind"], f["subject"], f["severity"]) for f in found] == [("schalt_ga_ohne_sender", "ga:1/0/1", "hinweis")]


def test_rule3_suppresses_4_and_5():
    nodes, edges = contained(1)
    nodes += [ga("1/0/1"), ko(1), ent("light.a"), ent("light.b")]
    edges += [E("ga:1/0/1", "ko:1", "receives"), E("ga:1/0/1", "ent:light.a", "binds", role="switch"),
              E("ga:1/0/1", "ent:light.b", "binds", role="unknown")]
    assert kinds(graph(nodes, edges)) == ["ha_ohne_gegenstelle"]


def room_graph(area="Küche", ga_label="102_Licht", rooms=True):
    nodes = [ga("1/0/1", ga_label), ent("light.a", area=area, areaId="kueche")]
    if rooms:
        nodes.append(room("R-102", "102 - Wohnzimmer"))
    return graph(nodes, [E("ga:1/0/1", "ent:light.a", "binds", role="switch")])


def test_room_mismatch_only_ets_sources():
    assert "raum_abweichung" in kinds(room_graph())
    assert "raum_abweichung" not in kinds(room_graph(ga_label="Licht"))  # no prefix: HA area is the source itself
    assert "raum_abweichung" not in kinds(room_graph(area=""))


def test_room_mismatch_casefold_and_number_stripped():
    assert "raum_abweichung" not in kinds(room_graph(area="wohnzimmer"))
    found = [f for f in kf.compute(room_graph(area="Küche")) if f["kind"] == "raum_abweichung"]
    assert found[0]["severity"] == "warnung" and "area:kueche" not in found[0]["detail"]


def test_room_mismatch_one_finding_per_pair_of_room_and_area():
    # two lights, each with a switch and a status GA, all in the ETS room 102 but in the HA area "Küche"
    g = room_graph()
    g["nodes"] += [ga("1/0/2", "102_Licht_Status"), ga("1/0/3", "102_Spot"), ent("light.b", area="Küche", areaId="kueche")]
    g["edges"] += [E("ga:1/0/2", "ent:light.a", "binds", role="state"), E("ga:1/0/3", "ent:light.b", "binds", role="switch")]
    found = [f for f in kf.compute(g) if f["kind"] == "raum_abweichung"]
    assert len(found) == 1
    assert found[0]["key"] == "raum_abweichung|room:R-102|area:kueche"
    assert {"ga:1/0/1", "ga:1/0/2", "ga:1/0/3", "ent:light.a", "ent:light.b"} <= set(found[0]["nodes"])
    assert "2 Entität(en) an 3 Gruppenadresse(n)" in found[0]["detail"]
    # a further light in the same pair keeps the fingerprint: an acknowledgement does not revive
    g["nodes"].append(ent("light.c", area="Küche", areaId="kueche"))
    g["edges"].append(E("ga:1/0/3", "ent:light.c", "binds", role="switch"))
    again = [f for f in kf.compute(g) if f["kind"] == "raum_abweichung"]
    assert again[0]["fingerprint"] == found[0]["fingerprint"]
    # a second HA area for the same room is a pair of its own
    g["nodes"].append(ent("light.d", area="Bad", areaId="bad"))
    g["edges"].append(E("ga:1/0/1", "ent:light.d", "binds", role="switch"))
    assert sorted(f["subject"] for f in kf.compute(g) if f["kind"] == "raum_abweichung") == [
        "room:R-102|area:bad", "room:R-102|area:kueche"]


def test_prefix_without_room():
    g = room_graph(ga_label="004_Licht", area="Küche")
    g["nodes"].append(ga("1/0/2", "004_Taster"))
    found = [f for f in kf.compute(g) if f["kind"] == "praefix_ohne_raum"]
    assert [f["subject"] for f in found] == ["prefix:004"] and "004_Licht" in found[0]["detail"]


def test_prefix_with_two_rooms_is_ok():
    g = room_graph(ga_label="102_Licht", area="Wohnzimmer")
    g["nodes"].append(room("R-102b", "102 - Anderer"))
    assert "praefix_ohne_raum" not in kinds(g)


def test_no_rooms_no_prefix_findings():
    assert "praefix_ohne_raum" not in kinds(room_graph(ga_label="004_Licht", rooms=False))


def test_new_ga_same_prefix_keeps_fingerprint():
    g = room_graph(ga_label="004_Licht")
    before = [f for f in kf.compute(g) if f["kind"] == "praefix_ohne_raum"][0]["fingerprint"]
    g["nodes"].append(ga("1/0/9", "004_Neu"))
    assert [f for f in kf.compute(g) if f["kind"] == "praefix_ohne_raum"][0]["fingerprint"] == before


def test_fingerprint_ignores_labels():
    a, b = status_graph(), status_graph()
    b["nodes"][2]["label"] = "Licht Status (neu benannt)"
    b["nodes"][0]["label"] = "Anderer Kanalname ?"
    assert kf.compute(a)[0]["fingerprint"] == kf.compute(b)[0]["fingerprint"]


def test_ack_hides_then_revives_on_third_sender():
    first = kf.compute(status_graph())
    acks = {first[0]["key"]: {"fingerprint": first[0]["fingerprint"], "reason": "Taster + Melder", "ackedBy": "a", "ackedAt": "t"}}
    merged = kf.merge(first, acks)
    assert merged[0]["state"] == "acknowledged" and merged[0]["ack"]["reason"] == "Taster + Melder"
    again = kf.merge(kf.compute(status_graph(third=True)), acks)
    assert again[0]["state"] == "open" and again[0]["revived"] and again[0]["ack"]["reason"] == "Taster + Melder"


def test_ack_revives_on_other_entity():
    def g(entities):
        nodes = [ga("1/0/1")] + [ent(e) for e in entities]
        return graph(nodes, [E("ga:1/0/1", f"ent:{e}", "binds", role="unknown") for e in entities])
    first = kf.compute(g(["light.a"]))
    acks = {first[0]["key"]: {"fingerprint": first[0]["fingerprint"], "reason": "x", "ackedBy": "a", "ackedAt": "t"}}
    assert kf.merge(first, acks)[0]["state"] == "acknowledged"
    assert kf.merge(kf.compute(g(["light.a", "light.b"])), acks)[0]["revived"] is True


def test_orphan_ack_returns_when_fingerprint_matches():
    first = kf.compute(status_graph())
    acks = {first[0]["key"]: {"fingerprint": first[0]["fingerprint"], "reason": "x", "ackedBy": "a", "ackedAt": "t"}}
    assert kf.merge([], acks) == []
    assert kf.merge(kf.compute(status_graph()), acks)[0]["state"] == "acknowledged"


def test_compute_is_deterministic_and_sorted():
    g = graph([ga("1/0/2", koCount=0), ga("1/0/1", koCount=0), ent("light.a")],
              [E("ga:1/0/2", "ent:light.a", "binds", role="unknown")])
    a = kf.compute(g)
    g["nodes"].reverse()
    assert a == kf.compute(g)
    assert [f["severity"] for f in a] == ["warnung"] * 3
    assert [f["subject"] for f in a if f["kind"] == "ga_ohne_ko"] == ["ga:1/0/1", "ga:1/0/2"]
