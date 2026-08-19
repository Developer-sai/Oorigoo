import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowRight, Brain, Clock, DollarSign, GitBranch, ShieldAlert, Sparkles, Wand2, Workflow } from "lucide-react";
import { api } from "../api/client.js";

export default function Dashboard() {
  const navigate = useNavigate();
  const [teams, setTeams] = useState([]);
  const [runs, setRuns] = useState([]);
  const [pending, setPending] = useState([]);
  const [learningStats, setLearningStats] = useState({ total_corrections: 0 });

  useEffect(() => {
    api.listWorkforces().then(setTeams).catch(() => {});
    api.listWorkflows().then(setRuns).catch(() => {});
    api.governanceQueue().then(setPending).catch(() => {});
    api.getLearningStats().then(setLearningStats).catch(() => {});
  }, []);

  const totalHours = teams.reduce((sum, t) => sum + t.estimated_hours_saved_per_week, 0);
  const totalCost = teams.reduce((sum, t) => sum + t.estimated_cost_saved_per_month_usd, 0);
  const activeRuns = runs.filter((r) => r.status === "running" || r.status === "paused_for_approval").length;

  return (
    <div>
      <div className="page-header">
        <h1 className="page-title">Enterprise Overview</h1>
        <p className="page-subtitle">Business knowledge, converted into a supervised AI workforce.</p>
      </div>

      <div className="card" style={{ marginBottom: 16, borderColor: "var(--accent)" }}>
        <div className="flex-between" style={{ flexWrap: "wrap", gap: 12 }}>
          <div>
            <div className="row-title" style={{ fontSize: 15 }}>
              <Wand2 size={14} style={{ marginRight: 6, verticalAlign: -2 }} />
              Prompt to Workflow
            </div>
            <div className="row-sub" style={{ marginTop: 4 }}>
              Describe a process in plain English and get a real, validated workflow with actual conditional
              branches and parallel steps -- revise it conversationally, then run it, export it, or turn it into
              an AI workforce.
            </div>
          </div>
          <button className="btn" onClick={() => navigate("/prompt-to-workflow")}>
            Try it <ArrowRight size={14} />
          </button>
        </div>
      </div>

      <div className="grid grid-4">
        <div className="card stat-card">
          <div className="stat-label"><Clock size={12} style={{ marginRight: 4, verticalAlign: -2 }} />Hours Saved / Week</div>
          <div className="stat-value accent">{totalHours.toFixed(1)}h</div>
        </div>
        <div className="card stat-card">
          <div className="stat-label"><DollarSign size={12} style={{ marginRight: 4, verticalAlign: -2 }} />Cost Saved / Month</div>
          <div className="stat-value accent">${totalCost.toLocaleString()}</div>
        </div>
        <div className="card stat-card">
          <div className="stat-label"><ShieldAlert size={12} style={{ marginRight: 4, verticalAlign: -2 }} />Pending Approvals</div>
          <div className="stat-value">{pending.length}</div>
        </div>
        <div className="card stat-card">
          <div className="stat-label"><Brain size={12} style={{ marginRight: 4, verticalAlign: -2 }} />Corrections Learned</div>
          <div className="stat-value">{learningStats.total_corrections}</div>
        </div>
      </div>

      <div className="grid grid-2" style={{ marginTop: 16 }}>
        <div className="card">
          <div className="flex-between" style={{ marginBottom: 12 }}>
            <div className="section-label" style={{ marginBottom: 0 }}><GitBranch size={12} style={{ marginRight: 4, verticalAlign: -2 }} />AI Workforces ({teams.length})</div>
          </div>
          {teams.length === 0 ? (
            <div className="empty-state">
              No workforces yet.
              <div style={{ marginTop: 14 }}>
                <button className="btn" onClick={() => navigate("/ingest")}>
                  <Sparkles size={14} /> Build your first AI Workforce
                </button>
              </div>
            </div>
          ) : (
            teams.slice(0, 6).map((t) => (
              <div className="list-row" key={t.id} style={{ cursor: "pointer" }} onClick={() => navigate(`/workforce/${t.id}`)}>
                <div>
                  <div className="row-title">{t.name}</div>
                  <div className="row-sub">{t.agents.length} agents · {t.estimated_hours_saved_per_week}h/wk saved</div>
                </div>
              </div>
            ))
          )}
        </div>

        <div className="card">
          <div className="section-label"><Workflow size={12} style={{ marginRight: 4, verticalAlign: -2 }} />Recent Runs ({activeRuns} active)</div>
          {runs.length === 0 ? (
            <div className="empty-state">No workflow runs yet.</div>
          ) : (
            runs.slice(0, 6).map((r) => (
              <div className="list-row" key={r.id} style={{ cursor: "pointer" }} onClick={() => navigate(`/runs/${r.id}`)}>
                <div>
                  <div className="row-title">{r.team_name}</div>
                  <div className="row-sub">{new Date(r.created_at).toLocaleString()}</div>
                </div>
                <span className={"badge " + r.status}>{r.status.replace(/_/g, " ")}</span>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
