import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, type KnxChainResult } from "../../lib/api";
import KnxChainView from "../../components/KnxChain";
import { Skeleton } from "../../components/Skeleton";
import { useUrlState } from "../../lib/useUrlState";
import "./geraete.css";

/**
 * "Verknüpfungen" tab (area "Geräte"): the chain around ONE object (entity, GA, device, automation, ETS function),
 * never the whole house (#277). Search, node and depth live in the URL (`q`, `node`, `tiefe`). The server does the
 * traversal (`GET /api/knx/chain`, same entry point and depth as the assistant); an ambiguous query shows
 * candidates instead of a guess. Clicking a node re-centres the chain on it.
 */
const DEPTHS = ["1", "2", "3", "4"];

export default function KnxLinksPage() {
  const [q, setQ] = useUrlState("q");
  const [node, setNode] = useUrlState("node");
  const [depthRaw, setDepth] = useUrlState("tiefe", "2");
  const depth = DEPTHS.includes(depthRaw) ? depthRaw : "2";
  const [input, setInput] = useState(q);
  const [result, setResult] = useState<KnxChainResult | null>(null);
  const [error, setError] = useState("");
  const seq = useRef(0);

  useEffect(() => {
    if (!q.trim() && !node) { setResult(null); setError(""); return; }
    const mine = ++seq.current;
    setResult(null);
    api.getKnxChain({ query: q, nodeId: node, depth })
      .then((r) => { if (mine === seq.current) { setResult(r); setError(""); } })
      .catch((e) => {
        if (mine !== seq.current) return;
        setResult({ available: true, found: false, query: node || q });
        setError(e instanceof Error && !/404/.test(e.message) ? e.message : "");
      });
  }, [q, node, depth]);

  function submit(e: FormEvent) {
    e.preventDefault();
    setNode("", { push: true });
    setQ(input.trim(), { push: true });
  }

  function select(id: string) { setNode(id, { push: true }); }

  const chain = result && result.available && result.found && "center" in result ? result : null;
  return (
    <div className="geraete-page">
      <form className="knx-search" onSubmit={submit} role="search">
        <input type="search" value={input} onChange={(e) => setInput(e.target.value)} maxLength={200}
          placeholder="Entität, Gruppenadresse, Gerät, Automation oder Funktion" aria-label="Objekt suchen" />
        <label className="geraete-quiet">Tiefe{" "}
          <select value={depth} onChange={(e) => setDepth(e.target.value)} aria-label="Tiefe">
            {DEPTHS.map((d) => <option key={d} value={d}>{d}</option>)}
          </select>
        </label>
        <button type="submit" className="geraete-btn primary">Suchen</button>
      </form>
      {error && <p className="geraete-quiet" role="alert">{error}</p>}
      {!q.trim() && !node && <p className="geraete-quiet">Suche ein Objekt, um die Kette darum zu sehen: wer es schaltet, was es schaltet und wer den Status liest.</p>}
      {(q.trim() || node) && !result && !error && <Skeleton />}
      {result && !result.available && <p className="geraete-quiet">Es liegt noch kein KNX-Verknüpfungsgraph vor. Er entsteht beim nächsten Scan, wenn Home Assistant mit KNX angebunden ist.</p>}
      {result && result.available && !result.found && <p className="geraete-quiet">Nichts gefunden für „{result.query}“.</p>}
      {result && result.available && result.found && "candidates" in result && (
        <div>
          <p className="geraete-quiet">{result.note ?? `${result.total} Treffer, bitte eines wählen:`}</p>
          <ul className="knx-cands">
            {result.candidates.map((c) => (
              <li key={c.nodeId}><button type="button" className="knx-cand" onClick={() => select(c.nodeId)}>{c.label} <span className="geraete-quiet">({c.typ})</span></button></li>
            ))}
          </ul>
        </div>
      )}
      {chain && (
        <>
          {chain.hinweis && <p className="geraete-quiet">{chain.hinweis}</p>}
          {chain.truncated && <p className="geraete-quiet">Die Kette ist gekürzt, erhöhe die Tiefe nicht weiter oder wähle einen Knoten.</p>}
          <KnxChainView chain={chain} onSelect={select} />
        </>
      )}
    </div>
  );
}
