import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Building2, Plus, Sparkles, Users, Wand2 } from "lucide-react";
import { api } from "../api/client.js";
import { useAuth } from "../context/AuthContext.jsx";

export default function CompanyHub() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const canManage = user.role === "admin" || user.role === "manager";

  const [org, setOrg] = useState(null);
  const [teams, setTeams] = useState([]);
  const [employees, setEmployees] = useState([]);
  const [teamFilter, setTeamFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");

  const [onboarding, setOnboarding] = useState(null); // employee id being onboarded
  const [roleDraft, setRoleDraft] = useState("");
  const [onboardBusy, setOnboardBusy] = useState(false);

  const [newTeamName, setNewTeamName] = useState("");

  function refreshEmployees() {
    api.listEmployees({ team_id: teamFilter, status: statusFilter }).then(setEmployees).catch((e) => setError(e.message));
  }

  useEffect(() => {
    api.getOrganization().then(setOrg).catch(() => {});
    api.listTeams().then(setTeams).catch(() => {});
  }, []);

  useEffect(() => {
    refreshEmployees();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [teamFilter, statusFilter]);

  const teamById = useMemo(() => Object.fromEntries(teams.map((t) => [t.id, t])), [teams]);
  const countsByTeam = useMemo(() => {
    const counts = {};
    for (const e of employees) counts[e.team_id] = (counts[e.team_id] || 0) + 1;
    return counts;
  }, [employees]);

  const visibleEmployees = employees.filter(
    (e) => !search || e.full_name.toLowerCase().includes(search.toLowerCase())
  );

  async function handleAddTeam() {
    if (!newTeamName.trim()) return;
    try {
      const team = await api.createTeam({ name: newTeamName.trim() });
      setTeams((prev) => [...prev, team]);
      setNewTeamName("");
    } catch (e) {
      setError(e.message);
    }
  }

  async function handleOnboard(employeeId) {
    if (!roleDraft.trim()) return;
    setOnboardBusy(true);
    setError("");
    try {
      const team = await api.onboardEmployee(employeeId, roleDraft);
      setOnboarding(null);
      setRoleDraft("");
      refreshEmployees();
      navigate(`/workforce/${team.id}`, { state: { team } });
    } catch (e) {
      setError(e.message);
    } finally {
      setOnboardBusy(false);
    }
  }

  return (
    <div>
      <div className="page-header">
        <h1 className="page-title">
          <Building2 size={20} style={{ marginRight: 8, verticalAlign: -3 }} />
          {org?.name || "Company Hub"}
        </h1>
        <p className="page-subtitle">
          Your organization's teams and people. Generate a tailored AI workforce for any employee or new hire.
        </p>
      </div>

      {error && (
        <div className="card" style={{ borderColor: "var(--red)", color: "var(--red)" }}>
          {error}
        </div>
      )}

      <div className="card">
        <div className="flex-between" style={{ marginBottom: 14 }}>
          <div className="section-label" style={{ marginBottom: 0 }}>
            Teams ({teams.length})
          </div>
          {canManage && (
            <div className="flex-gap">
              <input
                className="field"
                placeholder="New team name"
                value={newTeamName}
                onChange={(e) => setNewTeamName(e.target.value)}
                style={{ width: 180 }}
              />
              <button className="btn secondary" onClick={handleAddTeam}>
                <Plus size={14} /> Add Team
              </button>
            </div>
          )}
        </div>
        <div className="grid grid-4">
          {teams.map((t) => (
            <div
              className="card stat-card"
              key={t.id}
              style={{ cursor: "pointer", borderColor: teamFilter === t.id ? "var(--accent)" : undefined }}
              onClick={() => setTeamFilter(teamFilter === t.id ? "" : t.id)}
            >
              <div className="stat-label">{t.department_code || "TEAM"}</div>
              <div className="row-title">{t.name}</div>
              <div className="row-sub">
                <Users size={11} style={{ verticalAlign: -1, marginRight: 3 }} />
                {countsByTeam[t.id] || 0} people
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="card">
        <div className="flex-between" style={{ marginBottom: 14, flexWrap: "wrap", gap: 10 }}>
          <div className="section-label" style={{ marginBottom: 0 }}>
            Employee Directory
          </div>
          <div className="flex-gap">
            <input
              className="field"
              placeholder="Search by name…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              style={{ width: 160 }}
            />
            <select className="field" value={teamFilter} onChange={(e) => setTeamFilter(e.target.value)}>
              <option value="">All teams</option>
              {teams.map((t) => (
                <option key={t.id} value={t.id}>{t.name}</option>
              ))}
            </select>
            <select className="field" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="">All statuses</option>
              <option value="active">Active</option>
              <option value="new_hire">New Hire</option>
            </select>
          </div>
        </div>

        {visibleEmployees.length === 0 ? (
          <div className="empty-state">No employees match this filter.</div>
        ) : (
          visibleEmployees.slice(0, 60).map((emp) => (
            <div key={emp.id}>
              <div className="list-row">
                <div>
                  <div className="row-title">
                    {emp.full_name}
                    {emp.status === "new_hire" && (
                      <span className="badge awaiting_approval" style={{ marginLeft: 8 }}>New Hire</span>
                    )}
                  </div>
                  <div className="row-sub">
                    {emp.role_title || "—"} · {teamById[emp.team_id]?.name || "Unassigned"}
                  </div>
                </div>
                <div className="flex-gap">
                  {emp.workforce_team_id ? (
                    <button
                      className="btn ghost"
                      onClick={() => navigate(`/workforce/${emp.workforce_team_id}`)}
                    >
                      View Workforce
                    </button>
                  ) : canManage ? (
                    <button
                      className="btn secondary"
                      onClick={() => setOnboarding(onboarding === emp.id ? null : emp.id)}
                    >
                      <Sparkles size={14} /> Generate Workforce
                    </button>
                  ) : (
                    <span className="row-sub">No workforce yet</span>
                  )}
                  {canManage && (
                    <button
                      className="btn ghost"
                      title="Describe a branching/conditional workflow for this role in plain English"
                      onClick={() => navigate("/prompt-to-workflow", {
                        state: { prefillPrompt: `${emp.role_title || emp.full_name}'s day-to-day workflow` },
                      })}
                    >
                      <Wand2 size={14} /> Create AI Workflow
                    </button>
                  )}
                </div>
              </div>
              {onboarding === emp.id && (
                <div style={{ padding: "0 4px 16px" }}>
                  <textarea
                    className="field"
                    rows={4}
                    placeholder={`Paste or describe ${emp.full_name}'s role, responsibilities, KPIs…`}
                    value={roleDraft}
                    onChange={(e) => setRoleDraft(e.target.value)}
                  />
                  <div className="flex-gap" style={{ marginTop: 8 }}>
                    <button className="btn" onClick={() => handleOnboard(emp.id)} disabled={onboardBusy}>
                      {onboardBusy ? <span className="spinner" /> : <Sparkles size={14} />}
                      Generate AI Workforce
                    </button>
                    <button className="btn ghost" onClick={() => setOnboarding(null)}>Cancel</button>
                  </div>
                </div>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  );
}
