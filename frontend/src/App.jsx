import { Navigate, NavLink, Route, Routes, useLocation } from "react-router-dom";
import {
  BarChart3, Boxes, Building2, Cpu, FileStack, Gauge, GitBranch, LogOut, Network, ShieldCheck, Wand2, Workflow, Waypoints,
} from "lucide-react";
import { AuthProvider, useAuth } from "./context/AuthContext.jsx";
import Login from "./pages/Login.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import DocumentIngestion from "./pages/DocumentIngestion.jsx";
import WorkforceStudio from "./pages/WorkforceStudio.jsx";
import GovernanceConsole from "./pages/GovernanceConsole.jsx";
import ExecutionTracker from "./pages/ExecutionTracker.jsx";
import KnowledgeGraph from "./pages/KnowledgeGraph.jsx";
import CompanyHub from "./pages/CompanyHub.jsx";
import ROIMetrics from "./pages/ROIMetrics.jsx";
import ModelRouter from "./pages/ModelRouter.jsx";
import SkillsHub from "./pages/SkillsHub.jsx";
import StateGraphStudio from "./pages/StateGraphStudio.jsx";
import PromptToWorkflowStudio from "./pages/PromptToWorkflowStudio.jsx";

const NAV_ITEMS = [
  { to: "/", label: "Dashboard", icon: Gauge, end: true },
  { to: "/company", label: "Company Hub", icon: Building2 },
  { to: "/ingest", label: "Document Ingestion", icon: FileStack },
  { to: "/prompt-to-workflow", label: "Prompt to Workflow", icon: Wand2 },
  { to: "/workforce", label: "Workforce Studio", icon: GitBranch },
  { to: "/governance", label: "Governance Console", icon: ShieldCheck },
  { to: "/runs", label: "Execution Tracker", icon: Workflow },
  { to: "/knowledge-graph", label: "Knowledge Graph", icon: Network },
  { to: "/skills", label: "Agent Skills", icon: Boxes },
  { to: "/state-graphs", label: "State Graphs", icon: Waypoints },
  { to: "/roi", label: "Enterprise ROI", icon: BarChart3 },
  { to: "/router", label: "Model Router", icon: Cpu },
];

function ProtectedShell() {
  const { user, loading, logout } = useAuth();
  const location = useLocation();

  if (loading) return null;
  if (!user) return <Navigate to="/login" state={{ from: location.pathname }} replace />;

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">O</div>
          <div>
            <div className="brand-name">Oorigoo</div>
            <div className="brand-sub">AI Workforce OS</div>
          </div>
        </div>
        {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            className={({ isActive }) => "nav-link" + (isActive ? " active" : "")}
          >
            <Icon size={16} />
            {label}
          </NavLink>
        ))}

        <div style={{ marginTop: "auto", paddingTop: 16 }}>
          <div className="row-sub" style={{ padding: "0 12px", marginBottom: 4 }}>
            {user.full_name}
          </div>
          <div className="row-sub" style={{ padding: "0 12px", marginBottom: 10, textTransform: "capitalize" }}>
            {user.role}
          </div>
          <button className="nav-link" style={{ width: "100%", border: "none", cursor: "pointer" }} onClick={logout}>
            <LogOut size={16} />
            Sign Out
          </button>
        </div>
      </aside>
      <main className="main">
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/company" element={<CompanyHub />} />
          <Route path="/ingest" element={<DocumentIngestion />} />
          <Route path="/prompt-to-workflow" element={<PromptToWorkflowStudio />} />
          <Route path="/workforce" element={<WorkforceStudio />} />
          <Route path="/workforce/:teamId" element={<WorkforceStudio />} />
          <Route path="/governance" element={<GovernanceConsole />} />
          <Route path="/runs" element={<ExecutionTracker />} />
          <Route path="/runs/:runId" element={<ExecutionTracker />} />
          <Route path="/knowledge-graph" element={<KnowledgeGraph />} />
          <Route path="/skills" element={<SkillsHub />} />
          <Route path="/state-graphs" element={<StateGraphStudio />} />
          <Route path="/roi" element={<ROIMetrics />} />
          <Route path="/router" element={<ModelRouter />} />
        </Routes>
      </main>
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/*" element={<ProtectedShell />} />
      </Routes>
    </AuthProvider>
  );
}
