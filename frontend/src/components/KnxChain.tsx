import type { KeyboardEvent } from "react";
import type { KnxChain, KnxChainEdge, KnxChainKind, KnxChainNode } from "../lib/api";

/**
 * Layered SVG of the chain around one KNX/HA object (#277). Own code in the style of the network plan, no
 * library: the server already decided columns (`layer`) and row order, this only draws. Edge kinds differ by
 * line pattern AND a text label (never colour alone); `derived` ("can send") is the only dashed edge and is
 * deliberately neutral, never the "bad" colour.
 */

const BOX_W = 180;
const BOX_H = 46;
const COL_GAP = 110;
const ROW_GAP = 16;
const PAD = 16;

export const KIND_LABEL: Record<KnxChainKind, string> = {
  schaltet: "schaltet", liest: "liest (Status)", loest_aus: "löst aus", bedingung: "Bedingung", enthaelt: "enthält/bedient",
};
const KIND_STYLE: Record<KnxChainKind, { dash?: string; width: number }> = {
  schaltet: { width: 1.8 },
  liest: { dash: "1.5 4", width: 2 },
  loest_aus: { dash: "9 3 2 3", width: 1.8 },
  bedingung: { width: 4.5 },
  enthaelt: { width: 1 },
};
const TYPE_LABEL: Record<string, string> = {
  channel: "Kanal", logic: "Logik", automation: "Automation", script: "Skript", scene: "Szene", ga: "GA",
  ha_entity: "Entität", group: "Gruppe", dashboard: "Dashboard",
};
const UNKNOWN_LABEL = /\?[:\s)]/;

