# ADR-0031: KNX-Kapitel nach Räumen, Gruppenpfad und Adressstil im Graphen

- **Status:** Akzeptiert, ergänzt ADR-0028 und ADR-0030
- **Datum:** 2026-11-30

## Kontext
Die Doku soll pro Raum zeigen, was Taster, Präsenzmelder, Logikbausteine und Automationen schalten (#275). Der Raum ist
der Ort der **Wirkung**, nicht der Ort des Aktors (der sitzt im Verteiler). Für Gruppenadressen ohne Raum braucht es die
Mittelgruppe (bei uns das Geschoss); das ETS-Projekt liefert sie in `group_ranges`, der Graph speicherte sie bisher
nicht (Positivliste, ADR-0028).

## Entscheidung
- **Positivliste erweitert** um `attrs.groupPath` an GA-Knoten (Namen der Gruppenbereiche von oben nach unten, über
  `_label`; nicht `comment`, `address_start`, `address_end`) und `meta.groupAddressStyle` (`info.group_address_style`).
  Die GAs werden über die Liste `group_addresses` jedes Bereichs zugeordnet, nicht über Schlüssel oder Adresse. Fehlendes
  oder fehlerhaftes `group_ranges` (kein dict, Name leer, GA in zwei Bereichen, Tiefe über 8) ergibt kein Attribut und
  keinen Abbruch. Der Inhalts-Hash ändert sich einmalig. Kein neuer HA-Befehl: `group_ranges` kommt schon mit
  `knx/get_knx_project`.
- **Raum (Wirkort) in fester Reihenfolge** (`knx_rooms.py`, rein): (1) ETS-Funktion → Raum, nur wenn `attrs.kind == "room"`
  (Verteiler, Geschoss, Gebäude zählen nicht; widersprüchliche Räume: nicht raten); (2) Präfix `NNN_` des GA-Namens ↔
  ETS-Raum `NNN - Name` mit derselben 2-3-stelligen Nummer (Textvergleich; doppelte Nummer: nicht raten); (3) HA-Bereich
  (später, eigenes ADR); (4) Mittelgruppe, nur bei genau zwei Ebenen **und** `ThreeLevel`, sonst „Zentral“.
  **`installed_in` (Einbauort) bestimmt nie den Wirkort**; das Kapitel zeigt ihn getrennt als „verbaut in …“.
- **Übersicht `knx-verknuepfungen` plus ein Kapitel je ETS-Geschoss** (`knx_doc.py`, rein), immer Renderer-Ausgabe, nie
  LLM-Text, auch bei `use_llm`. Ein einziges Kapitel brach mit dem echten Projekt (835 GAs, rund 135 000 Zeichen) nach
  einem Drittel der Räume an der Grenze ab. Das Geschoss eines Raums kommt aus der ETS-Gebäudestruktur; Mittelgruppen,
  „Zentral“ und Räume ohne Geschoss stehen in `knx-zentral-und-uebergreifend`. Die Übersicht hält die Logikbausteine und
  die übrigen Notizen, jede Notiz steht genau einmal. Notizen immer geschwärzt (`apply_notes`), da Mitglieder die Kapitel
  lesen; Markdown-Zeichen und HTML in Namen und Notizen werden entschärft; Obergrenze 60 000 Zeichen je Kapitel, Kürzung
  zwischen Einträgen mit Hinweiszeile.
- **„Verknüpfungen neu einlesen“ erzeugt die KNX-Kapitel immer neu**, sobald ein Graph gespeichert ist (auch bei unverändertem
  Graphen oder nicht erreichbarem HA), weil Notizen nicht zum Hash gehören. Eine Doku-Version entsteht nur bei geändertem
  Text. `PUT /api/knx/notes` erzeugt das Kapitel nicht (kein Warten auf die Generierungssperre). 409 auch während der
  Generierung.

## Konsequenzen
- Keine Raumangabe aus dem Aktor; ein Verteiler-Eintrag einer ETS-Funktion wird ignoriert.
- Ein Reviewer erkennt einen Verstoß an `installed_in` in `knx_rooms.py`, an `comment`/Adressgrenzen im Graphen oder an
  einem LLM-Aufruf im KNX-Kapitel.
