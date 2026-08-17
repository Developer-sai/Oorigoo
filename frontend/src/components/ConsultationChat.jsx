import { useEffect, useRef, useState } from "react";
import { CheckCircle2, Send, Sparkles } from "lucide-react";
import { api } from "../api/client.js";

/** Pre-decision workforce consultation: a multi-turn chat about the
 * proposed archetype roster and risk posture, held *before* the workforce
 * is generated. Opt-in from Document Ingestion -- resolving the session
 * hands the caller the resolved preferences to pass into generateWorkforce. */
export default function ConsultationChat({ role, onResolved, onCancel }) {
  const [session, setSession] = useState(null);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [resolving, setResolving] = useState(false);
  const [error, setError] = useState("");
  const scrollRef = useRef(null);

  useEffect(() => {
    api.startConsultation(role).then(setSession).catch((err) => setError(err.message));
  }, [role]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [session?.messages?.length]);

  async function handleSend() {
    if (!draft.trim() || !session) return;
    setSending(true);
    setError("");
    try {
      const updated = await api.sendConsultationMessage(session.id, draft.trim());
      setSession(updated);
      setDraft("");
    } catch (err) {
      setError(err.message);
    } finally {
      setSending(false);
    }
  }

  async function handleResolve() {
    if (!session) return;
    setResolving(true);
    setError("");
    try {
      const resolved = await api.resolveConsultation(session.id);
      onResolved(resolved);
    } catch (err) {
      setError(err.message);
    } finally {
      setResolving(false);
    }
  }

  const prefs = session?.preferences;
  const hasPreferences =
    prefs && (prefs.forced_include.length > 0 || prefs.forced_exclude.length > 0 || prefs.risk_gated_approval);

  return (
    <div className="card">
      <div className="flex-between" style={{ marginBottom: 12 }}>
        <div className="section-label" style={{ marginBottom: 0 }}>
          <Sparkles size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
          Consult on the Roster
        </div>
        <button className="btn ghost sm" onClick={onCancel}>Skip consultation</button>
      </div>

      {!session && !error && <div className="empty-state">Starting consultation…</div>}
      {error && <div className="row-sub" style={{ color: "var(--red)", marginBottom: 12 }}>{error}</div>}

      {session && (
        <>
          {hasPreferences && (
            <div className="tag-list" style={{ marginBottom: 12 }}>
              {prefs.forced_include.map((a) => (
                <span className="tag" key={`inc-${a}`} style={{ color: "var(--teal)", borderColor: "var(--teal)" }}>+ {a}</span>
              ))}
              {prefs.forced_exclude.map((a) => (
                <span className="tag" key={`exc-${a}`} style={{ color: "var(--red)", borderColor: "var(--red)" }}>− {a}</span>
              ))}
              {prefs.risk_gated_approval && (
                <span className="tag" style={{ color: "var(--amber)", borderColor: "var(--amber)" }}>risk-gated approval on</span>
              )}
            </div>
          )}

          <div ref={scrollRef} className="output-block" style={{ maxHeight: 280, marginBottom: 12 }}>
            {session.messages.map((m) => (
              <div key={m.id} style={{ marginBottom: 10 }}>
                <div style={{ fontWeight: 600, fontSize: 11, color: m.role === "agent" ? "var(--accent)" : "var(--text-dim)", marginBottom: 2 }}>
                  {m.role === "agent" ? "Consultation Agent" : "You"}
                </div>
                <div style={{ color: "var(--text)" }}>{m.content}</div>
              </div>
            ))}
          </div>

          <div className="flex-gap">
            <input
              className="field"
              placeholder='e.g. "add compliance", "exclude documentation", "risk-gate this", or ask a question'
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && handleSend()}
              disabled={sending || session.resolved}
            />
            <button className="btn secondary" onClick={handleSend} disabled={sending || !draft.trim() || session.resolved}>
              {sending ? <span className="spinner" /> : <Send size={14} />}
            </button>
          </div>

          <div className="flex-gap" style={{ marginTop: 14 }}>
            <button className="btn" onClick={handleResolve} disabled={resolving}>
              {resolving ? <span className="spinner" /> : <CheckCircle2 size={15} />}
              Lock In & Generate Workforce
            </button>
          </div>
        </>
      )}
    </div>
  );
}
