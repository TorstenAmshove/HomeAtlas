# ADR-0028: Lesende HA-/KNX-Zugriffe und Verknüpfungsgraph beim Scan

- **Status:** Akzeptiert, ergänzt ADR-0025
- **Datum:** 2026-11-29

## Kontext
Im Haus läuft das meiste über KNX; Home Assistant (HA) hängt per KNX-IP-Schnittstelle daran. HA kennt aber nicht,
welcher Taster welche Gruppenadresse (GA) sendet und welcher Aktor sie empfängt. „Wer schaltet diese Lampe?“ ist damit
ein blinder Fleck. Die Daten liegen in HA (hochgeladenes ETS-Projekt, Entitäts-Registry, Automationen, Dashboards),
aber nur über Befehle, die die WebSocket-Allowlist aus ADR-0012 (heute Teil der Kette unter ADR-0025) nicht kennt.

## Entscheidung
ADR-0025 und seine Ergänzungen gelten weiter: exakter Typvergleich, keine Einstellung/kein Parameter/kein Werkzeug
erweitert die Liste, REST nur GET. Die WebSocket-Allowlist `_HA_WS_ALLOWED_TYPES` in `probe_auth.py` enthält zusätzlich
genau diese **rein lesenden** Befehle:
- `knx/get_knx_project`: das in HA hochgeladene, mit xknxproject geparste ETS-Projekt.
- `knx/get_base_data`: Projekt-Metadaten (`project_info.last_modified`, `xknxproject_version`).
- `knx/get_entities_by_group`: Gruppenadresse → KNX-Entitäten.
- `knx/get_entity_config`: echte Rolle (schalten/Status) einer UI-Entität.
- `knx/query_telegrams`: Telegrammverlauf. Steht nur in der Liste; in diesem ADR wird er **nicht aufgerufen**
  (kommt mit #274, Telegramme werden nie gespeichert).
- `config/entity_registry/list`: `unique_id` → `entity_id` (KNX liefert nur `platform` und `unique_id`).
- `lovelace/dashboards/list`, `lovelace/config`: Dashboards als Bedienstellen.
- `blueprint/substitute`: Prüfung gegen den HA-Quellcode (`components/blueprint/websocket_api.py`): lädt die
  Vorlage, setzt die Eingaben ein und liefert `{"substituted_config": …}` zurück; speichert nichts (das
  Gegenstück `blueprint/save` ist ein anderer Typ und bleibt gesperrt).

Per REST, nur GET: `/api/config/script/config/{id}` und `/api/config/scene/config/{id}` (analog zu den Automationen).
**Nie** erlaubt bleiben u. a. `knx/create_entity`, `knx/update_entity`, `knx/delete_entity`, `knx/project_file_remove`,
`blueprint/save`, `blueprint/delete`, `blueprint/import`, `call_service`.

**Verknüpfungsgraph.** Der Scan liest über einen eigenen Schritt (nicht über `probe_one_system`, daher weder das
Limit von 60 Automationen noch die 1.200-Zeichen-Grenze von `_bounded_fact`) alle Automationen, Skripte und Szenen
und baut daraus in `knx_graph.py` (reine Funktion, kein Netz, keine DB) einen Graphen. Er wird in der eigenen Tabelle
`knxGraphVersions` gespeichert, eine neue Version nur bei geändertem Inhalt (SHA-256 über kanonisches JSON von Knoten,
Kanten und ETS-Meta); die neuesten 20 Versionen bleiben.
- **Positivliste gespeicherter Felder:** IDs, Namen/Labels (über `ha_redact`), Typ, DPT, KO-Flags, Rolle/`derived`,
  Automations-`mode`, `enabled`. **Nicht** gespeichert: Roh-Konfigurationen, `last_triggered`, Zustände, Webhook-IDs,
  Tokens, Aktionsdaten (`data`).
- **Zugriff:** `GET /api/knx/graph` und `/api/knx/graph/versions`, lesend, alle angemeldeten Rollen.
- **Kein Zugriff aus `tools.py`/MCP** in diesem ADR. Ein Assistenten-Werkzeug braucht ein eigenes ADR (#274).
- **Stiller Normalfall:** Ohne KNX-Integration oder ohne hochgeladenes Projekt läuft der Scan unverändert, ohne
  Fehlerereignis. Ein echter Lesefehler ist nur eine Scan-Warnung; die letzte Version bleibt bestehen.

## Konsequenzen
- Die Allowlist wächst um neun lesende Typen; Reviewer prüfen jede weitere Ergänzung gegen diese Begründung.
- Der Graph enthält Automationsstruktur (Namen, Entitäts-IDs), aber keine Secrets; er ist für Member sichtbar.
- Der HA-Token darf die Admin-Befehle (`knx/…`, `blueprint/substitute`) nutzen; wie bisher gilt: der Token ist
  mächtiger als die Allowlist, die Begrenzung liegt im Code.
