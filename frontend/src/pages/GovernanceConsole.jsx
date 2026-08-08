import { useEffect, useState } from "react";
import { Check, Edit3, ShieldAlert, X } from "lucide-react";
import { api } from "../api/client.js";

export default function GovernanceConsole() {
  const [pending, setPending] = useState([]);
  const [history, setHistory] = useState([]);
  const [busyId, setBusyId] = useState(null);
  const [editing, setEditing] = useState(null);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");

  async function refresh() {
    const [queue, all] = await Promise.all([api.governanceQueue(), api.allGovernanceRequests()]);
    setPending(queue);
    setHistory(all.filter((r) => r.status !== "pending"));
  }

  useEffect(() => {
    refresh();
    const interval = setInterval(refresh, 4000);
    return () => clearInterval(interval);
  }, []);

  async function decide(requestId, decision, modifiedOutput) {
    setBusyId(requestId);
    setError("");
    try {
      await api.decideGovernance(requestId, {
        decision,
        modified_output: modifiedOutput || undefined,
      });
      setEditing(null);
      await refresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div>
      <div className="page-header">
        <h1 className="page-title">Governance Console</h1>
        <p className="page-subtitle">
          AI recommends, humans decide. Every high-impact output pauses here before it publishes.
        </p>
      </div>

      {error && (
        <div className="card" style={{ borderColor: "var(--red)", color: "var(--red)" }}>
          {error}
        </div>
      )}

      <div className="card">
        <div className="section-label">
          <ShieldAlert size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
          Pending Approval ({pending.length})
        </div>
        {pending.length === 0 && <div className="empty-state">Nothing waiting on human review right now.</div>}
        {pending.map((req) => (
          <div className="card" key={req.id} style={{ background: "var(--bg-elevated)" }}>
            <div className="flex-between">
              <div>
                <div className="row-title">{req.step_agent_name}</div>
                <div className="row-sub">Run {req.run_id} · requested {new Date(req.created_at).toLocaleString()}</div>
              </div>
              <span className="badge awaiting_approval">Awaiting Review</span>
            </div>
            <div className="output-block" style={{ marginTop: 12 }}>{req.recommendation}</div>

            {editing === req.id ? (
              <div style={{ marginTop: 12 }}>
                <textarea
                  className="field"
                  rows={4}
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  placeholder="Edit the recommendation before it publishes…"
                />
                <div className="flex-gap" style={{ marginTop: 10 }}>
                  <button className="btn" onClick={() => decide(req.id, "modify", draft)} disabled={busyId === req.id}>
                    <Check size={14} /> Save & Approve
                  </button>
                  <button className="btn ghost" onClick={() => setEditing(null)}>
                    Cancel
                  </button>
                </div>
              </div>
            ) : (
              <div className="flex-gap" style={{ marginTop: 12 }}>
                <button className="btn" onClick={() => decide(req.id, "approve")} disabled={busyId === req.id}>
                  {busyId === req.id ? <span className="spinner" /> : <Check size={14} />} Approve
                </button>
                <button
                  className="btn secondary"
                  onClick={() => {
                    setEditing(req.id);
                    setDraft(req.recommendation);
                  }}
                >
                  <Edit3 size={14} /> Modify
                </button>
                <button className="btn danger" onClick={() => decide(req.id, "reject")} disabled={busyId === req.id}>
                  <X size={14} /> Reject
                </button>
              </div>
            )}
          </div>
        ))}
      </div>

      <div className="card">
        <div className="section-label">Decision History</div>
        {history.length === 0 && <div className="empty-state">No decisions recorded yet.</div>}
        {history.map((req) => (
          <div className="list-row" key={req.id}>
            <div>
              <div className="row-title">{req.step_agent_name}</div>
              <div className="row-sub">
                {req.reviewer} · {req.decided_at ? new Date(req.decided_at).toLocaleString() : ""}
              </div>
            </div>
            <span className={"badge " + req.status}>{req.status}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
