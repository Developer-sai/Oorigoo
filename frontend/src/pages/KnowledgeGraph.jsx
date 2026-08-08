import { useEffect, useMemo, useState } from "react";
import { Network } from "lucide-react";
import { api } from "../api/client.js";

const COLUMN_BY_KIND = {
  department: 0,
  role: 1,
  kpi: 2,
  rule: 2,
  skill: 2,
  document: 2,
  workforce: 2,
  agent: 3,
};

const COLOR_BY_KIND = {
  department: "#2dd4bf",
  role: "#7c6bff",
  kpi: "#f5a524",
  rule: "#f5455c",
  skill: "#38bdf8",
  document: "#94a3b8",
  workforce: "#fb923c",
  agent: "#c084fc",
};

const KIND_ORDER = ["kpi", "rule", "skill", "document", "workforce"];
const COLUMN_WIDTH = 260;
const ROW_HEIGHT = 46;
const NODE_WIDTH = 190;

function truncate(label, max = 26) {
  return label.length > max ? label.slice(0, max - 1) + "…" : label;
}

function layout(nodes, edges) {
  const columns = {};
  for (const node of nodes) {
    const col = COLUMN_BY_KIND[node.kind] ?? 1;
    columns[col] = columns[col] || [];
    columns[col].push(node);
  }
  Object.values(columns).forEach((col) =>
    col.sort((a, b) => KIND_ORDER.indexOf(a.kind) - KIND_ORDER.indexOf(b.kind) || a.label.localeCompare(b.label))
  );

  const positions = {};
  const maxRows = Math.max(1, ...Object.values(columns).map((c) => c.length));
  Object.entries(columns).forEach(([col, colNodes]) => {
    colNodes.forEach((node, i) => {
      positions[node.id] = {
        x: Number(col) * COLUMN_WIDTH + 100,
        y: (i + 0.6) * ROW_HEIGHT,
      };
    });
  });

  const height = Math.max(320, maxRows * ROW_HEIGHT + 40);
  const width = (Math.max(...Object.keys(columns).map(Number)) + 1) * COLUMN_WIDTH + 160;
  return { positions, width, height };
}

export default function KnowledgeGraph() {
  const [graph, setGraph] = useState(null);
  const [departments, setDepartments] = useState([]);
  const [error, setError] = useState("");
  const [hovered, setHovered] = useState(null);

  useEffect(() => {
    api.getKnowledgeGraph().then(setGraph).catch((err) => setError(err.message));
    api.getDepartments().then(setDepartments).catch(() => {});
  }, []);

  const { positions, width, height } = useMemo(
    () => (graph ? layout(graph.nodes, graph.edges) : { positions: {}, width: 0, height: 0 }),
    [graph]
  );

  if (error) return <div className="empty-state">{error}</div>;
  if (!graph) return <div className="empty-state">Loading knowledge graph…</div>;

  if (graph.nodes.length === 0) {
    return (
      <div>
        <div className="page-header">
          <h1 className="page-title">Knowledge Graph</h1>
          <p className="page-subtitle">Organization mapping across every role and document Oorigoo has processed.</p>
        </div>
        <div className="empty-state">
          No data yet. Generate a workforce from Document Ingestion to populate the graph.
        </div>
      </div>
    );
  }

  return (
    <div>
      <div className="page-header">
        <h1 className="page-title">
          <Network size={20} style={{ marginRight: 8, verticalAlign: -3 }} />
          Knowledge Graph
        </h1>
        <p className="page-subtitle">
          Every role, document, KPI, rule, skill, workforce, and agent Oorigoo has generated — connected.
          Shared nodes across roles are how organization mapping emerges.
        </p>
      </div>

      <div className="grid grid-3" style={{ marginBottom: 16 }}>
        <div className="card stat-card">
          <div className="stat-label">Entities</div>
          <div className="stat-value accent">{graph.nodes.length}</div>
        </div>
        <div className="card stat-card">
          <div className="stat-label">Relationships</div>
          <div className="stat-value accent">{graph.edges.length}</div>
        </div>
        <div className="card stat-card">
          <div className="stat-label">Departments</div>
          <div className="stat-value">{departments.length}</div>
        </div>
      </div>

      <div className="card" style={{ overflowX: "auto" }}>
        <div className="section-label">Graph</div>
        <svg width={width} height={height} style={{ display: "block" }}>
          {graph.edges.map((edge, i) => {
            const s = positions[edge.source];
            const t = positions[edge.target];
            if (!s || !t) return null;
            const dim = hovered && hovered !== edge.source && hovered !== edge.target;
            const midX = (s.x + NODE_WIDTH + t.x) / 2;
            return (
              <path
                key={i}
                d={`M ${s.x + NODE_WIDTH} ${s.y} C ${midX} ${s.y}, ${midX} ${t.y}, ${t.x} ${t.y}`}
                fill="none"
                stroke="var(--panel-border)"
                strokeWidth={1.5}
                opacity={dim ? 0.12 : 0.55}
              />
            );
          })}
          {graph.nodes.map((node) => {
            const pos = positions[node.id];
            if (!pos) return null;
            const color = COLOR_BY_KIND[node.kind] || "#888";
            const dim = hovered && hovered !== node.id;
            return (
              <g
                key={node.id}
                transform={`translate(${pos.x}, ${pos.y - 16})`}
                opacity={dim ? 0.3 : 1}
                onMouseEnter={() => setHovered(node.id)}
                onMouseLeave={() => setHovered(null)}
                style={{ cursor: "default" }}
              >
                <rect
                  width={NODE_WIDTH}
                  height={32}
                  rx={8}
                  fill="var(--bg-elevated)"
                  stroke={color}
                  strokeWidth={1.4}
                />
                <circle cx={14} cy={16} r={4} fill={color} />
                <title>{node.label}</title>
                <text x={26} y={20} fontSize={11.5} fill="var(--text)">
                  {truncate(node.label)}
                </text>
              </g>
            );
          })}
        </svg>
        <div className="flex-gap" style={{ marginTop: 16, flexWrap: "wrap" }}>
          {Object.entries(COLOR_BY_KIND).map(([kind, color]) => (
            <span className="tag" key={kind} style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
              <span style={{ width: 8, height: 8, borderRadius: "50%", background: color, display: "inline-block" }} />
              {kind}
            </span>
          ))}
        </div>
      </div>

      <div className="card">
        <div className="section-label">Departments</div>
        {departments.map((d) => (
          <div className="list-row" key={d.department}>
            <div>
              <div className="row-title">{d.department}</div>
              <div className="row-sub">{d.roles.join(", ")}</div>
            </div>
            <span className="badge running">{d.role_count} role{d.role_count === 1 ? "" : "s"}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
