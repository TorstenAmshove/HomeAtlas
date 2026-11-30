import { useEffect, useState } from "react";
import { api, type KnxGraphNode, type KnxNotes, type KnxRefreshResult } from "../lib/api";

/**
 * "Manuelle Notizen zu Logikbausteinen" and the button "Verknüpfungen neu einlesen" (admin only; the backend
 * enforces it as well). Below the chapter "KNX & Verknüpfungen".
 *
 * The text fields are filled from `GET /api/knx/notes` (the admin gets the stored original there) and NEVER from
 * `attrs.note` of the graph, which is redacted: saving that would overwrite the original with the redacted text.
 * From the graph only the nodes and what identifies them are used.
 */

const MAX = 1000;

export default function KnxNotesPanel({ onRefreshed }: { onRefreshed: () => Promise<void> }) {
  const [logic, setLogic] = useState<{ node: KnxGraphNode; where: string }[] | null>(null);
  const [notes, setNotes] = useState<KnxNotes>({});
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [loadError, setLoadError] = useState("");
  const [savingId, setSavingId] = useState("");
  const [saved, setSaved] = useState("");
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [result, setResult] = useState<KnxRefreshResult | null>(null);

  async function load() {
    try {
      const [graph, stored] = await Promise.all([api.getKnxGraph(), api.getKnxNotes()]);
      // The device of a logic block and its address come from the `contains` edge of the device node.
      const byId = new Map(graph.nodes.map((n) => [n.id, n]));
      const parent = new Map<string, KnxGraphNode>();
      for (const e of graph.edges) {
        const src = byId.get(e.src);
        if (e.type === "contains" && src?.type === "device") parent.set(e.dst, src);
      }
      const rows = graph.nodes
        .filter((n) => n.type === "logic")
        .map((node) => {
          const device = parent.get(node.id);
          // Several blocks share the name "Logik": device and address tell them apart; without a device the id.
          const where = device ? `${device.label}, ${String(device.attrs.address ?? device.id)}` : node.id;
          return { node, where };
        })
        .sort((a, b) => a.where.localeCompare(b.where, "de") || a.node.id.localeCompare(b.node.id));
      setLogic(rows);
      setNotes(stored);
      setDrafts(Object.fromEntries(Object.entries(stored).map(([id, v]) => [id, v.note])));
      setLoadError("");
    } catch (e) {
      setLoadError(e instanceof Error ? e.message : "Notizen konnten nicht geladen werden.");
      setLogic([]);
    }
  }

  useEffect(() => { void load(); }, []);

  async function save(nodeId: string) {
    setSavingId(nodeId);
    setError("");
    setSaved("");
    try {
      const out = await api.setKnxNote(nodeId, drafts[nodeId] ?? "");
      setNotes((prev) => {
        const next = { ...prev };
        if (out.note) next[nodeId] = { note: out.note, orphaned: prev[nodeId]?.orphaned ?? false };
        else delete next[nodeId];
        return next;
      });
      setDrafts((prev) => ({ ...prev, [nodeId]: out.note }));
      setSaved(nodeId);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Speichern fehlgeschlagen.");
    } finally {
      setSavingId("");
    }
  }

  async function refresh() {
    setRefreshing(true);
    setError("");
    setResult(null);
    try {
      setResult(await api.refreshKnx());
      await onRefreshed();
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Neu einlesen fehlgeschlagen.");
    } finally {
      setRefreshing(false);
    }
  }

  const orphans = Object.entries(notes).filter(([, v]) => v.orphaned);

  function field(id: string, label: string, where: string, orphaned: boolean) {
    const value = drafts[id] ?? "";
    const dirty = value !== (notes[id]?.note ?? "");
    return (
      <li key={id} className="knx-note">
        <label>
          <strong>{label}</strong> <span className="muted">({where}{orphaned ? ", verwaist" : ""})</span>
          <textarea className="docs-textarea" style={{ minHeight: 70 }} maxLength={MAX * 5} value={value}
                    aria-label={`Manuelle Notiz zu ${label} (${where})`}
                    placeholder="z. B. UND aus Präsenz und Dämmerung, 5 min Nachlauf"
                    onChange={(e) => { setSaved(""); setDrafts((prev) => ({ ...prev, [id]: e.target.value })); }} />
        </label>
        <div className="row">
          <button className="small" disabled={!dirty || savingId === id} onClick={() => void save(id)}>
            {value.trim() === "" && notes[id] ? "Notiz löschen" : "Speichern"}
          </button>
          <span className="muted">{value.length}/{MAX}</span>
          {saved === id && <span role="status">Gespeichert. Im Chat sofort sichtbar, im Kapitel nach „Verknüpfungen neu einlesen“ oder dem nächsten Scan.</span>}
        </div>
      </li>
    );
  }

  return (
    <section className="docs-notes" aria-label="Manuelle Notizen zu Logikbausteinen">
      <div className="docs-notes-head">
        <h2>Manuelle Notizen zu Logikbausteinen</h2>
        <button className="secondary small" onClick={() => void refresh()} disabled={refreshing}>
          {refreshing ? "Liest ein …" : "Verknüpfungen neu einlesen"}
        </button>
      </div>
      {refreshing && (
        <p role="status" className="muted docs-hint">
          Das Einlesen läuft und kann etwa eine halbe Minute dauern. Bitte die Seite nicht verlassen.
        </p>
      )}
      <p className="muted docs-hint">
        Beschreibe, was ein Logikbaustein tut. Die Notiz steht in dieser Doku und im Assistenten, und kein Scan
        überschreibt sie. <strong>Keine Passwörter eintragen:</strong> Notizen sind für Mitglieder und den Assistenten
        sichtbar, und die Schwärzung kennt nur bekannte Muster.
      </p>
      {error && <p role="alert" className="error">{error}</p>}
      {loadError && <p role="alert" className="error">{loadError}</p>}
      {result && (
        <div role="status" className="docs-hint">
          {!result.available
            ? "Home Assistant war nicht erreichbar oder liefert kein ETS-Projekt. Das Kapitel wurde mit dem gespeicherten Stand neu erzeugt."
            : result.changed ? "Neue Version der Verknüpfungen eingelesen." : "Keine Änderung an den Verknüpfungen. Das Kapitel ist aktuell."}
          {result.warnings.length > 0 && <ul>{result.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
        </div>
      )}
      {logic === null ? <p className="muted">Lädt …</p> : logic.length === 0 && !loadError ? (
        <p className="muted docs-hint">Im aktuellen Stand gibt es keine Logikbausteine.</p>
      ) : (
        <ul className="knx-notes" style={{ listStyle: "none", padding: 0 }}>
          {logic.map((r) => field(r.node.id, r.node.label, r.where, false))}
        </ul>
      )}
      {orphans.length > 0 && (
        <>
          <h3>Notizen ohne Knoten</h3>
          <p className="muted docs-hint">
            Diese Notizen gehören zu Knoten, die es im aktuellen Stand nicht mehr gibt (z. B. nach einer Änderung in
            der ETS). Sie bleiben erhalten; leerer Text löscht sie.
          </p>
          <ul className="knx-notes" style={{ listStyle: "none", padding: 0 }}>
            {orphans.map(([id]) => field(id, id, "Knoten nicht mehr vorhanden", true))}
          </ul>
        </>
      )}
    </section>
  );
}