function clip(text: string, max: number) {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

function describe(n: KnxChainNode): string {
  const lines = [`${TYPE_LABEL[n.type] ?? n.type}: ${n.summary || n.label}`];
  if (n.address) lines.push(`Adresse ${n.address}`);
  if (n.entityId) lines.push(n.entityId);
  if (n.area) lines.push(`Bereich ${n.area}`);
  if (n.enabled === false) lines.push("deaktiviert");
  if (UNKNOWN_LABEL.test(n.label) || UNKNOWN_LABEL.test(n.summary)) {
    lines.push("Bezeichnung steht nicht im ETS-Projekt, KO-Nummer in Klammern");
  }
  if (n.note) lines.push(`Notiz: ${n.note}`);
  return lines.join("\n");
}

export default function KnxChainView({ chain, onSelect }: { chain: KnxChain; onSelect: (id: string) => void }) {
  const layers = [...new Set(chain.nodes.map((n) => n.layer))].sort((a, b) => a - b);
  const minLayer = layers[0] ?? 0;
  const maxRows = Math.max(1, ...layers.map((l) => chain.nodes.filter((n) => n.layer === l).length + (chain.hidden.some((h) => h.layer === l) ? 1 : 0)));
  const pos = new Map<string, { x: number; y: number }>();
  for (const n of chain.nodes) {
    pos.set(n.id, { x: PAD + (n.layer - minLayer) * (BOX_W + COL_GAP), y: PAD + n.row * (BOX_H + ROW_GAP) });
  }
  const width = PAD * 2 + (Math.max(...layers, 0) - minLayer + 1) * BOX_W + (Math.max(...layers, 0) - minLayer) * COL_GAP;
  const height = PAD * 2 + maxRows * BOX_H + (maxRows - 1) * ROW_GAP;

  function edgePath(e: KnxChainEdge) {
    const a = pos.get(e.src), b = pos.get(e.dst);
    if (!a || !b) return null;
    if (a.x === b.x) { // same column: an arc out to the right, never through the boxes
      const x = a.x + BOX_W, y1 = a.y + BOX_H / 2, y2 = b.y + BOX_H / 2, bulge = x + COL_GAP / 2;
      return { d: `M${x},${y1} C${bulge},${y1} ${bulge},${y2} ${x},${y2}`, lx: x + COL_GAP * 0.4, ly: (y1 + y2) / 2 };
    }
    const forward = a.x < b.x;
    const x1 = forward ? a.x + BOX_W : a.x, y1 = a.y + BOX_H / 2;
    const x2 = forward ? b.x : b.x + BOX_W, y2 = b.y + BOX_H / 2;
    const mx = (x1 + x2) / 2;
    return { d: `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`, lx: mx, ly: (y1 + y2) / 2 };
  }

  function key(e: KeyboardEvent, id: string) {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect(id); }
  }

  const used = [...new Set(chain.edges.map((e) => e.kind))];
  return (
    <div className="knx-chain-wrap">
      <div className="plan-canvas">
        <div className="plan-canvas-inner" style={{ minWidth: Math.min(width, 900) }}>
          <svg className="knx-chain" viewBox={`0 0 ${width} ${height}`} role="group" aria-label="Verknüpfungskette">
            <defs>
              <marker id="knx-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
                <path d="M0,0 L8,4 L0,8 z" className="knx-arrow" />
              </marker>
            </defs>
            {chain.edges.map((e, i) => {
              const p = edgePath(e);
              if (!p) return null;
              const st = KIND_STYLE[e.kind];
              const dash = e.derived ? "6 4" : st.dash;
              const label = e.derived ? "kann senden" : KIND_LABEL[e.kind];
              return (
                <g key={i} className={`knx-edge knx-edge-${e.kind}${e.derived ? " derived" : ""}`}>
                  <title>{e.derived ? "Abgeleitet: dieses Gerät kann auf der GA senden (kein Fehler)" : KIND_LABEL[e.kind]}</title>
                  <path d={p.d} fill="none" strokeWidth={st.width} strokeDasharray={dash} markerEnd="url(#knx-arrow)" />
                  {e.kind === "bedingung" && <path d={p.d} fill="none" strokeWidth={1.5} className="knx-edge-inner" />}
                  <text x={p.lx} y={p.ly - 4} textAnchor="middle" className="knx-edge-label">
                    {label}{e.kos > 1 ? ` · ${e.kos} KOs` : ""}
                  </text>
                </g>
              );
            })}
            {chain.nodes.map((n) => {
              const p = pos.get(n.id)!;
              const unknown = UNKNOWN_LABEL.test(n.label) || UNKNOWN_LABEL.test(n.summary);
              return (
                <g key={n.id} data-node-id={n.id} role="button" tabIndex={0} aria-label={describe(n).replace(/\n/g, ", ")}
                  className={`knx-node knx-node-${n.type}${n.id === chain.center ? " center" : ""}${n.enabled === false ? " off" : ""}`}
                  transform={`translate(${p.x},${p.y})`} onClick={() => onSelect(n.id)} onKeyDown={(e) => key(e, n.id)}>
                  <title>{describe(n)}</title>
                  <rect width={BOX_W} height={BOX_H} rx={8} />
                  <text x={8} y={16} className="knx-node-type">{TYPE_LABEL[n.type] ?? n.type}{n.note ? " · Notiz" : ""}{unknown ? " · ?" : ""}</text>
                  <text x={8} y={34} className="knx-node-label">{clip(n.summary || n.label, 26)}</text>
                </g>
              );
            })}
            {chain.hidden.map((h) => {
              const rows = chain.nodes.filter((n) => n.layer === h.layer).length;
              return (
                <text key={h.layer} className="knx-more"
                  x={PAD + (h.layer - minLayer) * (BOX_W + COL_GAP) + BOX_W / 2} textAnchor="middle"
                  y={PAD + rows * (BOX_H + ROW_GAP) + 24}>
                  + {h.count} weitere
                </text>
              );
            })}
          </svg>
        </div>
      </div>
      <p className="geraete-quiet plan-scroll-hint">Seitlich wischen, um die ganze Kette zu sehen.</p>
      <ul className="knx-legend" aria-label="Legende">
        {(used.length ? used : (Object.keys(KIND_LABEL) as KnxChainKind[])).map((k) => (
          <li key={k}>
            <svg width="44" height="10" aria-hidden="true">
              <line x1="0" y1="5" x2="44" y2="5" strokeWidth={KIND_STYLE[k].width} strokeDasharray={KIND_STYLE[k].dash} className="knx-legend-line" />
            </svg> {KIND_LABEL[k]}
          </li>
        ))}
        {chain.edges.some((e) => e.derived) && (
          <li><svg width="44" height="10" aria-hidden="true"><line x1="0" y1="5" x2="44" y2="5" strokeWidth={1.8} strokeDasharray="6 4" className="knx-legend-line" /></svg> kann senden (abgeleitet)</li>
        )}
      </ul>
      <div className="knx-chain-list">
        {layers.map((l) => (
          <section key={l}>
            <h3 className="geraete-quiet">{l === 0 ? "Gewähltes Objekt" : l < 0 ? `Davor (${-l})` : `Danach (${l})`}</h3>
            <ul>
              {chain.nodes.filter((n) => n.layer === l).map((n) => (
                <li key={n.id}>
                  <button type="button" className="knx-link" onClick={() => onSelect(n.id)} title={describe(n)}>
                    {TYPE_LABEL[n.type] ?? n.type}: {n.summary || n.label}
                  </button>
                  {n.note && <span className="net-row-sub"> – {n.note}</span>}
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </div>
  );
}
