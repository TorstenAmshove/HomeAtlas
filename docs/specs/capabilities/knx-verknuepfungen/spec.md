# KNX-Verknüpfungen

> Status: neu (Issue #273, Teil 1 von 5: Datengrundlage). Abfragen per Chat/MCP, Doku-Kapitel, Auffälligkeiten und
> Grafik folgen (#274 bis #277).

## Zweck

Im Haus schalten KNX-Taster und Logikbausteine Licht direkt, Home Assistant (HA) kennt diese Beziehung nicht. HomeAtlas
liest beim Scan das in HA hochgeladene ETS-Projekt sowie Entitäten, Automationen, Skripte, Szenen und Dashboards und
baut daraus einen Graphen: Taster-Kanal → Gruppenadresse → Aktor-Kanal, HA-Entität, Automationen. Das JSON ist die
Schnittstelle für die Folge-Issues.

## Rollen und Rechte

| Aktion | ADMIN | MEMBER |
|---|---|---|
| Graph und Versionsliste lesen | ja | ja |

## Anforderungen

### Requirement: Graph aus lesenden Quellen
Das System MUSS beim Scan (nur mit eingeschaltetem Auslesen per Zugangsdaten) mit einem freigegebenen Home-Assistant-Zugang
den Graphen aus ETS-Projekt, Entitäts-Registry, Automationen, Skripten, Szenen und Dashboards bauen, ohne Obergrenze der
Automationen. Es DÜRFEN nur die in ADR-0028 genannten lesenden WebSocket-Befehle und REST-GET-Aufrufe verwendet werden. **[Muss]**

#### Szenario: Gruppenadresse mit voller Kette
- **WENN** eine Gruppenadresse „Licht Decke schalten“ von einem Taster-KO gesendet, von einem Aktor-KO empfangen und an eine HA-Entität gebunden ist, die Automationen auslösen, prüfen oder schalten
- **DANN** verbindet der Graph die GA mit dem Taster-Kanal, dem Aktor-Kanal, der Entität und diesen Automationen

Quelle: `backend/app/knx_graph.py::build_graph`, Test: `backend/tests/test_knx_end_to_end.py::test_ga_connects_buttons_actuator_entity_and_automations`

### Requirement: KO-Flags bestimmen die Kanten
Das System MUSS ein KO mit Flag `transmit` nur auf der ersten verknüpften GA senden lassen (Reihenfolge der
`group_address_links` unverändert) und mit Flag `write` auf allen verknüpften GAs empfangen lassen; `read`/`update` stehen
nur als Flags am KO. **[Muss]**

#### Szenario: KO mit zwei Gruppenadressen
- **WENN** ein sendendes KO mit zwei GAs verknüpft ist
- **DANN** gibt es genau eine `sends`-Kante, zur ersten GA

#### Szenario: Gleiche Kanal-ID auf zwei Geräten
- **WENN** zwei Geräte desselben Typs dieselbe Kanal-ID haben (Kanal-IDs sind nur innerhalb eines Geräts eindeutig, z. B. `MD-1_M-1_MI-1_CH-4` auf jedem MDT AKS)
- **DANN** bleibt jedes KO im Kanal seines eigenen Geräts

Test: `backend/tests/test_knx_graph.py::test_same_channel_id_on_two_devices_stays_apart`

Live-Daten (2026-11-29, ETS 6.4, xknxproject 3.10.0): Die Reihenfolge kommt unverändert aus dem `Links`-Attribut des
ETS-Projekts (xknxproject sortiert nicht, die gelieferten Listen sind unsortiert). Nur 3 sendende KOs haben mehr als eine GA.
> OFFEN: Bei einem dieser 3 KOs in der ETS bestätigen, dass die erste GA die Sende-GA ist. → #273

Quelle: `backend/app/knx_graph.py`, Test: `backend/tests/test_knx_graph.py::test_sends_only_first_ga_receives_all`

### Requirement: Abgeleitete Rollen sind gekennzeichnet
Das System MUSS die Rolle GA ↔ HA-Entität bei UI-Entitäten aus `knx/get_entity_config` übernehmen und sonst ableiten
(GA mit KNX-Empfänger → `switch`, mit KNX-Sender → `state`) und als `derived` kennzeichnen. Automationen und Skripte
unterscheiden Auslöser, Bedingung und Aktion (nur strukturierte Felder, keine Templates); Skript-/Szenenaufrufe sind
`calls`, Szenen und Gruppen `contains`, Dashboards `operates` oder `shows`. **[Muss]**

Test: `backend/tests/test_knx_graph.py::test_entity_roles_derived_and_ui`, `::test_automation_roles_trigger_condition_action`, `::test_scene_group_dashboard_edges`

### Requirement: Logikbausteine und Platzhalter
Das System MUSS Kanäle namens „Logik“ als Knoten `logic` (Eingänge: KOs mit `write`, Ausgänge: KOs mit `transmit`) abbilden und
`{{ChNo}}`/`{{GRP_NO}}` in Anzeigetexten auflösen, wo der Wert bekannt ist; sonst bleibt der Rohtext. `{{ChNo}}` kommt aus dem
von xknxproject aufgelösten Kanalnamen (der Text vor dem Platzhalter muss den Kanalnamen einleiten, z. B. KO
„Kanal {{ChNo}}: 003 Licht“ und Kanal „Kanal B“ → „Kanal B: 003 Licht“), nie aus dem `CH-<n>` der Kanal-ID: Das ist die
ID der Kanaldefinition im Applikationsprogramm (alle Modulkanäle eines MDT AKS-2416.03 sind `…_CH-4`). `{{GRP_NO}}` kommt
aus der Modulinstanz-Nummer `MI-<n>`. **[Muss]**

#### Szenario: Kanal-ID ist keine Kanalnummer
- **WENN** ein KO-Text `{{ChNo}}` enthält und der Kanalname den Wert nicht hergibt
- **DANN** bleibt der Rohtext, auch wenn die Kanal-ID auf `CH-<n>` endet

Test: `backend/tests/test_knx_graph.py::test_logic_channel_becomes_box`, `::test_placeholders_resolved_and_raw_kept_when_unknown`, `::test_chno_never_from_channel_definition_id`, `::test_chno_from_resolved_channel_name`

Live-Daten (2026-11-29): `{{GRP_NO}}` beim DALI-Gateway `MD-1_M-2_MI-1…12` → G1…G12, stimmig. `{{ChNo}}` wurde vorher aus
`CH-<n>` genommen und war deshalb falsch (überall „Kanal 4“, „Eingang 4“, „Logik 3“).
> OFFEN: Ob die Kanalnamen den `{{ChNo}}`-Wert hergeben, mit `backend/scripts/knx_probe_dump.py` prüfen; G1 („100 Spots“) in der ETS bestätigen. → #273


### Requirement: Versionierung nur bei geändertem Inhalt
Das System MUSS bei jedem Scan den Graphen neu berechnen und nur dann eine neue Version speichern, wenn sich Knoten, Kanten oder
ETS-Meta (`last_modified`, xknxproject-Version) ändern; frühere Versionen (die neuesten 20) bleiben abrufbar. **[Muss]**

#### Szenario: Zweiter Scan ohne Änderung
- **WENN** der Inhalt gleich bleibt
- **DANN** entsteht keine neue Version; eine geänderte Automation oder ein neuer ETS-Stand erzeugt eine

Quelle: `backend/app/db/knx.py::save_graph_if_changed`, Test: `backend/tests/test_db_knx.py::test_same_content_no_new_version`, `::test_changed_automation_new_version`, `::test_new_ets_meta_new_version`

### Requirement: Stiller Normalfall
Das System MUSS ohne KNX-Integration oder ohne hochgeladenes Projekt den Scan unverändert fortsetzen, ohne Fehlerereignis. Ein
Lesefehler ist nur eine Scan-Warnung; die letzte Version bleibt bestehen. **[Muss]**

Quelle: `backend/app/pipeline.py::_read_knx_graph`, Test: `backend/tests/test_pipeline_knx.py`

### Requirement: Nur Positivliste speichern
Das System MUSS im Graphen nur IDs, geschwärzte Namen, Typ, DPT, KO-Flags, Rolle/`derived`, Automations-`mode` und `enabled`
ablegen; Roh-Konfigurationen, `last_triggered`, Zustände, Webhook-IDs, Tokens und Aktionsdaten nicht. `enabled` gibt es nur
bei Automationen: Bei Skripten heißt der Zustand „läuft/läuft nicht“, bei Szenen ist er die letzte Aktivierung. Beides
würde den Inhalts-Hash ändern. **[Muss]**

Test: `backend/tests/test_knx_graph.py::test_output_deterministic_and_no_volatile_or_secret_fields`, `::test_script_has_no_enabled_attr`, `backend/tests/test_probe_auth_knx_sources.py::test_enabled_only_for_automations`

## Daten

Tabelle `knxGraphVersions` (id, createdAt, contentHash, accountId, meta, graphJson, nodeCount, edgeCount); siehe
[data-model](../../contracts/data-model.md). Knoten: `device, channel, ko, ga, logic, ha_entity, automation, script, scene,
group, dashboard, ets_function, room`. Kanten: `contains, sends, receives, binds, trigger, condition, action, calls, input,
shows, operates, installed_in, effect_in`.

## Schnittstellen

| Methode | Pfad | Rolle | Zweck |
|---|---|---|---|
| GET | `/api/knx/graph?detail=channel\|ko&version=<id>` | alle | Graph als JSON (`versionId`, `createdAt`, `meta`, `detail`, `nodes`, `edges`); ohne Version die neueste; ohne Daten `{"available": false, …}`; ungültiges `detail` 422, unbekannte Version 404 |
| GET | `/api/knx/graph/versions` | alle | Versionen, neueste zuerst |

`detail=channel` fasst die KOs je Gerätekanal zusammen (`attrs.viaKo`, `attrs.summary`), `detail=ko` liefert die KO-genaue Ebene.

Test: `backend/tests/test_knx_api.py`

## Nicht-Ziele und Grenzen

- Kein eigener `.knxproj`-Import, keine ETS-Parameter/Logikfunktionen, keine gespeicherten Telegramme.
- Kein Zugriff aus `tools.py`/MCP (eigenes ADR in #274), kein schreibender Zugriff auf HA oder KNX.
- Template-Sensoren mit nur indirektem Bezug und Blueprint-Interna werden nicht ausgewertet.

## Ist-Implementierung (nur Referenz, [Impl])

`probe_auth.ha_read_knx_sources` liest in zwei WebSocket-Runden (die zweite hängt von der ersten und den REST-Daten ab) plus REST (ein Client, Selbstcheck einmal, 8 parallele Config-GETs,
Budget 120 s); `knx_graph.build_graph` ist rein; der Graph liegt als JSON-Blob je Version.
