# ADR-0033: Auffälligkeiten im KNX-Graphen quittieren

- **Status:** Akzeptiert, ergänzt ADR-0028, ADR-0029 und ADR-0030
- **Datum:** 2026-12-01

## Kontext
Verbindet der Graph (ADR-0028) KNX und Home Assistant, lassen sich Fehler und Altlasten erkennen, die heute niemand
sieht: Gruppenadressen ohne Kommunikationsobjekt, mehrere Sender auf einer Status-GA, HA-Bindungen ohne KNX-Gegenstelle
(#276). Ein Admin muss gewollte Fälle mit Begründung quittieren können; ändert sich die Ursache, soll der Punkt wieder
auftauchen.

## Entscheidung
- **Berechnen beim Aufbau.** `knx_findings.compute(graph)` ist rein (kein Netz, keine DB, nur `knx_rooms` als Import)
  und läuft auf dem KO-genauen gespeicherten Graphen. `pipeline.read_knx_graph` speichert das Ergebnis in
  `knxGraphVersions.findingsJson`. Eine Version ohne gespeicherte Auffälligkeiten (vor #276) rechnet beim Lesen neu.
- **Hash-Vertrag von ADR-0028 umfasst die Auffälligkeiten.** Eine geänderte Regel erzeugt eine neue Version, auch
  bei gleichem Graphen. Das Attribut `koCount` an GA-Knoten gehört ebenfalls dazu (einmalig eine neue Version).
- **Sieben Arten** mit Schwere `warnung`/`hinweis`/`info`: mehrere Sender auf Status-GA (nur sichere Sender zählen,
  „kann senden“ nur im Detail), GA ohne KO, HA ohne Gegenstelle, Schalt-GA ohne Sender, Sender unklar,
  Raumabweichung (nur ETS-Funktion/GA-Präfix gegen HA-Bereich; eine Auffälligkeit je Paar aus ETS-Raum und
  HA-Bereich, nicht je GA: an der Live-Instanz ergab „je GA“ 115 Meldungen, davon rund 100 nur Namensunterschiede wie
  „Badezimmer“/„Bad“; je Paar sind es 13, eine Quittierung deckt ein Paar ab), GA-Präfix ohne ETS-Raum.
- **Fingerabdruck nur aus stabilen IDs** (`ga:`, Container des Sender-KOs, `room:`, `ent:`, `area:`), nie aus Labels.
- **Quittierungen in eigener Tabelle `knxFindingAcks`** (Schlüssel `<art>|<subjekt>`, Fingerabdruck, Begründung
  1–500 Zeichen, Admin, Zeit), nicht im Graph-JSON und nicht im Hash. Gleicher Fingerabdruck = quittiert, anderer =
  offen und „wiederbelebt“ (alte Begründung wird mitgeliefert). Verschwindet die Auffälligkeit, bleibt die
  Quittierung und gilt wieder bei gleichem Fingerabdruck.
- **Rechte:** Lesen alle Rollen (`GET /api/knx/findings`), Begründungen für Nicht-Admins geschwärzt
  (`knx_graph.redact_note`); wer quittiert hat (`ackedBy`) und wann, sehen alle Rollen bewusst im Klartext (kein
  Geheimnis, ordnet die Begründung ein); quittieren und aufheben nur Admin (`require_admin`). Es wird nichts in HA oder KNX
  geändert.
- **Assistent/MCP** (Teil 2 von #276) liest die Auffälligkeiten als zweites Lesewerkzeug über `db` und
  `knx_findings.merge`, mit immer geschwärzter Begründung; kein Quellmodul-Import.

## Konsequenzen
- Schwellen und Status-Erkennung per Name sind Annahmen und nach der Live-Abnahme nachzuschärfen.
- Reviewer erkennen einen Verstoß an Quittierungen im Graph-JSON/Hash, an Quittier-Routen ohne `require_admin`
  oder an Labels im Fingerabdruck.
