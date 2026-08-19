import { Fragment, useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import {
  ArrowRight, Boxes, CheckCircle2, Clock, DollarSign, Download, Gauge, MessageSquareText, Plug, PlayCircle,
  ShieldCheck, Waypoints, X,
} from "lucide-react";
import { api } from "../api/client.js";
import StateGraphModal from "../components/StateGraphModal.jsx";

const INTEGRATION_KINDS = [
  { value: "slack_webhook", label: "Slack Webhook" },
  { value: "generic_webhook", label: "Generic Webhook (CRM / Jira / any REST tool)" },
  { value: "email", label: "Email" },
];

export default function WorkforceStudio() {
  const { teamId } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const [team, setTeam] = useState(location.state?.team || null);
  const [teams, setTeams] = useState([]);
  const [starting, setStarting] = useState(false);
  const [approving, setApproving] = useState(false);
  const [exportingZip, setExportingZip] = useState(false);
  const [error, setError] = useState("");
  const [newIntegration, setNewIntegration] = useState({ kind: "generic_webhook", name: "", target: "" });
  const [addingIntegration, setAddingIntegration] = useState(false);
  const [skillsByArchetype, setSkillsByArchetype] = useState({});
  const [stateGraphView, setStateGraphView] = useState(null); // { mode: "agent", agentId } | { mode: "pipeline" }
  const [readiness, setReadiness] = useState(null);
  const [editInstruction, setEditInstruction] = useState("");
  const [editing, setEditing] = useState(false);
  const [editResult, setEditResult] = useState(null);

  useEffect(() => {
    if (teamId && (!team || team.id !== teamId)) {
      api.getWorkforce(teamId).then(setTeam).catch((err) => setError(err.message));
    }
    if (!teamId) {
      api.listWorkforces().then(setTeams).catch(() => {});
    }
  }, [teamId]);

  useEffect(() => {
    api
      .listSkills()
      .then((skills) => {
        const byArchetype = {};
        for (const skill of skills) {
          for (const archetype of skill.bound_archetypes) {
            (byArchetype[archetype] ||= []).push(skill.frontmatter.name);
          }
        }
        setSkillsByArchetype(byArchetype);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!team) return;
    api.getWorkforceReadiness(team.id).then(setReadiness).catch(() => {});
  }, [team]);

  async function handleRun() {
    setStarting(true);
    setError("");
    try {
      const run = await api.startWorkflow(team.id);
      navigate(`/runs/${run.id}`);
    } catch (err) {
      setError(err.message);
      setStarting(false);
    }
  }

  async function handleApprove() {
    setApproving(true);
    setError("");
    try {
      const updated = await api.approveArchitecture(team.id);
      setTeam(updated);
    } catch (err) {
      setError(err.message);
    } finally {
      setApproving(false);
    }
  }

  async function handleExportZip() {
    setExportingZip(true);
    setError("");
    try {
      await api.downloadWorkflowZip(team.id);
    } catch (err) {
      setError(err.message);
    } finally {
      setExportingZip(false);
    }
  }

  async function handleEditWorkforce() {
    if (!editInstruction.trim()) return;
    setEditing(true);
    setError("");
    try {
      const result = await api.editWorkforce(team.id, editInstruction.trim());
      setTeam(result.team);
      setEditResult(result);
      if (result.understood) setEditInstruction("");
    } catch (err) {
      setError(err.message);
    } finally {
      setEditing(false);
    }
  }

  async function handleAddIntegration() {
    if (!newIntegration.name || !newIntegration.target) return;
    setAddingIntegration(true);
    setError("");
    try {
      const updated = await api.addIntegration(team.id, newIntegration);
      setTeam(updated);
      setNewIntegration({ kind: "generic_webhook", name: "", target: "" });
    } catch (err) {
      setError(err.message);
    } finally {
      setAddingIntegration(false);
    }
  }

  async function handleRemoveIntegration(id) {
    try {
      const updated = await api.removeIntegration(team.id, id);
      setTeam(updated);
    } catch (err) {
      setError(err.message);
    }
  }

  if (!teamId && !team) {
    return (
      <div>
        <div className="page-header">
          <h1 className="page-title">Workforce Studio</h1>
          <p className="page-subtitle">Every AI workforce Oorigoo has generated from a job role or document.</p>
        </div>
        <div className="card">
          {teams.length === 0 ? (
            <div className="empty-state">
              No workforces yet. Head to Document Ingestion to generate your first one.
            </div>
          ) : (
            teams.map((t) => (
              <div className="list-row" key={t.id} style={{ cursor: "pointer" }} onClick={() => navigate(`/workforce/${t.id}`)}>
                <div>
                  <div className="row-title">{t.name}</div>
                  <div className="row-sub">{t.agents.length} agents · {t.source_role.industry}</div>
                </div>
                <ArrowRight size={16} color="var(--text-faint)" />
              </div>
            ))
          )}
        </div>
      </div>
    );
  }

  if (!team) {
    return <div className="empty-state">{error || "Loading workforce…"}</div>;
  }

  const ordered = [...team.agents].sort((a, b) => a.order - b.order);
  const isApproved = team.architecture_status === "approved";

  return (
    <div>
      <div className="page-header">
        <h1 className="page-title">{team.name}</h1>
        <p className="page-subtitle">
          Generated for the <strong style={{ color: "var(--text)" }}>{team.source_role.role_title}</strong> role
          ({team.source_role.industry}) — a supervised pipeline of {ordered.length} specialized agents.
        </p>
      </div>

      {!isApproved ? (
        <div className="card" style={{ borderColor: "var(--amber)" }}>
          <div className="flex-between" style={{ marginBottom: team.role_research_summary ? 12 : 0, flexWrap: "wrap", gap: 10 }}>
            <div>
              <div className="row-title">Architecture Review Required</div>
              <div className="row-sub">
                Review the {ordered.length} proposed agents below, then approve to unlock running and exporting this workflow.
              </div>
            </div>
            <button className="btn" onClick={handleApprove} disabled={approving}>
              {approving ? <span className="spinner" /> : <CheckCircle2 size={15} />}
              Approve Architecture
            </button>
          </div>
          {team.role_research_summary && (
            <div className="output-block">{team.role_research_summary}</div>
          )}
        </div>
      ) : (
        <div className="row-sub" style={{ marginBottom: 16 }}>
          <CheckCircle2 size={12} style={{ marginRight: 4, verticalAlign: -2, color: "var(--teal)" }} />
          Architecture approved by {team.approved_by} on {new Date(team.approved_at).toLocaleString()}
        </div>
      )}

      <div className="grid grid-3">
        <div className="card stat-card">
          <div className="stat-label">
            <Clock size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
            Est. Hours Saved / Week
          </div>
          <div className="stat-value accent">{team.estimated_hours_saved_per_week}h</div>
        </div>
        <div className="card stat-card">
          <div className="stat-label">
            <DollarSign size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
            Est. Cost Saved / Month
          </div>
          <div className="stat-value accent">${team.estimated_cost_saved_per_month_usd.toLocaleString()}</div>
        </div>
        <div className="card stat-card">
          <div className="stat-label">
            <ShieldCheck size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
            Human Checkpoints
          </div>
          <div className="stat-value">{ordered.filter((a) => a.requires_human_approval).length}</div>
        </div>
      </div>

      {readiness && (
        <div className="card" style={{ marginTop: 16 }}>
          <div className="flex-between" style={{ marginBottom: 14 }}>
            <div className="section-label" style={{ marginBottom: 0 }}>
              <Gauge size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
              Deployment Readiness
            </div>
            <div className="flex-gap">
              <span className="stat-value" style={{ fontSize: 18 }}>{readiness.total}<span style={{ color: "var(--text-faint)", fontSize: 13 }}>/100</span></span>
              <span className={"badge " + (readiness.deployment_ready ? "complete" : "pending")}>
                {readiness.deployment_ready ? "Deployment Ready" : "Not Yet Ready"}
              </span>
            </div>
          </div>
          <div className="grid grid-4">
            {[readiness.role_fit, readiness.security, readiness.operational, readiness.economics].map((pillar) => (
              <div key={pillar.label}>
                <div className="row-sub" style={{ marginBottom: 4 }}>{pillar.label}</div>
                <div className="row-title" style={{ fontSize: 15 }}>{pillar.score}/{pillar.max_score}</div>
                {pillar.notes.slice(0, 2).map((n, i) => (
                  <div key={i} className="row-sub" style={{ marginTop: 3, fontSize: 11 }}>{n}</div>
                ))}
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="card" style={{ marginTop: 16 }}>
        <div className="flex-between" style={{ marginBottom: 16 }}>
          <div className="section-label" style={{ marginBottom: 0 }}>Agent Pipeline</div>
          <div className="flex-gap">
            <button className="btn ghost sm" onClick={() => setStateGraphView({ mode: "pipeline" })}>
              <Waypoints size={13} /> View State Graph
            </button>
            {isApproved && (
              <button className="btn ghost sm" onClick={handleExportZip} disabled={exportingZip}>
                {exportingZip ? <span className="spinner" /> : <Download size={13} />}
                Export Runnable ZIP
              </button>
            )}
            <button
              className="btn" onClick={handleRun} disabled={starting || !isApproved}
              title={!isApproved ? "Approve the architecture above first" : undefined}
            >
              {starting ? <span className="spinner" /> : <PlayCircle size={15} />}
              Run Workflow
            </button>
          </div>
        </div>

        <div className="flex-gap" style={{ marginBottom: 10 }}>
          <input
            className="field"
            style={{ flex: 1 }}
            placeholder='Edit this roster in plain English — "add compliance", "remove documentation", "gate security"…'
            value={editInstruction}
            onChange={(e) => setEditInstruction(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && handleEditWorkforce()}
          />
          <button className="btn ghost sm" onClick={handleEditWorkforce} disabled={editing || !editInstruction.trim()}>
            {editing ? <span className="spinner" /> : <MessageSquareText size={13} />}
            Apply Edit
          </button>
        </div>
        {editResult && (
          <div className="row-sub" style={{ marginBottom: 14, fontSize: 12 }}>
            {editResult.understood ? (
              editResult.applied_directives.length > 0 ? (
                <>Applied: {editResult.applied_directives.join("; ")}. Re-approve the architecture to run again.</>
              ) : (
                <>No change — that roster already matches the instruction.</>
              )
            ) : (
              <>Didn't recognize a directive in that instruction — try naming an archetype to add/exclude
                (e.g. analyst, research, quality, compliance, security, documentation) or "risk-gate this".</>
            )}
          </div>
        )}

        <div className="pipeline">
          {ordered.map((agent, i) => {
            const boundSkills = skillsByArchetype[agent.archetype] || [];
            return (
            <Fragment key={agent.id}>
              <div className={"pipeline-node" + (agent.requires_human_approval ? " human" : "")}>
                <div className="node-name">{agent.name}</div>
                <div className="node-goal">{agent.goal}</div>
                {agent.rationale && (
                  <div className="row-sub" style={{ marginTop: 6, fontSize: 11, lineHeight: 1.4 }}>{agent.rationale}</div>
                )}
                <div className="tag-list" style={{ marginTop: 8 }}>
                  {boundSkills.length > 0 && (
                    <Link to="/skills" style={{ textDecoration: "none" }}>
                      <span className="tag" title={boundSkills.join(", ")}>
                        <Boxes size={10} style={{ marginRight: 4, verticalAlign: -1 }} />
                        {boundSkills.length} skill{boundSkills.length > 1 ? "s" : ""}
                      </span>
                    </Link>
                  )}
                  <span
                    className="tag"
                    style={{ cursor: "pointer" }}
                    onClick={() => setStateGraphView({ mode: "agent", agentId: agent.id })}
                  >
                    <Waypoints size={10} style={{ marginRight: 4, verticalAlign: -1 }} />
                    State graph
                  </span>
                </div>
              </div>
              {i < ordered.length - 1 && (
                <div className="pipeline-arrow">
                  <ArrowRight size={16} />
                </div>
              )}
            </Fragment>
            );
          })}
        </div>
      </div>

      <div className="card" style={{ marginTop: 16 }}>
        <div className="section-label">
          <Plug size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
          Ecosystem Integrations
        </div>
        <div className="row-sub" style={{ marginBottom: 14 }}>
          Once a run is approved, its final report is delivered to every enabled integration below —
          Slack, email, or any REST endpoint (CRM, Jira, ticketing tools all accept generic webhooks).
        </div>

        {team.integrations.length > 0 && (
          <div style={{ marginBottom: 14 }}>
            {team.integrations.map((integ) => (
              <div className="list-row" key={integ.id}>
                <div>
                  <div className="row-title">{integ.name}</div>
                  <div className="row-sub">
                    {INTEGRATION_KINDS.find((k) => k.value === integ.kind)?.label || integ.kind} · {integ.target}
                  </div>
                </div>
                <button className="btn ghost" onClick={() => handleRemoveIntegration(integ.id)}>
                  <X size={14} />
                </button>
              </div>
            ))}
          </div>
        )}

        <div className="grid" style={{ gridTemplateColumns: "1fr 1fr 1.4fr auto", gap: 10, alignItems: "end" }}>
          <div>
            <div className="row-sub" style={{ marginBottom: 6 }}>Type</div>
            <select
              className="field"
              value={newIntegration.kind}
              onChange={(e) => setNewIntegration((s) => ({ ...s, kind: e.target.value }))}
            >
              {INTEGRATION_KINDS.map((k) => (
                <option key={k.value} value={k.value}>{k.label}</option>
              ))}
            </select>
          </div>
          <div>
            <div className="row-sub" style={{ marginBottom: 6 }}>Name</div>
            <input
              className="field"
              placeholder="e.g. #ops-alerts"
              value={newIntegration.name}
              onChange={(e) => setNewIntegration((s) => ({ ...s, name: e.target.value }))}
            />
          </div>
          <div>
            <div className="row-sub" style={{ marginBottom: 6 }}>
              {newIntegration.kind === "email" ? "Recipient email" : "Webhook URL"}
            </div>
            <input
              className="field"
              placeholder={newIntegration.kind === "email" ? "ops@company.com" : "https://…"}
              value={newIntegration.target}
              onChange={(e) => setNewIntegration((s) => ({ ...s, target: e.target.value }))}
            />
          </div>
          <button className="btn secondary" onClick={handleAddIntegration} disabled={addingIntegration}>
            {addingIntegration ? <span className="spinner" /> : <Plug size={14} />} Add
          </button>
        </div>
      </div>

      {error && (
        <div className="card" style={{ borderColor: "var(--red)", color: "var(--red)", marginTop: 16 }}>
          {error}
        </div>
      )}

      <StateGraphModal
        open={!!stateGraphView}
        onClose={() => setStateGraphView(null)}
        mode={stateGraphView?.mode === "agent" ? "agent" : "workforce"}
        teamId={team.id}
        agentId={stateGraphView?.agentId}
      />
    </div>
  );
}
