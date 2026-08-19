const BASE = "/api";
const TOKEN_KEY = "oorigoo_token";

export function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token) {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

// Set by AuthContext so a 401 anywhere can bounce the user back to /login
// without every call site needing to know about routing.
let onUnauthorized = () => {};
export function setUnauthorizedHandler(handler) {
  onUnauthorized = handler;
}

async function request(path, options = {}) {
  const token = getToken();
  const headers = {
    ...(options.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };

  const res = await fetch(`${BASE}${path}`, { ...options, headers });

  if (res.status === 401) {
    setToken(null);
    onUnauthorized();
  }
  if (!res.ok) {
    const detail = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(detail.detail || `Request failed: ${res.status}`);
  }
  return res.json();
}

// For endpoints that return a binary/file body (skill export .zip, etc.)
// instead of JSON -- request() above always parses JSON, which would
// throw on these.
async function downloadFile(path, fallbackFilename) {
  const token = getToken();
  const res = await fetch(`${BASE}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (res.status === 401) {
    setToken(null);
    onUnauthorized();
  }
  if (!res.ok) {
    const detail = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(detail.detail || `Request failed: ${res.status}`);
  }
  const blob = await res.blob();
  const disposition = res.headers.get("Content-Disposition") || "";
  const match = disposition.match(/filename="?([^"]+)"?/);
  const filename = match ? match[1] : fallbackFilename;

  const url = window.URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.URL.revokeObjectURL(url);
}

export const api = {
  login: (email, password) =>
    request("/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }),
  me: () => request("/auth/me"),
  createUser: (body) => request("/auth/users", { method: "POST", body: JSON.stringify(body) }),
  listUsers: () => request("/auth/users"),

  getOrganization: () => request("/company/organization"),
  listTeams: () => request("/company/teams"),
  createTeam: (body) => request("/company/teams", { method: "POST", body: JSON.stringify(body) }),
  listEmployees: (params = {}) => {
    const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v)).toString();
    return request(`/company/employees${qs ? `?${qs}` : ""}`);
  },
  createEmployee: (body) => request("/company/employees", { method: "POST", body: JSON.stringify(body) }),
  getEmployee: (id) => request(`/company/employees/${id}`),
  onboardEmployee: (id, roleDescription) =>
    request(`/company/employees/${id}/onboard`, {
      method: "POST",
      body: JSON.stringify({ role_description: roleDescription }),
    }),

  uploadDocument: (file) => {
    const form = new FormData();
    form.append("file", file);
    return request("/documents/upload", { method: "POST", body: form });
  },
  uploadDocuments: (files) => {
    const form = new FormData();
    files.forEach((file) => form.append("files", file));
    return request("/documents/upload-many", { method: "POST", body: form });
  },
  parseJDText: (text, filename) =>
    request("/documents/parse-text", { method: "POST", body: JSON.stringify({ text, filename: filename || "pasted-text.md" }) }),

  generateWorkforce: (role, { riskGatedApproval, consultationSessionId } = {}) => {
    const qs = new URLSearchParams();
    if (riskGatedApproval) qs.set("risk_gated_approval", "true");
    if (consultationSessionId) qs.set("consultation_session_id", consultationSessionId);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request(`/workforce/generate${suffix}`, { method: "POST", body: JSON.stringify(role) });
  },
  listWorkforces: () => request("/workforce"),
  getWorkforce: (id) => request(`/workforce/${id}`),
  getWorkforceReadiness: (id) => request(`/workforce/${id}/readiness`),
  downloadWorkflowZip: (teamId, filename) =>
    downloadFile(`/workforce/${teamId}/export-zip`, filename || `${teamId}_workflow_bundle.zip`),

  approveArchitecture: (teamId) => request(`/workforce/${teamId}/approve`, { method: "POST" }),

  editWorkforce: (teamId, instruction) =>
    request(`/workforce/${teamId}/edit`, { method: "POST", body: JSON.stringify({ instruction }) }),

  addIntegration: (teamId, body) =>
    request(`/workforce/${teamId}/integrations`, { method: "POST", body: JSON.stringify(body) }),
  removeIntegration: (teamId, integrationId) =>
    request(`/workforce/${teamId}/integrations/${integrationId}`, { method: "DELETE" }),

  startWorkflow: (teamId) =>
    request("/workflows/start", { method: "POST", body: JSON.stringify({ team_id: teamId }) }),
  listWorkflows: () => request("/workflows"),
  getWorkflow: (runId) => request(`/workflows/${runId}`),
  getExecutions: (runId) => request(`/workflows/${runId}/executions`),

  governanceQueue: () => request("/governance/queue"),
  allGovernanceRequests: () => request("/governance"),
  decideGovernance: (requestId, body) =>
    request(`/governance/${requestId}/decide`, { method: "POST", body: JSON.stringify(body) }),
  auditForRun: (runId) => request(`/governance/audit/${runId}`),

  getKnowledgeGraph: () => request("/insights/knowledge-graph"),
  getDepartments: () => request("/insights/departments"),
  getLearningRecords: () => request("/insights/learning"),
  getLearningStats: () => request("/insights/learning/stats"),

  getROIMetrics: () => request("/metrics/roi"),
  getRouterStats: () => request("/metrics/router"),
  getDistilledSkills: () => request("/metrics/skills"),
  getBudgetStats: () => request("/budget/stats"),
  getTeamBudget: (teamId) => request(`/budget/team/${teamId}`),

  listSkills: () => request("/skills"),
  discoverSkills: () => request("/skills/discover"),
  validateSkill: (content) => request("/skills/validate", { method: "POST", body: JSON.stringify({ content }) }),
  uploadSkill: (file) => {
    const form = new FormData();
    form.append("file", file);
    return request("/skills/upload", { method: "POST", body: form });
  },
  getSkill: (id) => request(`/skills/${id}`),
  bindSkill: (id, archetypes) =>
    request(`/skills/${id}/bind`, { method: "POST", body: JSON.stringify({ archetypes }) }),
  exportSkill: (id, filename) => downloadFile(`/skills/${id}/export`, filename || `${id}.zip`),
  distillSkill: (recordId) => request(`/skills/distill/${recordId}`, { method: "POST" }),

  getWorkforceStateGraph: (teamId) => request(`/state-graphs/workforces/${teamId}`),
  getAgentStateGraph: (teamId, agentId) => request(`/state-graphs/workforces/${teamId}/agents/${agentId}`),
  getArchetypeStateGraph: (archetype) => request(`/state-graphs/archetypes/${archetype}`),
  exportAgentStateGraphCode: (teamId, agentId, filename) =>
    downloadFile(`/state-graphs/workforces/${teamId}/agents/${agentId}/code`, filename || `${agentId}.py`),
  exportArchetypeStateGraphCode: (archetype, filename) =>
    downloadFile(`/state-graphs/archetypes/${archetype}/code`, filename || `${archetype}_agent_workflow.py`),
  simulateStateGraph: (entityType, entityId, inputPayload) =>
    request("/state-graphs/simulate", {
      method: "POST",
      body: JSON.stringify({ entity_type: entityType, entity_id: entityId, input_payload: inputPayload || null }),
    }),

  startConsultation: (role) => request("/consultation/start", { method: "POST", body: JSON.stringify(role) }),
  getConsultation: (sessionId) => request(`/consultation/${sessionId}`),
  sendConsultationMessage: (sessionId, message) =>
    request(`/consultation/${sessionId}/message`, { method: "POST", body: JSON.stringify({ message }) }),
  resolveConsultation: (sessionId) => request(`/consultation/${sessionId}/resolve`, { method: "POST" }),

  listDSLTemplates: () => request("/dsl/templates"),
  dslDeepResearch: (roleTitle, industry, focus) =>
    request("/dsl/deep-research", {
      method: "POST", body: JSON.stringify({ role_title: roleTitle, industry: industry || "General", focus: focus || "" }),
    }),
  planWorkflowFromPrompt: (prompt, industry, useDeepResearch) =>
    request("/dsl/plan-from-prompt", {
      method: "POST",
      body: JSON.stringify({ prompt, industry: industry || "General", use_deep_research: !!useDeepResearch }),
    }),
  listWorkflowDSLs: () => request("/dsl"),
  getWorkflowDSL: (dslId) => request(`/dsl/${dslId}`),
  editWorkflowDSL: (dslId, instruction) =>
    request(`/dsl/${dslId}/edit`, { method: "POST", body: JSON.stringify({ instruction }) }),
  validateWorkflowDSL: (dslId) => request(`/dsl/${dslId}/validate`),
  getDSLStateGraph: (dslId) => request(`/dsl/${dslId}/state-graph`),
  runWorkflowDSL: (dslId, seedState) =>
    request(`/dsl/${dslId}/run`, { method: "POST", body: JSON.stringify({ seed_state: seedState || {} }) }),
  resumeWorkflowDSL: (dslId, threadId) =>
    request(`/dsl/${dslId}/resume`, { method: "POST", body: JSON.stringify({ thread_id: threadId }) }),
  exportWorkflowDSLCode: (dslId, filename) => downloadFile(`/dsl/${dslId}/export-code`, filename || `${dslId}_workflow.py`),
  exportWorkflowDSLZip: (dslId, filename) => downloadFile(`/dsl/${dslId}/export-zip`, filename || `${dslId}_workflow_bundle.zip`),
  compileDSLToWorkforce: (dslId) => request(`/dsl/${dslId}/compile-to-workforce`, { method: "POST" }),
};

export function openWorkflowSocket(runId, onEvent) {
  const protocol = window.location.protocol === "https:" ? "wss" : "ws";
  const token = getToken();
  const socket = new WebSocket(
    `${protocol}://${window.location.host}/api/workflows/ws/${runId}?token=${encodeURIComponent(token || "")}`
  );
  socket.onmessage = (msg) => {
    try {
      onEvent(JSON.parse(msg.data));
    } catch {
      // ignore malformed frames
    }
  };
  return socket;
}
