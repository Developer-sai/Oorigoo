import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ArrowRight, CheckCircle2, Loader2, Plug, ShieldAlert, Waypoints } from "lucide-react";
import { api, openWorkflowSocket } from "../api/client.js";
import StateGraphModal from "../components/StateGraphModal.jsx";

const STATUS_LABEL = {
  pending: "pending",
  running: "running",
  awaiting_approval: "awaiting approval",
  approved: "approved",
  modified: "modified",
  rejected: "rejected",
  complete: "complete",
  error: "error",
};

export default function ExecutionTracker() {
  const { runId } = useParams();
  const navigate = useNavigate();
  const [run, setRun] = useState(null);
  const [runs, setRuns] = useState([]);
  const [executions, setExecutions] = useState([]);
  const [error, setError] = useState("");
  const [stateGraphView, setStateGraphView] = useState(null); // { mode: "agent", agentId } | { mode: "workforce" }
  const socketRef = useRef(null);

  useEffect(() => {
    if (!runId) {
      api.listWorkflows().then(setRuns).catch(() => {});
      return;
    }

    api.getWorkflow(runId).then((r) => {
      setRun(r);
      if (r.status === "complete") api.getExecutions(runId).then(setExecutions).catch(() => {});
    }).catch((err) => setError(err.message));

    const socket = openWorkflowSocket(runId, (event) => {
      if (event.type === "integrations_executed") {
        setExecutions(event.results || []);
        return;
      }
      setRun((prev) => {
        if (!prev) return prev;
        const steps = prev.steps.map((s) => {
          if (s.agent_id !== event.agent_id) return s;
          if (event.type === "step_started") return { ...s, status: "running" };
          if (event.type === "step_finished") return { ...s, status: "complete", output: event.output };
          if (event.type === "awaiting_approval") return { ...s, status: "awaiting_approval" };
          if (event.type === "step_approved") return { ...s, status: event.decision === "modify" ? "modified" : "approved" };
          return s;
        });
        let status = prev.status;
        let final_report = prev.final_report;
        if (event.type === "awaiting_approval") status = "paused_for_approval";
        if (event.type === "step_approved") status = "running";
        if (event.type === "run_complete") {
          status = "complete";
          final_report = event.final_report;
        }
        if (event.type === "run_rejected") status = "error";
        return { ...prev, steps, status, final_report };
      });
    });
    socketRef.current = socket;
    return () => socket.close();
  }, [runId]);

  if (!runId) {
    return (
      <div>
        <div className="page-header">
          <h1 className="page-title">Execution Tracker</h1>
          <p className="page-subtitle">Live and historical AI workforce runs.</p>
        </div>
        <div className="card">
          {runs.length === 0 ? (
            <div className="empty-state">No workflow runs yet. Start one from Workforce Studio.</div>
          ) : (
            runs.map((r) => (
              <div className="list-row" key={r.id} style={{ cursor: "pointer" }} onClick={() => navigate(`/runs/${r.id}`)}>
                <div>
                  <div className="row-title">{r.team_name}</div>
                  <div className="row-sub">{new Date(r.created_at).toLocaleString()}</div>
                </div>
                <span className={"badge " + r.status}>{STATUS_LABEL[r.status] || r.status}</span>
              </div>
            ))
          )}
        </div>
      </div>
    );
  }

  if (!run) {
    return <div className="empty-state">{error || "Loading run…"}</div>;
  }

  return (
    <div>
      <div className="page-header flex-between">
        <div>
          <h1 className="page-title">{run.team_name}</h1>
          <p className="page-subtitle">Run {run.id}</p>
        </div>
        <div className="flex-gap">
          <button className="btn ghost sm" onClick={() => setStateGraphView({ mode: "workforce" })}>
            <Waypoints size={13} /> View State Graph
          </button>
          <span className={"badge " + run.status}>{STATUS_LABEL[run.status] || run.status}</span>
        </div>
      </div>

      {run.status === "paused_for_approval" && (
        <div className="card" style={{ borderColor: "var(--amber)" }}>
          <div className="flex-between">
            <div className="flex-gap">
              <ShieldAlert size={18} color="var(--amber)" />
              <span>This run is paused, waiting on a human decision.</span>
            </div>
            <button className="btn" onClick={() => navigate("/governance")}>
              Review in Governance Console <ArrowRight size={14} />
            </button>
          </div>
        </div>
      )}

      <div className="card">
        <div className="section-label">Agent Execution Log</div>
        {run.steps.map((step) => (
          <div key={step.agent_id} style={{ marginBottom: 14 }}>
            <div className="flex-between">
              <div className="flex-gap">
                {step.status === "running" && <Loader2 size={15} className="spin" color="var(--accent)" />}
                {(step.status === "complete" || step.status === "approved") && (
                  <CheckCircle2 size={15} color="var(--teal)" />
                )}
                <span className="row-title">{step.agent_name}</span>
              </div>
              <div className="flex-gap">
                <button
                  className="btn ghost sm"
                  onClick={() => setStateGraphView({ mode: "agent", agentId: step.agent_id })}
                  title="View this agent's internal state graph"
                >
                  <Waypoints size={12} />
                </button>
                <span className={"badge " + step.status}>{STATUS_LABEL[step.status] || step.status}</span>
              </div>
            </div>
            {step.output && <div className="output-block" style={{ marginTop: 8 }}>{step.output}</div>}
          </div>
        ))}
      </div>

      {run.status === "complete" && run.final_report && (
        <div className="card">
          <div className="section-label">Final Report</div>
          <div className="output-block" style={{ maxHeight: "none" }}>{run.final_report}</div>
        </div>
      )}

      {executions.length > 0 && (
        <div className="card">
          <div className="section-label">
            <Plug size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
            Delivered To
          </div>
          {executions.map((ex) => (
            <div className="list-row" key={ex.id}>
              <div>
                <div className="row-title">{ex.integration_name}</div>
                <div className="row-sub">{ex.detail}</div>
              </div>
              <span className={"badge " + (ex.status === "sent" ? "complete" : ex.status === "failed" ? "error" : "pending")}>
                {ex.status}
              </span>
            </div>
          ))}
        </div>
      )}

      <StateGraphModal
        open={!!stateGraphView}
        onClose={() => setStateGraphView(null)}
        mode={stateGraphView?.mode === "agent" ? "agent" : "workforce"}
        teamId={run.team_id}
        agentId={stateGraphView?.agentId}
      />
    </div>
  );
}
