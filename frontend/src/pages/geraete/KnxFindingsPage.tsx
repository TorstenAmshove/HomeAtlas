import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../../App";
import { api, type KnxFinding, type KnxFindings } from "../../lib/api";
import ConfirmDialog from "../../components/ConfirmDialog";
import { Skeleton } from "../../components/Skeleton";
import "./geraete.css";

/**
 * "KNX" tab (area "Geräte"): findings computed from the stored KNX/HA graph (ADR-0033). Everyone
 * reads; only admins acknowledge (with a reason) or withdraw -- `require_admin` on the backend is
 * the enforcement, hiding the buttons here is only display. A revived finding (its cause changed
 * after it was acknowledged) is shown with the old reason.
 */

const KIND_LABELS: Record<string, string> = {
  mehrere_sender_status: "Mehrere Sender auf Status-GA",
  ga_ohne_ko: "GA ohne Kommunikationsobjekt",
  ha_ohne_gegenstelle: "HA-Bindung ohne KNX-Gegenstelle",
  schalt_ga_ohne_sender: "Schalt-GA ohne KNX-Sender",
  sender_unklar: "Sender unklar",
  raum_abweichung: "Raum laut ETS ≠ HA-Bereich",
  praefix_ohne_raum: "GA-Präfix ohne ETS-Raum",
};
const SEVERITY_LABELS = { warnung: "Warnung", hinweis: "Hinweis", info: "Info" } as const;

export default function KnxFindingsPage() {
  const { isAdmin } = useAuth();
  const [status, setStatus] = useState<"open" | "acknowledged">("open");
  const [kind, setKind] = useState("");
  const [data, setData] = useState<KnxFindings | null>(null);
  const [error, setError] = useState("");
  const [target, setTarget] = useState<KnxFinding | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [dialogError, setDialogError] = useState("");
  const [withdrawing, setWithdrawing] = useState<string | null>(null);
  // Only the newest request may set the list: a slower answer for a filter the user already left
  // must not overwrite the one that matches the current filter.
  const requestSeq = useRef(0);

  const load = useCallback(() => {
    const seq = ++requestSeq.current;
    api.getKnxFindings(status, kind || undefined)
      .then((result) => { if (seq === requestSeq.current) { setData(result); setError(""); } })
      .catch((e) => { if (seq === requestSeq.current) setError(e instanceof Error ? e.message : String(e)); });
  }, [status, kind]);
  useEffect(load, [load]);

  async function acknowledge() {
    if (!target) return;
    if (!reason.trim()) { setDialogError("Bitte eine Begründung angeben."); return; }
    setBusy(true);
    try {
      await api.ackKnxFinding(target.key, reason.trim());
      setTarget(null); setReason(""); setDialogError(""); load();
    } catch (e) {
      // Keep the dialog (and the typed reason) open and show the error where the user is looking.
      setDialogError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function withdraw(item: KnxFinding) {
    if (withdrawing) return; // a double click would send a second DELETE that answers 404
    setWithdrawing(item.key);
    try { await api.unackKnxFinding(item.key); load(); }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setWithdrawing(null); }
  }

  if (data === null && !error) {
    return (
      <div className="geraete-page" role="status">
        <span className="visually-hidden">Wird geladen …</span>
        <Skeleton width="60%" height={12} />
      </div>
    );
  }
  if (data && !data.available) {
    return (
      <div className="geraete-page">
        <div className="geraete-empty">
          <h2>Noch kein Verknüpfungsgraph</h2>
          <p>Noch kein Verknüpfungsgraph – er entsteht beim Scan.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="geraete-page">
      {error && <div className="notice error" role="alert">{error}</div>}
      {data && (
        <>
          <div className="geraete-actions">
            <button type="button" className={`geraete-btn${status === "open" ? " primary" : ""}`}
                    aria-pressed={status === "open"} onClick={() => setStatus("open")}>
              Offen ({data.counts.open})
            </button>
            <button type="button" className={`geraete-btn${status === "acknowledged" ? " primary" : ""}`}
                    aria-pressed={status === "acknowledged"} onClick={() => setStatus("acknowledged")}>
              Quittiert ({data.counts.acknowledged})
            </button>
            <select value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Nach Art filtern">
              {/* counts.byKind counts open findings only, so the numbers are shown in "Offen" only */}
              <option value="">Alle Arten</option>
              {Object.entries(KIND_LABELS).map(([id, label]) => (
                <option key={id} value={id}>{label}{status === "open" && data.counts.byKind[id] ? ` (${data.counts.byKind[id]})` : ""}</option>
              ))}
            </select>
            <Link className="geraete-btn" to="/dokumentation/knx-verknuepfungen">Zum KNX-Kapitel</Link>
          </div>
          {data.items.length === 0 ? (
            <div className="geraete-empty">
              <h2>{status === "open" ? "Keine offenen Auffälligkeiten" : "Nichts quittiert"}</h2>
            </div>
          ) : (
            <ul className="plan-list">
              {data.items.map((item) => (
                <li key={item.key} className="net-row">
                  <div className="net-row-main">
                    <div className="net-row-name">
                      {item.title}
                      <span className="geraete-chip" style={{ marginLeft: 8 }}>{SEVERITY_LABELS[item.severity]}</span>
                      <span className="geraete-chip" style={{ marginLeft: 8 }}>{KIND_LABELS[item.kind] ?? item.kind}</span>
                      {item.revived && <span className="geraete-chip" style={{ marginLeft: 8 }}>Ursache geändert</span>}
                    </div>
                    <div className="net-row-sub">{item.detail}</div>
                    {item.nodes.length > 0 && (
                      <div className="net-row-sub">
                        Objekte: {item.nodes.map((id, i) => (
                          <span key={id}>{i > 0 && ", "}<Link to={`/verknuepfungen?node=${encodeURIComponent(id)}`}>{id}</Link></span>
                        ))}
                      </div>
                    )}
                    {item.ack && (
                      <div className="net-note">
                        {item.revived ? "Frühere Begründung: " : "Begründung: "}{item.ack.reason}
                        {item.ack.ackedBy && ` (${item.ack.ackedBy}, ${item.ack.ackedAt.slice(0, 10)})`}
                      </div>
                    )}
                  </div>
                  {isAdmin && item.state === "open" && (
                    <button type="button" className="secondary geraete-btn" aria-label={`Auffälligkeit quittieren: ${item.title}`}
                            onClick={() => { setTarget(item); setReason(item.ack?.reason ?? ""); setDialogError(""); }}>Quittieren</button>
                  )}
                  {isAdmin && item.state === "acknowledged" && (
                    <button type="button" className="secondary geraete-btn" aria-label={`Quittierung aufheben: ${item.title}`}
                            disabled={withdrawing !== null} onClick={() => void withdraw(item)}>
                      {withdrawing === item.key ? "Bitte warten …" : "Aufheben"}
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      <ConfirmDialog open={target !== null} title="Auffälligkeit quittieren" confirmLabel="Quittieren" busy={busy}
                     consequences={[target ? `„${target.title}“ verschwindet aus den offenen Punkten.` : "",
                                    "Ändert sich die Ursache, erscheint sie wieder."]}
                     onConfirm={acknowledge} onCancel={() => { setTarget(null); setDialogError(""); }}>
        {dialogError && <div className="notice error" role="alert">{dialogError}</div>}
        <label className="field">
          Begründung (Pflicht, höchstens 500 Zeichen)
          <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={3} maxLength={500} />
        </label>
      </ConfirmDialog>
    </div>
  );
}
