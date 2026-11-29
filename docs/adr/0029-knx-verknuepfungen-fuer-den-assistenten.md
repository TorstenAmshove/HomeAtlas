# ADR-0029: KNX-Verknüpfungen für den Assistenten (`explain_links`) und Live-Telegramme

- **Status:** Vorgeschlagen, ergänzt ADR-0028
- **Datum:** 2026-11-29

## Kontext
ADR-0028 speichert den Verknüpfungsgraphen (ETS-Projekt + Home Assistant) beim Scan und schließt den Zugriff aus
`tools.py`/MCP ausdrücklich aus; ein Assistenten-Werkzeug braucht ein eigenes ADR. Der wichtigste Anwendungsfall ist
die Frage im Chat oder über MCP: „Wer schaltet das Deckenlicht?“ und „Warum ging das Licht um 3 Uhr an?“ (#274).

## Entscheidung
- **Neues Werkzeug `explain_links`** in `tools.py`, nur lesend, für alle Rollen und über `/api/mcp`. Es liest den
  **gespeicherten** Graphen (`db.get_graph()`, Kanalansicht) über das reine Modul `knx_explain.py`: kein Netz, keine
  DB, kein Quellmodul. Ausgabe: wer schaltet (sichere Sender getrennt von „kann senden“, Automationen mit Auslösern,
  Skripte, Szenen, Dashboards, Empfänger), wohin der Status geht, begrenzt auf 25 Einträge je Abschnitt und 12 000
  Zeichen. Bei mehreren Treffern eine Kandidatenliste, nie geraten. Die Beschreibung nennt die Grenze: Logikfunktion
  und ETS-Parameter sind nicht bekannt.
- **Optional Live-Telegramme** (`include_telegrams`): `probe_auth.ha_knx_telegrams` ruft `knx/query_telegrams` auf
  (steht seit ADR-0028 in der Allowlist, sie wächst nicht): je GA eine Abfrage mit `destinations`, `limit` 5 und
  `start_time` = jetzt − 10 Tage über eine Verbindung, höchstens 6 GAs und 30 Telegramme, Werte auf 80 Zeichen
  gekürzt und über `ha_redact` geschwärzt. Das Konto kommt nur über `_pick_ha_account` (Opt-in „Zum Auslesen
  verwenden“, L3).
- **Telegramme werden nie im Graphen und in keiner eigenen Tabelle gespeichert**; sie leben nur im Rückgabewert. Als
  Teil eines Chat-Ergebnisses landen sie wie die Ergebnisse von `get_ha_logbook`/`get_ha_history` in der Chat-Historie
  (`tool`-Nachricht); das ist hier ausdrücklich so entschieden und kein Widerspruch zu ADR-0028.
- **Sichtbarkeit:** Der HA-Befehl ist admin-only, der Assistent ruft ihn mit dem Token des Opt-in-Kontos auf. Telegramm-
  Werte sind dadurch auch für Member und MCP-Clients sichtbar, wie die HA-Live-Werkzeuge schon heute.
- `knx_graph.py` bleibt rein; `tools.py` importiert es nur für `collapse_channels`. Die Grenze zu `set_switch` und
  `switch_admin` ist unberührt: nichts hier schaltet.

## Konsequenzen
- Die Fähigkeitsgrenze des Modells wächst um ein lesendes Werkzeug (Constitution K1, L2, L3 nachgezogen).
- Die Form von `knx/query_telegrams` ist aus dem HA-Quellcode 2026.11.3 belegt, aber noch nicht live abgenommen
  (`knx_probe_dump.py --telegrams <GA>`); der Parser ist formtolerant.
- Neue Version des Graphen beim nächsten Scan (Kanäle ohne Eintrag im Gerät, schärfere Rollen); ältere Versionen
  bleiben unverändert.
