"""Synthetic KNX/HA sources for tests (built from the documented structure, no real instance data)."""
import copy
import json
from pathlib import Path

_FIXTURE = Path(__file__).parent / "fixtures" / "knx" / "project.json"


def project() -> dict:
    return json.loads(_FIXTURE.read_text(encoding="utf-8"))


def sources() -> dict:
    return copy.deepcopy({
        "base": {"project_info": {"last_modified": "2026-11-01T10:00:00Z"}, "xknxproject_version": "3.10.0"},
        "project": project(),
        "entitiesByGroup": {"1/1/1": [{"platform": "knx", "unique_id": "u-light", "ui": False}],
                            "1/1/2": [{"platform": "knx", "unique_id": "u-light", "ui": False}]},
        "entityRegistry": [{"entity_id": "light.decke", "platform": "knx", "unique_id": "u-light", "name": "Decke"}],
        "entityConfigs": {}, "dashboards": {}, "names": {"light.decke": "Decke"}, "members": {},
        "automations": [
            {"entityId": "automation.trig", "name": "Auslöser", "enabled": True, "mode": "single",
             "config": {"triggers": [{"trigger": "state", "entity_id": "light.decke"}],
                        "actions": [{"action": "notify.x", "data": {"message": "secret-text"}}]}},
            {"entityId": "automation.cond", "name": "Bedingung", "enabled": True,
             "config": {"triggers": [{"trigger": "time", "at": "10:00"}],
                        "conditions": [{"condition": "state", "entity_id": "light.decke", "state": "on"}],
                        "actions": []}},
            {"entityId": "automation.act", "name": "Aktion", "enabled": False,
             "config": {"triggers": [], "actions": [{"action": "light.turn_on", "target": {"entity_id": ["light.decke"]}}]}},
        ],
        "scripts": [], "scenes": [],
    })


GROUP_RANGES = {"1": {"name": "Licht", "address_start": 2048, "address_end": 4095, "comment": "", "group_addresses": [],
                      "group_ranges": {"1/1": {"name": "EG", "address_start": 2304, "address_end": 2559, "comment": "",
                                               "group_addresses": ["1/1/1", "1/1/2"], "group_ranges": {}}}}}


def space(identifier, name, kind="Room", devices=(), spaces=None):
    return {"identifier": identifier, "name": name, "type": kind, "devices": list(devices), "spaces": spaces or {}}


def rooms_sources(*, rename=None, spaces=None, functions=None, style="ThreeLevel", ranges=True) -> dict:
    """The base sources with ETS rooms: `102 - Wohnzimmer` (button BE1), distribution board `Schaltschrank` (the
    actuator 1.1.2 that switches the ceiling light), GA names renamed with `NNN_` prefixes."""
    src = sources()
    project = src["project"]
    names = {"1/1/1": "102_Licht_Decke_Schalten", "1/1/2": "102_Licht_Decke_Status", "1/1/3": "Licht Flur",
             "1/1/9": "Zweite GA", **(rename or {})}
    for address, name in names.items():
        project["group_addresses"][address]["name"] = name
    project["locations"] = {"Haus": space("B-1", "Haus", "Building", spaces=spaces or {
        "EG": space("F-1", "EG", "Floor", spaces={
            "102 - Wohnzimmer": space("R-102", "102 - Wohnzimmer", devices=["1.1.1"]),
            "Schaltschrank": space("D-1", "Schaltschrank", "DistributionBoard", devices=["1.1.2"])})})}
    if functions is not None:
        project["functions"] = functions
    if ranges:
        project["group_ranges"] = GROUP_RANGES
    if style:
        project["info"]["group_address_style"] = style
    return src
