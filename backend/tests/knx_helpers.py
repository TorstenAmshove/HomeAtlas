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
