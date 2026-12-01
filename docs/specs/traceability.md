# Abdeckungsmatrix

> Erzeugt von `python docs/specs/trace_specs.py`, nicht von Hand bearbeiten.
> Quelle der linken Spalte ist der Code; rechts die Capability-Specs, die den Eintrag nennen.

Lücken: **0**

## Routen (84)

| Eintrag | Spec |
|---|---|
| `GET /api/access-log` | [auth-und-rollen](capabilities/auth-und-rollen/spec.md) |
| `GET /api/accounts` | [zugangsdaten](capabilities/zugangsdaten/spec.md) |
| `POST /api/accounts` | [zugangsdaten](capabilities/zugangsdaten/spec.md) |
| `DELETE /api/accounts/{account_id}` | [zugangsdaten](capabilities/zugangsdaten/spec.md) |
| `PATCH /api/accounts/{account_id}` | [zugangsdaten](capabilities/zugangsdaten/spec.md) |
| `GET /api/accounts/{account_id}/assignments` | [zugangsdaten](capabilities/zugangsdaten/spec.md) |
| `PUT /api/accounts/{account_id}/assignments` | [zugangsdaten](capabilities/zugangsdaten/spec.md) |
| `GET /api/accounts/{account_id}/secret` | [zugangsdaten](capabilities/zugangsdaten/spec.md) |
| `POST /api/auth/login` | [auth-und-rollen](capabilities/auth-und-rollen/spec.md) |
| `POST /api/auth/logout` | [auth-und-rollen](capabilities/auth-und-rollen/spec.md) |
| `GET /api/auth/me` | [auth-und-rollen](capabilities/auth-und-rollen/spec.md) |
| `POST /api/auth/mfa/confirm` | [auth-und-rollen](capabilities/auth-und-rollen/spec.md) |
| `POST /api/auth/mfa/setup` | [auth-und-rollen](capabilities/auth-und-rollen/spec.md) |
| `POST /api/auth/password` | [auth-und-rollen](capabilities/auth-und-rollen/spec.md) |
| `GET /api/auth/password-policy` | [auth-und-rollen](capabilities/auth-und-rollen/spec.md) |
| `GET /api/chats` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `POST /api/chats` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `DELETE /api/chats/{chat_id}` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `GET /api/chats/{chat_id}/messages` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `POST /api/chats/{chat_id}/messages` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `GET /api/dashboard` | [dashboard](capabilities/dashboard/spec.md) |
| `POST /api/diagnostics` | [dashboard](capabilities/dashboard/spec.md), [diagnose](capabilities/diagnose/spec.md) |
| `POST /api/diagnostics/dns` | [diagnose](capabilities/diagnose/spec.md) |
| `POST /api/diagnostics/speedtest` | [diagnose](capabilities/diagnose/spec.md) |
| `GET /api/docs` | [dokumentation](capabilities/dokumentation/spec.md) |
| `POST /api/docs/generate` | [dokumentation](capabilities/dokumentation/spec.md) |
| `GET /api/docs/{slug}` | [dokumentation](capabilities/dokumentation/spec.md) |
| `PUT /api/docs/{slug}` | [dokumentation](capabilities/dokumentation/spec.md) |
| `PUT /api/docs/{slug}/manual` | [dokumentation](capabilities/dokumentation/spec.md) |
| `POST /api/docs/{slug}/reset` | [dokumentation](capabilities/dokumentation/spec.md) |
| `GET /api/docs/{slug}/versions` | [dokumentation](capabilities/dokumentation/spec.md) |
| `GET /api/docs/{slug}/versions/{version_id}` | [dokumentation](capabilities/dokumentation/spec.md) |
| `POST /api/docs/{slug}/versions/{version_id}/restore` | [dokumentation](capabilities/dokumentation/spec.md) |
| `GET /api/health` | [auth-und-rollen](capabilities/auth-und-rollen/spec.md), [setup-wizard](capabilities/setup-wizard/spec.md) |
| `GET /api/knx/chain` | [knx-verknuepfungen](capabilities/knx-verknuepfungen/spec.md) |
| `GET /api/knx/findings` | [knx-verknuepfungen](capabilities/knx-verknuepfungen/spec.md) |
| `DELETE /api/knx/findings/ack` | [knx-verknuepfungen](capabilities/knx-verknuepfungen/spec.md) |
| `PUT /api/knx/findings/ack` | [knx-verknuepfungen](capabilities/knx-verknuepfungen/spec.md) |
| `GET /api/knx/graph` | [knx-verknuepfungen](capabilities/knx-verknuepfungen/spec.md) |
| `GET /api/knx/graph/versions` | [knx-verknuepfungen](capabilities/knx-verknuepfungen/spec.md) |
| `GET /api/knx/notes` | [knx-verknuepfungen](capabilities/knx-verknuepfungen/spec.md) |
| `PUT /api/knx/notes` | [knx-verknuepfungen](capabilities/knx-verknuepfungen/spec.md) |
| `POST /api/knx/refresh` | [knx-verknuepfungen](capabilities/knx-verknuepfungen/spec.md) |
| `MOUNT /api/mcp` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `GET /api/monitor` | [inventar](capabilities/inventar/spec.md), [monitoring](capabilities/monitoring/spec.md) |
| `POST /api/monitor/run` | [inventar](capabilities/inventar/spec.md), [monitoring](capabilities/monitoring/spec.md) |
| `GET /api/network-resources` | [netzwerkressourcen-vlans](capabilities/netzwerkressourcen-vlans/spec.md) |
| `PATCH /api/network-resources/{resource_id}` | [netzwerkressourcen-vlans](capabilities/netzwerkressourcen-vlans/spec.md) |
| `GET /api/scans` | [discovery-und-scan](capabilities/discovery-und-scan/spec.md) |
| `POST /api/scans` | [discovery-und-scan](capabilities/discovery-und-scan/spec.md), [klassifikation-llm](capabilities/klassifikation-llm/spec.md), [netzwerkressourcen-vlans](capabilities/netzwerkressourcen-vlans/spec.md), [topologie](capabilities/topologie/spec.md) |
| `GET /api/scans/{scan_id}` | [discovery-und-scan](capabilities/discovery-und-scan/spec.md) |
| `GET /api/settings` | [discovery-und-scan](capabilities/discovery-und-scan/spec.md), [einstellungen-und-llm-provider](capabilities/einstellungen-und-llm-provider/spec.md), [monitoring](capabilities/monitoring/spec.md), [setup-wizard](capabilities/setup-wizard/spec.md) |
| `PATCH /api/settings` | [einstellungen-und-llm-provider](capabilities/einstellungen-und-llm-provider/spec.md), [monitoring](capabilities/monitoring/spec.md), [setup-wizard](capabilities/setup-wizard/spec.md), [zugangsdaten](capabilities/zugangsdaten/spec.md) |
| `POST /api/settings/llm/models` | [einstellungen-und-llm-provider](capabilities/einstellungen-und-llm-provider/spec.md) |
| `POST /api/settings/llm/test` | [einstellungen-und-llm-provider](capabilities/einstellungen-und-llm-provider/spec.md) |
| `GET /api/settings/mcp-tokens` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `POST /api/settings/mcp-tokens` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `DELETE /api/settings/mcp-tokens/{token_id}` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `POST /api/settings/oui/refresh` | [discovery-und-scan](capabilities/discovery-und-scan/spec.md) |
| `POST /api/setup` | [setup-wizard](capabilities/setup-wizard/spec.md) |
| `GET /api/systems` | [inventar](capabilities/inventar/spec.md), [topologie](capabilities/topologie/spec.md) |
| `POST /api/systems` | [inventar](capabilities/inventar/spec.md) |
| `GET /api/systems/duplicates` | [inventar](capabilities/inventar/spec.md) |
| `DELETE /api/systems/{system_id}` | [inventar](capabilities/inventar/spec.md) |
| `GET /api/systems/{system_id}` | [inventar](capabilities/inventar/spec.md) |
| `PATCH /api/systems/{system_id}` | [inventar](capabilities/inventar/spec.md) |
| `GET /api/systems/{system_id}/admin-links` | [inventar](capabilities/inventar/spec.md) |
| `GET /api/systems/{system_id}/aliases` | [inventar](capabilities/inventar/spec.md) |
| `POST /api/systems/{system_id}/classify` | [inventar](capabilities/inventar/spec.md), [klassifikation-llm](capabilities/klassifikation-llm/spec.md) |
| `GET /api/systems/{system_id}/errors` | [inventar](capabilities/inventar/spec.md) |
| `POST /api/systems/{system_id}/errors/acknowledge` | [inventar](capabilities/inventar/spec.md) |
| `POST /api/systems/{system_id}/errors/{event_id}/acknowledge` | [inventar](capabilities/inventar/spec.md) |
| `GET /api/systems/{system_id}/exposure` | [inventar](capabilities/inventar/spec.md) |
| `POST /api/systems/{system_id}/merge` | [inventar](capabilities/inventar/spec.md) |
| `POST /api/systems/{system_id}/not-duplicate` | [inventar](capabilities/inventar/spec.md) |
| `POST /api/systems/{system_id}/probe` | [credentialed-probing](capabilities/credentialed-probing/spec.md), [netzwerkressourcen-vlans](capabilities/netzwerkressourcen-vlans/spec.md) |
| `GET /api/topology-layer3.svg` | [topologie](capabilities/topologie/spec.md) |
| `GET /api/topology.svg` | [topologie](capabilities/topologie/spec.md) |
| `GET /api/users` | [auth-und-rollen](capabilities/auth-und-rollen/spec.md) |
| `POST /api/users` | [auth-und-rollen](capabilities/auth-und-rollen/spec.md) |
| `DELETE /api/users/{user_id}` | [auth-und-rollen](capabilities/auth-und-rollen/spec.md) |
| `PATCH /api/users/{user_id}` | [auth-und-rollen](capabilities/auth-und-rollen/spec.md) |
| `POST /api/users/{user_id}/mfa/reset` | [auth-und-rollen](capabilities/auth-und-rollen/spec.md) |
| `GET /api/version` | [einstellungen-und-llm-provider](capabilities/einstellungen-und-llm-provider/spec.md) |

