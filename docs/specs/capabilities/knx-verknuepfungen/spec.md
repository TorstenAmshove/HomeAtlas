# KNX-Verknüpfungen

> Status: abgenommen am 2026-11-29 (Issue #273, Teil 1 von 5: Datengrundlage; Korrekturen #280). Manuelle Notizen und Neu einlesen: #275, Teil A. Doku-Kapitel nach Räumen, Gruppenpfad und Panel
> (#275, Teil B), Stufe „HA-Bereich“ (#292). Auffälligkeiten (#276). Grafik „Kette pro Objekt“ (#277): Teil A Backend (API), Teil B Seite „Verknüpfungen“.

## Zweck

Im Haus schalten KNX-Taster und Logikbausteine Licht direkt, Home Assistant (HA) kennt diese Beziehung nicht. HomeAtlas
liest beim Scan das in HA hochgeladene ETS-Projekt sowie Entitäten, Automationen, Skripte, Szenen und Dashboards und
baut daraus einen Graphen: Taster-Kanal → Gruppenadresse → Aktor-Kanal, HA-Entität, Automationen. Das JSON ist die
Schnittstelle für die Folge-Issues.

## Rollen und Rechte

| Aktion | ADMIN | MEMBER |
|---|---|---|
| Graph und Versionsliste lesen | ja | ja |
| Manuelle Notizen lesen | ja (Original über `GET /api/knx/notes`) | ja (geschwärzt) |
| Manuelle Notizen pflegen | ja | nein |
| Verknüpfungen neu einlesen | ja | nein |
| Auffälligkeiten lesen | ja | ja (Begründung geschwärzt, Benutzername des quittierenden Admins sichtbar) |
| Auffälligkeiten quittieren/aufheben | ja | nein |

## Anforderungen

### Requirement: Graph aus lesenden Quellen
Das System MUSS beim Scan (nur mit eingeschaltetem Auslesen per Zugangsdaten) mit einem freigegebenen Home-Assistant-Zugang
den Graphen aus ETS-Projekt, Entitäts-, Bereichs- und Geräte-Registry, Automationen, Skripten, Szenen und Dashboards bauen, ohne Obergrenze der
Automationen. Es DÜRFEN nur die in ADR-0028 und ADR-0032 genannten lesenden WebSocket-Befehle und REST-GET-Aufrufe verwendet werden. **[Muss]**

#### Szenario: Gruppenadresse mit voller Kette
- **WENN** eine Gruppenadresse „Licht Decke schalten“ von einem Taster-KO gesendet, von einem Aktor-KO empfangen und an eine HA-Entität gebunden ist, die Automationen auslösen, prüfen oder schalten
- **DANN** verbindet der Graph die GA mit dem Taster-Kanal, dem Aktor-Kanal, der Entität und diesen Automationen

Quelle: `backend/app/knx_graph.py::build_graph`, Test: `backend/tests/test_knx_end_to_end.py::test_ga_connects_buttons_actuator_entity_and_automations`

Abgenommen am 2026-11-29 gegen die Live-Instanz (ETS 6.4, xknxproject 3.10.0, 36 Geräte, 976 KOs, 835 GAs) mit
`backend/scripts/knx_probe_dump.py`: rund 170 Automationen ohne Obergrenze gelesen, 4 Blueprint-Automationen per
`blueprint/substitute` aufgelöst (kein Rückfall), 2946 Knoten und 4520 Kanten; zwei Scans hintereinander ohne neue Version (Stand vor #280), #273/#280.
HA-Seite: 699 Entitäten, 163 Automationen, 18 Skripte, 1 Szene, 12 Dashboards; 631 `binds` (alle abgeleitet, keine
UI-Entitäten: 306 `switch`, 318 `state`, 7 `unknown`), 262 `trigger`, 141 `condition`, 415 `action`, 18 `calls`, 265 `operates`,
295 `shows`. Das Antwortformat von `knx/get_entities_by_group` passt damit. Unscharf: 124 GA/Entität-Paare tragen `switch`
und `state` zugleich (auch bei `binary_sensor`); Schärfung → #274.

### Requirement: KO-Flags bestimmen die Kanten
Das System MUSS ein KO mit Flag `transmit` nur auf der ersten verknüpften GA senden lassen (Reihenfolge der
`group_address_links` unverändert) und mit Flag `write` auf allen verknüpften GAs empfangen lassen; `read`/`update` stehen
nur als Flags am KO. `transmit` heißt nur „darf senden“: Hat das KO zusätzlich `write`, ist die `sends`-Kante `derived`
(„kann senden“), denn ob es wirklich sendet, steht nicht im Projekt (Umschalt-Taster und Eingänge mit gesetztem Ü-Flag sehen
gleich aus). Kanäle werden pro Gerät geführt, Kanal-IDs sind nur innerhalb eines Geräts eindeutig. **[Muss]**

#### Szenario: KO mit zwei Gruppenadressen
- **WENN** ein sendendes KO mit zwei GAs verknüpft ist
- **DANN** gibt es genau eine `sends`-Kante, zur ersten GA

#### Szenario: Eingang mit gesetztem Ü-Flag
- **WENN** ein KO die Flags `write` und `transmit` hat (z. B. Fensterkontakt-Eingang eines Jalousieaktors)
- **DANN** ist seine `sends`-Kante `derived`; in der Kanalansicht bleibt eine zusammengefasste Kante nur `derived`, wenn alle KOs dahinter es sind

#### Szenario: Gleiche Kanal-ID auf zwei Geräten
- **WENN** zwei Geräte desselben Typs dieselbe Kanal-ID haben (z. B. `MD-1_M-1_MI-1_CH-4` auf jedem MDT AKS, `CH-1` in 10 Geräten)
- **DANN** bleibt jedes KO im Kanal seines eigenen Geräts

Quelle: `backend/app/knx_graph.py`, Test: `backend/tests/test_knx_graph.py::test_sends_only_first_ga_receives_all`, `::test_transmit_with_write_sends_derived`, `::test_collapse_keeps_derived_only_if_every_ko_is`, `::test_same_channel_id_on_two_devices_stays_apart`

Live-Daten (2026-11-29, ETS 6.4, xknxproject 3.10.0): Die Reihenfolge kommt unverändert aus dem `Links`-Attribut des
ETS-Projekts (xknxproject sortiert nicht). Die einzigen KOs mit Ü-Flag und mehr als einer GA (1.0.14 O-46, O-75, O-249) sind
Eingänge, die nie senden; „erste GA = Sende-GA“ ist in diesem Projekt daher nicht prüfbar. Vor #280 hingen 346 von 976 KOs an
einem fremden Gerät (108 statt 181 Kanal-/Logikknoten). Nach #280 abgenommen: 181 Kanal-/Logikknoten, Logikbausteine
`1.0.18/CH-3`, `1.0.19/CH-3`, `1.9.13/CH-3`; `sends` 448 sicher, 115 „kann senden“.

### Requirement: Logikbausteine und Platzhalter
Das System MUSS Kanäle namens „Logik“ als Knoten `logic` (Eingänge: KOs mit `write`, Ausgänge: KOs mit `transmit`) abbilden und
`{{ChNo}}`/`{{GRP_NO}}` in Anzeigetexten nur auflösen, wo der Wert sicher bekannt ist. `{{GRP_NO}}` kommt aus der
Modulinstanz-Nummer `MI-<n>`. `{{ChNo}}` kommt aus dem von xknxproject aufgelösten Kanalnamen, und nur, wenn der KO-Text als
Vorlage auf den ganzen Kanalnamen passt (KO „Kanal {{ChNo}}: 003 Licht“, Kanal „Kanal B: 003 Licht“ → „Kanal B: 003 Licht“).
Nie aus dem `CH-<n>` der Kanal-ID: Das ist die ID der Kanaldefinition im Applikationsprogramm, die ETS nimmt den Wert aus
Modul-Argumenten, die xknxproject nicht liefert. Sonst wird `{{ChNo}}` zu `?` und die KO-Nummer angehängt; der Rohtext steht
in `rawText`/`rawFunctionText`. Andere unbekannte Platzhalter bleiben roh. **[Muss]**

#### Szenario: Kanalname gibt den Wert nicht her
- **WENN** KO 0 mit „Eingang {{ChNo}}: Taster 000“ im Kanal `CH-4` „Eingänge A1-P1“ liegt
- **DANN** heißt es „Eingang ?: Taster 000 (KO 0)“, nicht „Eingang 4“ (die ETS zeigt „Eingang A1“)

Test: `backend/tests/test_knx_graph.py::test_logic_channel_becomes_box`, `::test_placeholders_resolved_and_raw_kept_when_unknown`, `::test_chno_never_from_channel_definition_id`, `::test_chno_from_resolved_channel_name`

Live-Daten (2026-11-29, Abgleich mit der ETS): `{{GRP_NO}}` beim DALI-Gateway `MD-1_M-2_MI-1…12` → G1…G12 ✓; MDT AKS-2416.03
„Kanal B“ steht im Kanalnamen ✓; MDT BE-32000.02 zählt A1…P1, A2…P2 (herstellerspezifisch, nicht ableitbar → `?`).
Nach #280: beide AKS-2416.03 (1.0.23, 1.0.24) ergeben „Kanal B“ … „Kanal X“ aus den Kanalnamen; die Binäreingänge (1.0.18,
1.0.19, 1.0.20, 1.9.13; Kanäle „Eingänge A1-P1“, „Eingänge A-H“, „Logik“) ergeben wie vorgesehen `?` mit KO-Nummer. Die
DALI-Gruppen von 1.0.5 haben in xknxproject keinen Kanaleintrag; ihre KOs trugen vor #274 deshalb alle am Gerät (ein Kasten
„1.0.5“), seitdem bekommt jede Gruppe einen eigenen Kanalknoten (siehe unten).

### Requirement: Kanäle ohne Eintrag im Gerät
Das System MUSS ein KO, dessen `channel` im Gerät nicht als Kanal geführt wird (DALI-Gruppen), unter einem eigenen Kanalknoten
`ch:<Gerät>/<Kanal>` ablegen (ohne `number`, Label aus dem aufgelösten Text des KO mit der kleinsten Nummer, sonst der Kanalschlüssel),
statt alle KOs des Geräts in einem Kasten zusammenzufassen. KOs ohne Kanal oder ohne Geräteadresse bleiben wie bisher am Gerät bzw. ohne
Container. **[Muss]**

#### Szenario: Zwei DALI-Gruppen
- **WENN** ein Gerät ohne `channels` KOs mit `…_MI-1_CH-1` und `…_MI-2_CH-1` hat
- **DANN** gibt es zwei Kanalknoten, deren Labels „G1“ bzw. „G2“ enthalten

Quelle: `backend/app/knx_graph.py::_build_ets`, Test: `backend/tests/test_knx_graph.py::test_ko_with_channel_but_no_device_channel_gets_own_node`, `::test_orphan_channel_ids_stable_and_hash_stable`, `::test_ko_without_channel_stays_on_device`, `::test_orphan_channel_same_key_on_two_devices`, `::test_collapse_channels_handles_channel_without_number`

### Requirement: Rollen GA → Entität aus den KO-Flags
Das System MUSS die Rolle einer GA gegenüber einer Entität (`binds`, `derived`) aus den KO-Flags schärfen: nur lesende Domänen
(`binary_sensor`, `sensor`, `device_tracker`, `weather`, `event`) erhalten nur `state`; sonst `switch` nur, wenn die GA einen Empfänger ohne
Übertragen-Flag hat (Aktoreingang), und `state` nur, wenn sie einen Sender ohne Schreib-Flag hat (Status-/Sensorausgang). Ein Umschalt-Taster
(Schreiben + Übertragen) entscheidet keine Rolle; bleibt nichts übrig, gelten wie zuvor beide Rollen. Rollen aus `knx/get_entity_config` haben
Vorrang. **[Muss]**

Test: `backend/tests/test_knx_graph.py::test_binary_sensor_never_gets_switch_role`, `::test_role_switch_needs_receiver_without_transmit`, `::test_role_state_needs_sender_without_write`, `::test_toggle_button_does_not_decide_role`, `::test_role_fallback_both_derived`, `::test_cover_and_climate_count_as_writing_domains`, `::test_ui_entity_roles_win`, `::test_fixture_pairs_with_both_roles_drop`

### Requirement: Lesen in Aktionen ist keine Aktion
Das System MUSS in Automationen und Skripten `wait_for_trigger` als Auslöser (`trigger`) und `until`/`while` als Bedingung (`condition`) werten,
auch verschachtelt in `choose`/`repeat`; sie erzeugen keine `action`-Kante. **[Muss]**

Test: `backend/tests/test_knx_graph.py::test_wait_for_trigger_and_until_while_are_not_actions`

### Requirement: ETS-Räume mit stabiler Kennung
Das System MUSS Räume (Gebäude, Geschoss, Raum, Verteiler) unter ihrer ETS-Kennung als `room:<identifier>` anlegen, den Namen
nur als Label. xknxproject schlüsselt Räume nach Namen, ETS-Funktionen verweisen aber per `space_id` auf die Kennung, und Namen
sind weder stabil noch eindeutig. **[Muss]**

#### Szenario: Zwei Räume „Flur“
- **WENN** es in EG und OG je einen Raum „Flur“ gibt und eine ETS-Funktion auf den im OG verweist
- **DANN** sind es zwei Raumknoten, und `effect_in` führt zum Flur im OG

Quelle: `backend/app/knx_graph.py::_build_rooms`, Test: `backend/tests/test_knx_graph.py::test_rooms_by_identifier_same_name_on_two_floors`, `::test_empty_locations_and_functions`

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

Quelle: `backend/app/pipeline.py::read_knx_graph`, Test: `backend/tests/test_pipeline_knx.py`

### Requirement: Nur Positivliste speichern
Das System MUSS im Graphen nur IDs, geschwärzte Namen, Typ, DPT, KO-Flags, Rolle/`derived`, Automations-`mode` und `enabled`
(dazu Gruppenpfad und Adressstil nach ADR-0031, HA-Bereich gebundener Entitäten nach ADR-0032) ablegen; Roh-Konfigurationen, `last_triggered`, Zustände, Webhook-IDs, Tokens und Aktionsdaten nicht. `enabled` gibt es nur
bei Automationen: Bei Skripten heißt der Zustand „läuft/läuft nicht“, bei Szenen ist er die letzte Aktivierung. Beides
würde den Inhalts-Hash ändern. **[Muss]**

Test: `backend/tests/test_knx_graph.py::test_output_deterministic_and_no_volatile_or_secret_fields`, `::test_script_has_no_enabled_attr`, `backend/tests/test_probe_auth_knx_sources.py::test_enabled_only_for_automations`

### Requirement: Manuelle Notizen an Knoten
Das System MUSS Admin-Notizen an Graph-Knoten (v. a. Logikbausteine) in der eigenen Tabelle `knxNotes` halten, nicht im Graphen
und nicht im Inhalts-Hash: ein Scan überschreibt sie nicht, eine Notiz erzeugt keine Graph-Version. Der Text wird bereinigt
(Steuer- und unsichtbare Formatzeichen raus, Tabs werden Leerzeichen, Zeilenumbrüche bleiben), darf höchstens 1000 Zeichen
haben (nach Bereinigung, sonst 422; ebenso bei ungültigem Unicode, siehe D7 in der [constitution](../../constitution.md)), leerer Text löscht. Notierbar sind
Knoten der neuesten Version außer KOs (sonst 404); eine Notiz am verschwundenen Knoten
bleibt als „verwaist“ erhalten und hängt wieder an, wenn der Knoten zurückkehrt (ändert die ETS Adresse oder Kanal, ist
sie verwaist). Alle Rollen und MCP lesen sie, nur ADMIN pflegt sie. `GET /api/knx/notes` liefert nur
ADMIN das Original (Speichern einer geschwärzten Fassung würde es überschreiben), MEMBER die geschwärzte Fassung, auch bei
verwaisten Notizen. Beim Einmischen (`knx_graph.apply_notes`) wird der Text
geschwärzt und danach auf 1000 Zeichen begrenzt; `explain_links` und `GET /api/knx/graph` liefern ihn als `attrs.note` bzw.
`notiz`, am Ziel, an Sendern und an Nachbarn. Enthält eine Antwort eine `notiz`, steht genau einmal der Hinweis „manuelle Notiz“
in `hinweis` (Einordnungshilfe, kein sicherer Schutz vor Prompt-Injection). **[Muss]** ([ADR-0030](../../../adr/0030-manuelle-notizen-am-knx-graph.md))

Test: `backend/tests/test_db_knx.py::test_note_survives_new_graph_version`, `backend/tests/test_pipeline_knx.py::test_note_survives_second_scan`, `backend/tests/test_tools_knx.py::test_explain_links_returns_admin_note`, `backend/tests/test_knx_explain.py::test_explain_hint_marks_manual_note_once`, `backend/tests/test_knx_api.py::test_notes_member_gets_redacted_admin_gets_original`

#### Szenario: Mitglied liest eine Notiz mit erkanntem Secret
- WENN eine Notiz `token=…` enthält und ein Mitglied `GET /api/knx/notes` aufruft
- DANN steht dort `token=[geschwärzt]`, während ein Admin das Original bekommt

#### Szenario: Mitglied pflegt eine Notiz
- WENN ein Mitglied `PUT /api/knx/notes` aufruft
- DANN antwortet das System mit 403 und speichert nichts

### Requirement: Verknüpfungen neu einlesen
Das System MUSS Admins erlauben, den Graphen sofort neu aufzubauen (`POST /api/knx/refresh`), ohne Netzwerk-Scan, etwa direkt
nach einem ETS-Upload; eine neue Version entsteht nur bei geändertem Inhalt. Die Antwort ist immer 200 mit `changed`,
`available` und `warnings` (auch bei nicht erreichbarem Home Assistant oder ohne Konto: `available: false`); während eines Scans
409. Die Einstellung `scanUseCredentials` gilt hier bewusst nicht (ausdrückliche Admin-Aktion), es werden aber nur freigegebene
Home-Assistant-Konten (`allowProbe`) auf dem lesenden Pfad des Scans benutzt. **[Muss]**

Sobald ein gespeicherter Graph existiert, erzeugt das Neu einlesen das Kapitel `knx-verknuepfungen` immer neu (auch bei
`changed: false` oder nicht erreichbarem HA; ohne LLM), weil Notizen nicht zum Hash gehören; eine Doku-Version entsteht nur
bei geändertem Text. `changed` heißt weiter nur „neue Graph-Version“. 409 auch während der Generierung. `PUT /api/knx/notes`
erzeugt das Kapitel nicht. **[Muss]**

Test: `backend/tests/test_knx_api.py::test_refresh_admin_only`, `::test_refresh_conflict_while_scan_running_409`, `::test_refresh_conflict_while_generating_409`, `::test_saved_note_appears_in_chapter_after_refresh_with_unchanged_graph`, `::test_refresh_without_changes_creates_no_doc_version`

### Requirement: Auffälligkeiten berechnen und speichern
Das System MUSS beim Graphaufbau (`knx_findings.compute`, rein, auf dem KO-genauen Graphen) Auffälligkeiten von sieben
Arten berechnen und mit der Graph-Version in `knxGraphVersions.findingsJson` speichern: `mehrere_sender_status`
(nur sichere Sender), `ga_ohne_ko` (`attrs.koCount == 0`; entfällt ohne `koCount`), `ha_ohne_gegenstelle`,
`schalt_ga_ohne_sender`, `sender_unklar` (nur „kann senden“-Sender), `raum_abweichung` (ETS-Funktion/Präfix gegen
HA-Bereich, ein Eintrag je Paar aus ETS-Raum und HA-Bereich mit Fingerabdruck nur aus dem Paar), `praefix_ohne_raum` (entfällt ohne ETS-Räume). Ein KO mit Schreib- und Ü-Flag allein löst weder
„mehrere Sender“ noch „ohne Sender“ aus. Die Auffälligkeiten gehören zum Inhalts-Hash der Version.

#### Szenario: Abgeleiteter Sender
- WENN eine Schalt-GA nur Sender mit Schreib- und Ü-Flag hat
- DANN entsteht nur `sender_unklar`

### Requirement: Auffälligkeiten quittieren
Das System MUSS einem Admin erlauben, eine Auffälligkeit mit Begründung (1–500 Zeichen) zu quittieren
(`PUT /api/knx/findings/ack`) und aufzuheben (`DELETE`). Die Quittierung speichert den Fingerabdruck (Hash aus Art und
stabilen IDs, nie Labels); weicht der aktuelle Fingerabdruck ab, ist die Auffälligkeit wieder offen (`revived`, alte
Begründung mitgeliefert). Quittierungen liegen in `knxFindingAcks`, nicht im Graphen, und überleben neue Versionen.

#### Szenario: Dritter Sender
- WENN eine quittierte Auffälligkeit einen dritten Sender bekommt
- DANN steht sie wieder bei „offen“

#### Szenario: Mitglied quittiert
- WENN ein Mitglied `PUT /api/knx/findings/ack` aufruft
- DANN 403

### Requirement: Seite „KNX“ für Auffälligkeiten
Die Route `/knx` (Bereich Geräte, Tab „KNX“, alle Rollen) MUSS die Auffälligkeiten des neuesten Graphen zeigen:
Umschalter offen/quittiert mit Zählern, Filter nach Art, je Eintrag Schwere, Art, Detail, beteiligte Objekte und
Link auf das Kapitel „KNX & Verknüpfungen“. Wiederbelebte Einträge MÜSSEN mit der früheren Begründung markiert sein.
Nur Admins DÜRFEN Schaltflächen zum Quittieren (Begründung Pflicht) und Aufheben sehen; die Durchsetzung bleibt
`require_admin`. Ohne Graph MUSS ein Leerzustand erscheinen. **[Muss]**

Quelle: `frontend/src/pages/geraete/KnxFindingsPage.tsx`

#### Szenario: Mitglied öffnet die Seite
- WENN ein Mitglied `/knx` öffnet
- DANN sieht es die Liste ohne Schaltflächen zum Quittieren

#### Szenario: Admin quittiert ohne Begründung
- WENN ein Admin im Quittier-Dialog ohne Begründung bestätigt oder der Server die Quittierung ablehnt
- DANN bleibt der Dialog samt getippter Begründung offen und zeigt den Fehler

#### Szenario: Noch kein Graph
- WENN noch kein Scan einen Verknüpfungsgraphen gespeichert hat
- DANN zeigt `/knx` den Leerzustand „Noch kein Verknüpfungsgraph“

### Requirement: Raum bestimmen (Wirkort)
Das System MUSS den Raum einer Gruppenadresse in dieser Reihenfolge bestimmen, die erste eindeutige Quelle gewinnt:
(1) ETS-Funktion → Raum, nur wenn der Raum `attrs.kind == "room"` hat (Verteiler, Geschoss, Gebäude zählen nicht; widersprüchliche
Räume werden nicht geraten); (2) Präfix `NNN_` des GA-Namens ↔ ETS-Raum `NNN - Name` mit derselben Nummer (2 bis 3 Ziffern,
exakter Textvergleich; doppelte Nummer wird nicht geraten; `1xx_`, `xxx_`, `102-103_`, `101a_` passen nicht); (3) HA-Bereich der an die GA
gebundenen Entitäten (siehe „HA-Bereich der Entität“); (4) Mittelgruppe, nur bei `groupPath` mit genau zwei Ebenen und
`meta.groupAddressStyle == "ThreeLevel"`, sonst „Zentral“. Der Einbauort (`installed_in`) bestimmt **nie** den Raum. **[Muss]** ([ADR-0031](../../../adr/0031-knx-kapitel-nach-raeumen-und-gruppenpfad.md), [ADR-0032](../../../adr/0032-ha-bereich-als-raumquelle.md))

Test: `backend/tests/test_knx_rooms.py`

#### Szenario: Aktor im Verteiler
- WENN der Aktor einer Lampe im Verteiler „Schaltschrank“ sitzt und die GA `102_Licht_Decke_Schalten` heißt
- DANN liegt die Lampe im Raum „102 - Wohnzimmer“, nie im Schaltschrank

### Requirement: HA-Bereich der Entität
Das System MUSS beim Einlesen `config/area_registry/list` und `config/device_registry/list` lesen und an jeder an eine GA
gebundenen HA-Entität nur den aufgelösten Bereich speichern (`attrs.area`, geschwärzt, und `attrs.areaId`): den Bereich der
Entität, sonst den ihres HA-Geräts. Registry-Zeilen, Geräte und Bereiche an ETS-Geräten werden nicht gespeichert. Für den Raum
einer GA zählen nur Entitäten mit Bereich; verschiedene Bereiche sind ein Widerspruch, dann gilt die nächste Quelle. Ein
Bereich, dessen Name genau einem ETS-Raum ohne Nummer gleicht (exakt, ohne Groß-/Kleinschreibung), steht in dessen Abschnitt;
sonst steht er als eigener Abschnitt „<Bereich> (HA)“ im Kapitel `knx-zentral-und-uebergreifend`. Die Quelle heißt im Kapitel
„Bereich der Entität in Home Assistant“. Ein Lesefehler bei Bereichen oder Geräten ist eine Scan-Warnung, der übrige Graph
wird gelesen; fehlt der Bereich oder stammt der Graph aus einer älteren Version ohne Bereiche, gilt die nächste Quelle.
**[Muss]** ([ADR-0032](../../../adr/0032-ha-bereich-als-raumquelle.md))

Test: `backend/tests/test_knx_rooms.py::test_area_beats_middle_group_and_is_named_as_source`, `::test_function_and_prefix_beat_area`, `::test_conflicting_areas_fall_back_to_the_middle_group`, `::test_missing_area_falls_back_to_the_next_source`, `::test_graph_from_before_areas_falls_back_to_the_next_source`, `::test_actuator_in_distribution_never_sets_room_via_ha_area`, `backend/tests/test_probe_auth_knx_sources.py::test_area_read_failure_is_a_warning_and_the_rest_is_read`, `backend/tests/test_probe_auth_ha_ws.py::test_write_types_rejected`, `backend/tests/test_docs_knx.py::test_ha_area_without_ets_room_is_its_own_section_in_the_central_chapter`

Geprüft am 2026-12-01 an der Live-Instanz (nur Feldnamen und Anzahlen): 36 Bereiche, 192 Geräte; von 284 gebundenen
KNX-Entitäten 267 mit Bereich direkt, 17 ohne, keine an einem HA-Gerät; von 77 GAs ohne Raum aus ETS-Funktion oder Präfix
bekommen 17 einen Bereich (eine davon steht über den Namen im Raum „102 - Wohnzimmer“, die übrigen in „<Bereich> (HA)“),
60 die Mittelgruppe; keine GA hat widersprüchliche Bereiche. Geprüft mit `backend/scripts/knx_probe_dump.py` (Abschnitt „HA-Bereiche“).

#### Szenario: Bereich ohne ETS-Raum
- WENN eine GA weder ETS-Funktion noch Raumnummer im Namen hat und ihre Entität in HA im Bereich „Zentral EG“ liegt
- DANN steht die Entität im Abschnitt „Zentral EG (HA)“, Quelle „Bereich der Entität in Home Assistant“

#### Szenario: Aktor als HA-Gerät im Schaltschrank
- WENN das HA-Gerät eines Aktors im Bereich „Schaltschrank“ liegt und die Licht-Entität zu keinem HA-Gerät gehört
- DANN bestimmt der Schaltschrank nicht den Raum des Lichts

### Requirement: Gruppenpfad und Adressstil im Graphen
Das System MUSS an GA-Knoten `attrs.groupPath` (Namen der Gruppenbereiche von oben nach unten) und in `meta.groupAddressStyle` den
Adressstil speichern. Die GAs werden über `group_addresses` der Bereiche zugeordnet; `comment`, `address_start` und `address_end` werden nicht
gespeichert. Fehlendes oder fehlerhaftes `group_ranges` ergibt kein Attribut und keinen Abbruch. **[Muss]** ([ADR-0031](../../../adr/0031-knx-kapitel-nach-raeumen-und-gruppenpfad.md))

Test: `backend/tests/test_knx_graph.py::test_group_path_on_ga_nodes`, `::test_group_path_ignores_comment_and_range_bounds`, `::test_malformed_group_ranges_are_ignored`

### Requirement: Kapitel „KNX & Verknüpfungen“ und Kapitel je Geschoss
Das System MUSS mit jedem Dokumentations-Lauf aus dem neuesten Graphen und den Notizen als Renderer-Ausgabe (nie per LLM,
auch bei `use_llm`) erzeugen:
- die Übersicht `knx-verknuepfungen`: Liste der Geschoss-Kapitel, „Logikbausteine“ (Gerät und Adresse) und „Weitere
  manuelle Notizen“;
- je ETS-Geschoss mit Inhalt ein Kapitel `knx-<geschoss>` („KNX: <Geschossname>“); das Geschoss eines Raums kommt aus der
  ETS-Gebäudestruktur (Raum liegt in Geschoss), nie aus dem Namen;
- `knx-zentral-und-uebergreifend` für Mittelgruppen, „Zentral“, HA-Bereiche ohne eindeutigen ETS-Raum und Räume ohne Geschoss (eine Mittelgruppe „EG“ wird
  nicht über den Namen einem Geschoss zugeordnet).

In einem Geschoss-Kapitel: Räume nach Nummer, dann nach Name, „Zentral“ zuletzt. Je Raum steht die Wirkort-Quelle einmal
unter der Überschrift (bei einem Eintrag nur, wenn sie davon abweicht), dann Entitäten (Sender sicher / kann senden,
Automationen, Skripte, Szenen, Dashboards, Statusempfänger, „verbaut in …“) und nicht gebundene GAs; Entitäten ohne
Verknüpfung und ohne Notiz stehen gesammelt in einer Zeile „Ohne Verknüpfung im Projekt“. Jede Notiz steht genau einmal
vollständig als Zitat (an ihrer Entität bzw. GA, sonst in der Übersicht); wo der Knoten nur als Sender oder Empfänger
vorkommt, verweist der Eintrag auf die Übersicht. Notizen stehen immer geschwärzt darin. Namen und Notizen werden
entschärft (Markdown, HTML; in Code-Spans nichts, nur Backticks werden ersetzt). Jedes Kapitel ist auf 60 000 Zeichen
begrenzt (Kürzung zwischen Einträgen mit Hinweiszeile). Ohne Graph steht in der Übersicht ein kurzer Hinweis, und es gibt
keine Geschoss-Kapitel. Ein Geschoss-Kapitel, das der Graph nicht mehr liefert, wird entfernt, sofern es keinen eigenen
Inhalt hat. Kapitelnotiz, Ganzseiten-Überschreibung und Zurücksetzen gelten für jedes dieser Kapitel wie bei anderen.
**[Muss]**

Test: `backend/tests/test_docs_knx.py`

## Daten

Tabelle `knxGraphVersions` (id, createdAt, contentHash, accountId, meta, graphJson, nodeCount, edgeCount) Tabelle `knxNotes` (nodeId, note, updatedAt) und Tabelle `knxFindingAcks` (key, kind, subject, fingerprint, reason, ackedBy, ackedAt); die Auffälligkeiten stehen in `knxGraphVersions.findingsJson`; siehe
[data-model](../../contracts/data-model.md). Knoten: `device, channel, ko, ga, logic, ha_entity, automation, script, scene,
group, dashboard, ets_function, room`. Kanten: `contains, sends, receives, binds, trigger, condition, action, calls, input,
shows, operates, installed_in, effect_in`.

### Requirement: Kette pro Objekt (API)
`GET /api/knx/chain` MUSS die Kette um ein Objekt aus dem neuesten gespeicherten Graphen in Kanalansicht (ein Kasten
je Gerätekanal, Notizen geschwärzt) liefern, berechnet von der reinen Funktion `knx_chain.chain`. Der Einstieg
(`query` oder `nodeId`, höchstens 200 Zeichen) und die Tiefe sind die von `explain_links` (`knx_explain.resolve`,
`parse_depth`, Standard 2, 1..4, Ungültiges gibt den Standard). Mehrere Treffer MÜSSEN als Kandidatenliste kommen,
nie geraten. Jeder Knoten hat eine Spalte (`layer`, negativ stromaufwärts, positiv stromabwärts) und eine Zeile;
Kanten tragen eine Art (`schaltet`, `liest`, `loest_aus`, `bedingung`, `enthaelt`), `derived` nur an „kann senden“-
Kanten. Eine Stufe ist ein Akteur (Kanal, Logikbaustein, Automation, Skript, Szene); GAs und Entitäten zählen nicht.
Höchstens 80 Knoten und 12 je Spalte, Gekapptes steht in `hidden`; das Zentrum und seine direkten GAs und Entitäten
werden nie gekappt und dürfen die 80 überschreiten. Eine GA ist nur dann Status-GA (`liest`), wenn alle Entitäten sie
ausschließlich als `state` binden; bindet dieselbe Entität sie auch zum Schalten, entfällt die `state`-Kante dieses
Paares. Aktoren, die eine Schalt-GA direkt vor dem Zentrum empfangen, stehen in dessen Spalte. Ein Kanal, der eine
GA nur liest (Status-Eingang eines Tasters), ist Endpunkt: weder seine anderen Status-Eingänge noch was er schaltet
gehören zur Kette (außer er ist das Zentrum). Hinter einem Akteur der letzten Stufe stehen nur noch seine direkten
GAs bzw. Entitäten, und je Seite gibt es höchstens `2 · Tiefe + 2` Spalten. Es gibt kein Modellwerkzeug dazu. **[Muss]**

Quelle: `backend/app/knx_chain.py`, `backend/app/routes/knx.py`

#### Szenario: Einzeltreffer
- WENN `query=light.decke` genau eine Entität findet
- DANN enthält die Antwort `center`, `nodes`, `edges`, `hidden`, `truncated` samt `versionId`

#### Szenario: Schalt-GA zugleich als Status gebunden
- WENN eine Licht-Entität ihre Schalt-GA auch als `state` bindet
- DANN ist die Kante GA → Aktor `schaltet` und der Aktor steht in Spalte 0

#### Szenario: Taster liest Status vieler Lichter
- WENN ein Binäreingang die Status-GAs mehrerer Lichter liest und eines davon schaltet
- DANN zeigt die Kette dieses Lichts den Binäreingang als Sender, aber nicht die anderen Lichter

#### Szenario: Mehrdeutig
- WENN die Suche mehrere Objekte trifft
- DANN antwortet die Route mit `candidates` und `total` statt mit einer Kette

#### Szenario: Kein Graph
- WENN noch kein Graph gespeichert ist
- DANN `{"available": false}`; ohne `query` und `nodeId` 422, unbekannte `nodeId` 404

### Requirement: Seite „Verknüpfungen“
Die Seite `/verknuepfungen` (Bereich Geräte, alle Rollen) MUSS die Kette aus `GET /api/knx/chain` als geschichtetes SVG
ohne Grafikbibliothek zeigen (Spalten aus `layer`, Zeilen aus `row`), nie einen Gesamtgraphen. Suche, gewählter Knoten
und Tiefe (1..4, Standard 2) stehen in der URL (`q`, `node`, `tiefe`); bei mehreren Treffern MUSS sie Kandidaten zur
Auswahl zeigen. Ein Klick (oder Enter/Leertaste) auf einen Knoten MUSS die Kette auf ihn zentrieren. Kantenarten MÜSSEN
ohne Farbe unterscheidbar sein (Linienmuster, Beschriftung, Legende); „kann senden“ (`derived`) ist neutral gestrichelt,
nie eine Warnung. Bezeichnungen mit `?` bleiben unverändert und tragen einen Tooltip. Unter dem Bild steht eine
Textliste je Spalte. Die KNX-Auffälligkeiten verlinken ihre Objekte auf `/verknuepfungen?node=<id>`.

Quelle: `frontend/src/pages/geraete/KnxLinksPage.tsx`, `frontend/src/components/KnxChain.tsx`, Test: `frontend/e2e/smoke.spec.ts` (Schritt „knx links“)

#### Szenario: Mehrdeutige Suche
- WENN die Suche mehrere Objekte findet
- DANN zeigt die Seite Kandidaten, und ein Klick auf einen Kandidaten zeigt dessen Kette

#### Szenario: Kein Graph
- WENN noch kein Verknüpfungsgraph gespeichert ist
- DANN zeigt die Seite einen Leerzustand ohne Fehler

## Schnittstellen

| Methode | Pfad | Rolle | Zweck |
|---|---|---|---|
| GET | `/api/knx/graph?detail=channel\|ko&version=<id>` | alle | Graph als JSON (`versionId`, `createdAt`, `meta`, `detail`, `nodes`, `edges`); ohne Version die neueste; ohne Daten `{"available": false, …}`; ungültiges `detail` 422, unbekannte Version 404 |
| GET | `/api/knx/chain?query=&nodeId=&depth=` | alle | Kette um ein Objekt (`center`, `depth`, `nodes`, `edges`, `hidden`, `truncated`, `versionId`) oder `candidates`; `{available: false}` ohne Graph, `{found: false}` ohne Treffer; 422 ohne `query`/`nodeId` oder über 200 Zeichen, 404 unbekannte `nodeId` |
| GET | `/api/knx/graph/versions` | alle | Versionen, neueste zuerst |
| GET | `/api/knx/notes` | alle | `{nodeId: {note, orphaned}}`; `note` nur für ADMIN im Original, sonst geschwärzt |
| PUT | `/api/knx/notes` | ADMIN | `{nodeId, note}` speichern, leerer Text löscht; 404 unbekannter Knoten/KO, 422 über 1000 Zeichen |
| GET | `/api/knx/findings?status=open\|acknowledged\|all&kind=` | alle | `{available, versionId, counts, items}`; Begründung für Nicht-Admins geschwärzt; 422 bei ungültigem `status`/`kind` |
| PUT | `/api/knx/findings/ack` | ADMIN | `{key, reason}` quittieren; 404 unbekannter Schlüssel, 422 Begründung leer oder über 500 Zeichen |
| DELETE | `/api/knx/findings/ack?key=` | ADMIN | Quittierung aufheben; 404 wenn nicht quittiert |
| POST | `/api/knx/refresh` | ADMIN | Graph neu einlesen und Kapitel neu erzeugen: `{changed, available, warnings}`; 409 bei laufendem Scan oder Generierung |

`detail=channel` fasst die KOs je Gerätekanal zusammen (`attrs.viaKo`, `attrs.summary`), `detail=ko` liefert die KO-genaue Ebene.

Test: `backend/tests/test_knx_api.py`, `backend/tests/test_knx_chain.py`

## Nicht-Ziele und Grenzen

- Kein eigener `.knxproj`-Import, keine ETS-Parameter/Logikfunktionen, keine gespeicherten Telegramme.
- Der Assistent liest den Graphen nur über `explain_links` ([assistent-chat-und-mcp](../assistent-chat-und-mcp/spec.md), ADR-0029); kein schreibender Zugriff auf HA oder KNX.
- Template-Sensoren mit nur indirektem Bezug und Blueprint-Interna werden nicht ausgewertet.

## Ist-Implementierung (nur Referenz, [Impl])

`probe_auth.ha_read_knx_sources` liest in zwei WebSocket-Runden (die zweite hängt von der ersten und den REST-Daten ab) plus REST (ein Client, Selbstcheck einmal, 8 parallele Config-GETs,
Budget 120 s); `knx_graph.build_graph` ist rein; der Graph liegt als JSON-Blob je Version.
