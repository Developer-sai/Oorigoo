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
  loadDemoDocument: () => request("/documents/demo", { method: "POST" }),

  generateWorkforce: (role) =>
    request("/workforce/generate", { method: "POST", body: JSON.stringify(role) }),
  listWorkforces: () => request("/workforce"),
  getWorkforce: (id) => request(`/workforce/${id}`),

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

  generateAIDEVenture: (body) => request("/aide/generate", { method: "POST", body: JSON.stringify(body) }),
  listAIDEVentures: () => request("/aide/ventures"),
  getAIDEVenture: (id) => request(`/aide/ventures/${id}`),
};

export function openWorkflowSocket(runId, onEvent) {
  const protocol = window.location.protocol === "https:" ? "wss" : "ws";
  const socket = new WebSocket(`${protocol}://${window.location.host}/api/workflows/ws/${runId}`);
  socket.onmessage = (msg) => {
    try {
      onEvent(JSON.parse(msg.data));
    } catch {
      // ignore malformed frames
    }
  };
  return socket;
}