## Tabellen (23)

| Eintrag | Spec |
|---|---|
| `accessLog` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [auth-und-rollen](capabilities/auth-und-rollen/spec.md), [discovery-und-scan](capabilities/discovery-und-scan/spec.md), [zugangsdaten](capabilities/zugangsdaten/spec.md) |
| `accountAssignments` | [credentialed-probing](capabilities/credentialed-probing/spec.md), [inventar](capabilities/inventar/spec.md), [zugangsdaten](capabilities/zugangsdaten/spec.md) |
| `accounts` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [credentialed-probing](capabilities/credentialed-probing/spec.md), [dashboard](capabilities/dashboard/spec.md), [dokumentation](capabilities/dokumentation/spec.md), [inventar](capabilities/inventar/spec.md), [netzwerkressourcen-vlans](capabilities/netzwerkressourcen-vlans/spec.md), [setup-wizard](capabilities/setup-wizard/spec.md), [zugangsdaten](capabilities/zugangsdaten/spec.md) |
| `apiTokens` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `chatMessages` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `chats` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `deviceErrorEvents` | [credentialed-probing](capabilities/credentialed-probing/spec.md), [inventar](capabilities/inventar/spec.md), [monitoring](capabilities/monitoring/spec.md) |
| `docPageVersions` | [dokumentation](capabilities/dokumentation/spec.md) |
| `docPages` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [dokumentation](capabilities/dokumentation/spec.md) |
| `duplicateDismissals` | [inventar](capabilities/inventar/spec.md) |
| `exposureFacts` | [erreichbarkeit](capabilities/erreichbarkeit/spec.md) |
| `firewallFacts` | [firewall](capabilities/firewall/spec.md) |
| `knxFindingAcks` | [knx-verknuepfungen](capabilities/knx-verknuepfungen/spec.md) |
| `knxGraphVersions` | [knx-verknuepfungen](capabilities/knx-verknuepfungen/spec.md) |
| `knxNotes` | [knx-verknuepfungen](capabilities/knx-verknuepfungen/spec.md) |
| `monitorEvents` | [inventar](capabilities/inventar/spec.md), [monitoring](capabilities/monitoring/spec.md) |
| `networkResources` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [credentialed-probing](capabilities/credentialed-probing/spec.md), [discovery-und-scan](capabilities/discovery-und-scan/spec.md), [dokumentation](capabilities/dokumentation/spec.md), [netzwerkressourcen-vlans](capabilities/netzwerkressourcen-vlans/spec.md), [topologie](capabilities/topologie/spec.md), [zugangsdaten](capabilities/zugangsdaten/spec.md) |
| `scans` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [dashboard](capabilities/dashboard/spec.md), [discovery-und-scan](capabilities/discovery-und-scan/spec.md), [dokumentation](capabilities/dokumentation/spec.md), [klassifikation-llm](capabilities/klassifikation-llm/spec.md), [netzwerkressourcen-vlans](capabilities/netzwerkressourcen-vlans/spec.md), [topologie](capabilities/topologie/spec.md) |
| `sessions` | [auth-und-rollen](capabilities/auth-und-rollen/spec.md) |
| `settings` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [auth-und-rollen](capabilities/auth-und-rollen/spec.md), [dashboard](capabilities/dashboard/spec.md), [discovery-und-scan](capabilities/discovery-und-scan/spec.md), [dokumentation](capabilities/dokumentation/spec.md), [einstellungen-und-llm-provider](capabilities/einstellungen-und-llm-provider/spec.md), [klassifikation-llm](capabilities/klassifikation-llm/spec.md), [monitoring](capabilities/monitoring/spec.md), [setup-wizard](capabilities/setup-wizard/spec.md), [topologie](capabilities/topologie/spec.md), [zugangsdaten](capabilities/zugangsdaten/spec.md) |
| `systemAliases` | [inventar](capabilities/inventar/spec.md), [topologie](capabilities/topologie/spec.md) |
| `systems` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [credentialed-probing](capabilities/credentialed-probing/spec.md), [dashboard](capabilities/dashboard/spec.md), [discovery-und-scan](capabilities/discovery-und-scan/spec.md), [dokumentation](capabilities/dokumentation/spec.md), [einstellungen-und-llm-provider](capabilities/einstellungen-und-llm-provider/spec.md), [erreichbarkeit](capabilities/erreichbarkeit/spec.md), [inventar](capabilities/inventar/spec.md), [klassifikation-llm](capabilities/klassifikation-llm/spec.md), [monitoring](capabilities/monitoring/spec.md), [netzwerkressourcen-vlans](capabilities/netzwerkressourcen-vlans/spec.md), [setup-wizard](capabilities/setup-wizard/spec.md), [topologie](capabilities/topologie/spec.md), [zugangsdaten](capabilities/zugangsdaten/spec.md) |
| `users` | [auth-und-rollen](capabilities/auth-und-rollen/spec.md) |

