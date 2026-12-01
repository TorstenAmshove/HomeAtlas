# ADR-0032: HA-Bereich der Entität als Raumquelle im KNX-Graphen

- **Status:** Akzeptiert, ergänzt ADR-0028 und ADR-0031
- **Datum:** 2026-12-01

## Kontext
ADR-0031 legt vier Quellen für den Raum (Wirkort) einer Gruppenadresse fest und lässt Stufe 3, den Home-Assistant-Bereich
der Entität, offen: Der Graph kennt keine Bereiche, und HomeAtlas liest sie nicht (#292). Ohne diese Stufe landen GAs ohne
ETS-Funktion und ohne Raumnummer im Namen in der Mittelgruppe oder unter „Zentral“, obwohl der Owner in HA den Bereich
der Entität gepflegt hat.

An der Live-Instanz geprüft (2026-12-01, nur Feldnamen und Anzahlen): `config/area_registry/list` liefert je Bereich
`area_id`, `name`, `floor_id` (dazu u. a. `aliases`, `icon`, `picture`); `config/device_registry/list` je Gerät `id`, `area_id`;
`config/entity_registry/list` je Entität `area_id`, `device_id`. 36 Bereiche, 192 Geräte. Von 284 an GAs gebundenen
KNX-Entitäten haben 267 einen Bereich direkt, 17 keinen; keine hängt an einem HA-Gerät. Von 77 GAs ohne Raum aus ETS-Funktion
oder Präfix bekommen 17 einen Bereich (die übrigen 60 die Mittelgruppe), keine GA hat widersprüchliche Bereiche.

## Entscheidung
- **Zwei weitere lesende WebSocket-Befehle**: `config/area_registry/list` und `config/device_registry/list`, in derselben
  ersten Runde wie `config/entity_registry/list`. Schreibende Registry-Befehle (`.../update`, `.../create`, `.../delete`)
  bleiben gesperrt; `config/floor_registry/list` wird nicht gelesen (das Geschoss kommt weiter aus der ETS).
- **Bereich wie in HA**: der Bereich an der Entität, sonst der Bereich ihres HA-Geräts. Nur die Zuordnungen
  `area_id → Name` und `Geräte-id → area_id` verlassen `probe_auth.py`, keine Registry-Zeilen.
- **Positivliste erweitert** um `attrs.area` (Name über `_label`, also geschwärzt) und `attrs.areaId` an an GAs gebundenen
  HA-Entitäten. Keine Geräteknoten, keine Bereiche an ETS-Geräten, keine Registry-Rohdaten. Der Inhalts-Hash ändert sich
  einmalig.
- **Stufe 3 in `knx_rooms.py`**: Greift nur, wenn ETS-Funktion und Präfix keinen Raum ergeben, und vor der Mittelgruppe.
  Es zählen die Bereiche aller an die GA gebundenen Entitäten; Entitäten ohne Bereich zählen nicht. Genau ein Bereich →
  Quelle „HA-Bereich“; verschiedene Bereiche → nicht raten, die nächste Quelle gilt.
- **Gleicher Raum in ETS und HA**: Der Bereich landet im ETS-Raum, dessen Name ohne Nummer (`102 - Wohnzimmer` →
  `Wohnzimmer`) ihm exakt gleicht (ohne Groß-/Kleinschreibung), wenn genau ein Raum passt. Sonst (keiner, mehrere, z. B.
  „Bad“ in zwei Geschossen) ein eigener Abschnitt „<Bereich> (HA)“ im Kapitel `knx-zentral-und-uebergreifend`; das
  HA-Geschoss wird nicht einem ETS-Geschoss zugeordnet. Keine Ähnlichkeitssuche.
- **Fehlende Daten sind kein Fehler**: Ein Lesefehler bei Bereichen oder Geräten ist eine Scan-Warnung, der übrige Graph
  wird gelesen (ohne Bereiche bzw. nur mit den Bereichen direkt an der Entität). Ältere Graph-Versionen ohne `area` fallen
  auf die nächste Quelle.

## Konsequenzen
- Einbauort und Wirkort bleiben getrennt: Gelesen wird nur von der HA-Entität zu ihrem Bereich, nie von einem ETS-Gerät
  oder `installed_in`. Ein Aktor zählt nur dann, wenn jemand ihn in HA als Gerät angelegt hat, und auch dann nur für die
  Entitäten dieses HA-Geräts.
- Ein Bereich, den der Owner selbst „Schaltschrank“ nennt und einer Licht-Entität gibt, erscheint als „Schaltschrank (HA)“,
  nie als der ETS-Verteiler (der ist kein Raum, `kind != "room"`).
- Ein Reviewer erkennt einen Verstoß an einem Bereich an einem Nicht-Entitäts-Knoten, an Registry-Feldern außer `area_id`,
  `name`, `id` im Graphen oder an einem `config/*_registry/*`-Befehl außer `list` in der Allowlist.