## KI-Werkzeuge (34)

| Eintrag | Spec |
|---|---|
| `list_systems` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `get_system` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `network_overview` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `list_documentation` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [dokumentation](capabilities/dokumentation/spec.md) |
| `get_documentation` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [dokumentation](capabilities/dokumentation/spec.md) |
| `list_accounts` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [zugangsdaten](capabilities/zugangsdaten/spec.md) |
| `list_containers` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [credentialed-probing](capabilities/credentialed-probing/spec.md) |
| `get_container_status` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `list_exposure` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [erreichbarkeit](capabilities/erreichbarkeit/spec.md) |
| `check_firewall_path` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [firewall](capabilities/firewall/spec.md) |
| `list_firewall_rules` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [firewall](capabilities/firewall/spec.md) |
| `list_switches` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `set_switch` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [auth-und-rollen](capabilities/auth-und-rollen/spec.md), [zugangsdaten](capabilities/zugangsdaten/spec.md) |
| `get_ha_state` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `get_ha_history` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `get_ha_logbook` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `get_unifi_client` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `get_unifi_device` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `get_unifi_network` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `get_unifi_events` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `get_proxmox_guest` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `get_proxmox_node` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `get_ha_error_log` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `list_ha_traces` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `explain_links` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [knx-verknuepfungen](capabilities/knx-verknuepfungen/spec.md) |
| `list_knx_findings` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `get_ha_trace` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `internet_check` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [dashboard](capabilities/dashboard/spec.md), [diagnose](capabilities/diagnose/spec.md) |
| `ping_host` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [diagnose](capabilities/diagnose/spec.md) |
| `check_port` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [diagnose](capabilities/diagnose/spec.md), [firewall](capabilities/firewall/spec.md), [monitoring](capabilities/monitoring/spec.md) |
| `dns_lookup` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [diagnose](capabilities/diagnose/spec.md) |
| `reverse_dns` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [diagnose](capabilities/diagnose/spec.md) |
| `http_check` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [diagnose](capabilities/diagnose/spec.md), [firewall](capabilities/firewall/spec.md) |
| `traceroute` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [diagnose](capabilities/diagnose/spec.md) |

## Seiten (3)

| Eintrag | Spec |
|---|---|
| `ChatPage` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md) |
| `DocsPage` | [dokumentation](capabilities/dokumentation/spec.md) |
| `SettingsPage` | [assistent-chat-und-mcp](capabilities/assistent-chat-und-mcp/spec.md), [auth-und-rollen](capabilities/auth-und-rollen/spec.md), [diagnose](capabilities/diagnose/spec.md), [discovery-und-scan](capabilities/discovery-und-scan/spec.md), [einstellungen-und-llm-provider](capabilities/einstellungen-und-llm-provider/spec.md), [firewall](capabilities/firewall/spec.md), [monitoring](capabilities/monitoring/spec.md), [netzwerkressourcen-vlans](capabilities/netzwerkressourcen-vlans/spec.md) |

## ADRs in der Constitution (33)

Quelle links sind die Dateien in `docs/adr/`, rechts die Regeln in [constitution.md](constitution.md),
die auf das ADR verlinken.

| ADR | Status | Regeln | Problem |
|---|---|---|---|
| [ADR-0001](../adr/0001-adrs-festhalten.md) | Akzeptiert | – |  |
| [ADR-0002](../adr/0002-lese-schreib-trennung.md) | Ersetzt durch ADR-0011 (ursprünglich akzeptiert, nachträglich dokumentiert) | – |  |
| [ADR-0003](../adr/0003-host-netzwerk-und-loopback-backend.md) | Akzeptiert (nachträglich dokumentiert) | B1, B2, B3, B6 |  |
| [ADR-0004](../adr/0004-llm-faehigkeitsgrenze.md) | Ersetzt durch ADR-0013 (nachträglich dokumentiert) | – |  |
| [ADR-0005](../adr/0005-sqlite-ohne-orm.md) | Ersetzt durch ADR-0010 | – |  |
| [ADR-0006](../adr/0006-providerneutraler-llm-client.md) | Ersetzt durch ADR-0020 | – |  |
| [ADR-0007](../adr/0007-credentials-fernet-schluessel-im-volume.md) | Akzeptiert (nachträglich dokumentiert) | Z1, Z2, Z3, Z5 |  |
| [ADR-0008](../adr/0008-topologie-als-server-svg.md) | Ersetzt durch ADR-0009 (ursprünglich akzeptiert, nachträglich dokumentiert) | – |  |
| [ADR-0009](../adr/0009-netzplan-ebenen-ist-stand.md) | Akzeptiert, ersetzt ADR-0008 | D4, D5 |  |
| [ADR-0010](../adr/0010-db-als-paket.md) | Akzeptiert, ersetzt ADR-0005 | D1, D2 |  |
| [ADR-0011](../adr/0011-lese-schreib-trennung-routen-module.md) | Ersetzt durch ADR-0012 | – |  |
| [ADR-0012](../adr/0012-lesender-websocket-fuer-ha-traces.md) | Ersetzt durch ADR-0013 (ersetzte ADR-0011) | – |  |
| [ADR-0013](../adr/0013-rollos-per-set-switch.md) | Ersetzt durch ADR-0014, dieses durch ADR-0015 (ersetzte ADR-0012 und ADR-0004) | – |  |
| [ADR-0014](../adr/0014-erreichbarkeits-quellen-lesend.md) | Ersetzt durch ADR-0015; ersetzte ADR-0013 | – |  |
| [ADR-0015](../adr/0015-lesender-zugriff-klassische-unifi-api.md) | Ersetzt durch ADR-0016; ersetzte ADR-0014 | – |  |
| [ADR-0016](../adr/0016-unifi-scan-nur-mit-api-key.md) | Ersetzt durch ADR-0017; ersetzte ADR-0015 | – |  |
| [ADR-0017](../adr/0017-firewall-quellen-und-pfadbewertung.md) | Ersetzt durch ADR-0018; ersetzte ADR-0016 | – |  |
| [ADR-0018](../adr/0018-wan-status-und-lesepfade.md) | Ersetzt durch ADR-0019; ersetzte ADR-0017 | – |  |
| [ADR-0019](../adr/0019-firewall-zonen-subnetze.md) | Ersetzt durch ADR-0021; ersetzte ADR-0018 | – |  |
| [ADR-0020](../adr/0020-llm-client-ohne-schwesterprojekt.md) | Akzeptiert | K5, K6, K7 |  |
| [ADR-0021](../adr/0021-proxmox-live-lesepfade.md) | Ersetzt durch ADR-0022 (ersetzte ADR-0019) | – |  |
| [ADR-0022](../adr/0022-container-live-status.md) | Ersetzt durch ADR-0023 (ersetzte ADR-0021) | – |  |
| [ADR-0023](../adr/0023-keine-fernwartung.md) | Ersetzt durch ADR-0025; ersetzte ADR-0022 | – |  |
| [ADR-0024](../adr/0024-docker-socket-proxy.md) | Akzeptiert, ergänzt ADR-0023 | B5 |  |
| [ADR-0025](../adr/0025-unifi-scan-client-port-und-port-vlans.md) | Akzeptiert, ersetzt ADR-0023 | P1, L1, L2, L4, L5, L6, L8, L9, K1, K2, K3 |  |
| [ADR-0026](../adr/0026-unifi-port-vlans-netzaufloesung.md) | Akzeptiert, ergänzt ADR-0025 | L2 |  |
| [ADR-0027](../adr/0027-unifi-geraete-uplink-und-gateway-ports.md) | Akzeptiert, ergänzt ADR-0025 und ADR-0026 | L2 |  |
| [ADR-0028](../adr/0028-lesende-ha-knx-zugriffe-und-verknuepfungsgraph.md) | Akzeptiert, ergänzt ADR-0025 | L2 |  |
| [ADR-0029](../adr/0029-knx-verknuepfungen-fuer-den-assistenten.md) | Akzeptiert, ergänzt ADR-0028 | L2, L3, K1 |  |
| [ADR-0030](../adr/0030-manuelle-notizen-am-knx-graph.md) | Akzeptiert, ergänzt ADR-0028 und ADR-0029 | K10 |  |
| [ADR-0031](../adr/0031-knx-kapitel-nach-raeumen-und-gruppenpfad.md) | Akzeptiert, ergänzt ADR-0028 und ADR-0030 | K11 |  |
| [ADR-0032](../adr/0032-ha-bereich-als-raumquelle.md) | Akzeptiert, ergänzt ADR-0028 und ADR-0031 | L2, K12 |  |
| [ADR-0033](../adr/0033-auffaelligkeiten-im-knx-graph-quittieren.md) | Akzeptiert, ergänzt ADR-0028, ADR-0029 und ADR-0030 | K1, K13 |  |
