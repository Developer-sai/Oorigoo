import { useCallback, useMemo, useRef, useState } from "react";
import { Maximize2, ZoomIn, ZoomOut } from "lucide-react";

const NODE_WIDTH = 208;
const NODE_HEIGHT = 68;
const MIN_SCALE = 0.25;
const MAX_SCALE = 2.5;

const CATEGORY_COLOR = {
  control: "#94a3b8",
  context: "#38bdf8",
  tools: "#2dd4bf",
  skills: "#c084fc",
  learning: "#f5a524",
  prompt: "#7c6bff",
  inference: "#6f5cff",
  verification: "#fb923c",
  governance: "#f5455c",
  telemetry: "#22c55e",
  integration: "#38bdf8",
};

const ARCHETYPE_PALETTE = [
  "#7c6bff", "#2dd4bf", "#f5a524", "#f5455c", "#38bdf8",
  "#c084fc", "#fb923c", "#22c55e", "#e879f9", "#facc15", "#94a3b8",
];

function colorFor(category) {
  if (CATEGORY_COLOR[category]) return CATEGORY_COLOR[category];
  let hash = 0;
  for (let i = 0; i < category.length; i++) hash = (hash * 31 + category.charCodeAt(i)) >>> 0;
  return ARCHETYPE_PALETTE[hash % ARCHETYPE_PALETTE.length];
}

function truncate(label, max = 28) {
  if (!label) return "";
  return label.length > max ? label.slice(0, max - 1) + "…" : label;
}

/** Computes each node's bounding box + an offset so every x/y (which can be
 * negative -- Sugiyama layout centers each layer around x=0) lands inside a
 * positive, minimap-friendly coordinate space. */
function useLayout(nodes) {
  return useMemo(() => {
    if (!nodes.length) return { positioned: [], width: 400, height: 300 };
    const xs = nodes.map((n) => n.x || 0);
    const ys = nodes.map((n) => n.y || 0);
    const minX = Math.min(...xs);
    const minY = Math.min(...ys);
    const offsetX = -minX + 40;
    const offsetY = -minY + 40;
    const positioned = nodes.map((n) => ({
      ...n,
      px: (n.x || 0) + offsetX,
      py: (n.y || 0) + offsetY,
    }));
    const width = Math.max(...positioned.map((n) => n.px)) + NODE_WIDTH + 60;
    const height = Math.max(...positioned.map((n) => n.py)) + NODE_HEIGHT + 60;
    return { positioned, width, height };
  }, [nodes]);
}

/** Interactive pan/zoom SVG canvas for a state graph (agent-internal or
 * workforce-pipeline). No external graph/canvas library -- plain SVG with a
 * manually-tracked transform, consistent with this app's existing
 * zero-extra-dependency KnowledgeGraph.jsx renderer, just with real pan/zoom
 * and a minimap added on top. */
export default function StateGraphCanvas({
  nodes = [], edges = [], activeStateId = null, selectedNodeId = null, onNodeClick = () => {}, height = 520,
}) {
  const { positioned, width: graphWidth, height: graphHeight } = useLayout(nodes);
  const [view, setView] = useState({ x: 0, y: 0, scale: 0.85 });
  const [dragging, setDragging] = useState(false);
  const dragOrigin = useRef({ x: 0, y: 0, viewX: 0, viewY: 0 });
  const containerRef = useRef(null);

  const byId = useMemo(() => Object.fromEntries(positioned.map((n) => [n.id, n])), [positioned]);

  const clampScale = (s) => Math.min(MAX_SCALE, Math.max(MIN_SCALE, s));

  const handleWheel = useCallback((e) => {
    e.preventDefault();
    const rect = containerRef.current.getBoundingClientRect();
    const mouseX = e.clientX - rect.left;
    const mouseY = e.clientY - rect.top;
    setView((v) => {
      const nextScale = clampScale(v.scale * (e.deltaY > 0 ? 0.9 : 1.1));
      const worldX = (mouseX - v.x) / v.scale;
      const worldY = (mouseY - v.y) / v.scale;
      return { scale: nextScale, x: mouseX - worldX * nextScale, y: mouseY - worldY * nextScale };
    });
  }, []);

  const handleMouseDown = useCallback((e) => {
    if (e.button !== 0) return;
    setDragging(true);
    dragOrigin.current = { x: e.clientX, y: e.clientY, viewX: view.x, viewY: view.y };
  }, [view.x, view.y]);

  const handleMouseMove = useCallback((e) => {
    if (!dragging) return;
    const dx = e.clientX - dragOrigin.current.x;
    const dy = e.clientY - dragOrigin.current.y;
    setView((v) => ({ ...v, x: dragOrigin.current.viewX + dx, y: dragOrigin.current.viewY + dy }));
  }, [dragging]);

  const stopDragging = useCallback(() => setDragging(false), []);

  const zoomBy = (factor) => setView((v) => ({ ...v, scale: clampScale(v.scale * factor) }));

  const fitToView = useCallback(() => {
    const rect = containerRef.current?.getBoundingClientRect();
    if (!rect || !graphWidth || !graphHeight) {
      setView({ x: 0, y: 0, scale: 0.85 });
      return;
    }
    const scale = clampScale(Math.min(rect.width / graphWidth, rect.height / graphHeight) * 0.92);
    setView({
      x: (rect.width - graphWidth * scale) / 2,
      y: (rect.height - graphHeight * scale) / 2,
      scale,
    });
  }, [graphWidth, graphHeight]);

  const edgeKindStyle = {
    sequential: { stroke: "var(--panel-border)", dash: "none", width: 1.6 },
    retry: { stroke: "var(--amber)", dash: "5 4", width: 1.6 },
    interrupt: { stroke: "var(--red)", dash: "3 3", width: 1.8 },
    conditional: { stroke: "var(--teal)", dash: "6 3", width: 1.8 },
  };

  if (!nodes.length) {
    return <div className="empty-state">No state graph nodes to display.</div>;
  }

  return (
    <div className="state-graph-canvas" style={{ height }}>
      <div className="state-graph-toolbar">
        <button className="btn ghost sm" onClick={() => zoomBy(1.2)} title="Zoom in"><ZoomIn size={14} /></button>
        <button className="btn ghost sm" onClick={() => zoomBy(0.8)} title="Zoom out"><ZoomOut size={14} /></button>
        <button className="btn ghost sm" onClick={fitToView} title="Fit to view"><Maximize2 size={14} /></button>
        <span className="row-sub" style={{ marginLeft: 4 }}>{Math.round(view.scale * 100)}%</span>
      </div>

      <div
        ref={containerRef}
        className="state-graph-viewport"
        onWheel={handleWheel}
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={stopDragging}
        onMouseLeave={stopDragging}
        style={{ cursor: dragging ? "grabbing" : "grab" }}
      >
        <svg width="100%" height="100%">
          <defs>
            <marker id="sg-arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
              <path d="M0,0 L8,4 L0,8 Z" fill="var(--text-faint)" />
            </marker>
            <pattern id="sg-grid" width="24" height="24" patternUnits="userSpaceOnUse">
              <circle cx="1.5" cy="1.5" r="1.2" fill="rgba(255,255,255,0.06)" />
            </pattern>
          </defs>
          <rect width="100%" height="100%" fill="url(#sg-grid)" />
          <g transform={`translate(${view.x}, ${view.y}) scale(${view.scale})`}>
            {edges.map((edge, i) => {
              const s = byId[edge.source];
              const t = byId[edge.target];
              if (!s || !t) return null;
              const style = edgeKindStyle[edge.kind] || edgeKindStyle.sequential;
              const sx = s.px + NODE_WIDTH / 2;
              const sy = s.py + NODE_HEIGHT;
              const tx = t.px + NODE_WIDTH / 2;
              const ty = t.py;
              const isRetry = edge.kind === "retry";
              const midY = isRetry ? Math.min(sy, ty) - 40 : (sy + ty) / 2;
              const path = isRetry
                ? `M ${sx + NODE_WIDTH / 2} ${s.py + NODE_HEIGHT / 2} C ${sx + 140} ${s.py + NODE_HEIGHT / 2}, ${tx + 140} ${t.py + NODE_HEIGHT / 2}, ${tx + NODE_WIDTH / 2} ${t.py + NODE_HEIGHT / 2}`
                : `M ${sx} ${sy} C ${sx} ${midY}, ${tx} ${midY}, ${tx} ${ty}`;
              return (
                <g key={i}>
                  <path
                    d={path} fill="none" stroke={style.stroke} strokeWidth={style.width}
                    strokeDasharray={style.dash === "none" ? undefined : style.dash}
                    markerEnd="url(#sg-arrow)" opacity={0.8}
                  />
                  {edge.relation && (
                    <text
                      x={isRetry ? tx + 145 : (sx + tx) / 2} y={isRetry ? (s.py + t.py) / 2 : midY}
                      fontSize={9.5} fill={style.stroke} textAnchor="middle"
                      style={{ paintOrder: "stroke", stroke: "var(--bg)", strokeWidth: 3 }}
                    >
                      {edge.relation}
                    </text>
                  )}
                </g>
              );
            })}

            {positioned.map((node) => {
              const color = colorFor(node.category);
              const isActive = node.id === activeNodeId;
              const isSelected = node.id === selectedNodeId;
              return (
                <g
                  key={node.id}
                  transform={`translate(${node.px}, ${node.py})`}
                  onClick={() => onNodeClick(node)}
                  style={{ cursor: "pointer" }}
                >
                  {isActive && (
                    <rect
                      x={-4} y={-4} width={NODE_WIDTH + 8} height={NODE_HEIGHT + 8} rx={14}
                      fill="none" stroke={color} strokeWidth={2} className="state-node-pulse"
                    />
                  )}
                  <rect
                    width={NODE_WIDTH} height={NODE_HEIGHT} rx={12}
                    fill="var(--bg-elevated)"
                    stroke={isSelected ? color : "var(--panel-border)"}
                    strokeWidth={isSelected ? 2.2 : 1.3}
                  />
                  <rect width={5} height={NODE_HEIGHT} rx={2.5} fill={color} />
                  <text x={16} y={22} fontSize={12.5} fontWeight={600} fill="var(--text)">
                    {truncate(node.label, 24)}
                  </text>
                  <text x={16} y={38} fontSize={10} fill="var(--text-faint)">
                    {(node.category || "").replace(/_/g, " ")}
                  </text>
                  {node.requires_human_approval && (
                    <text x={16} y={54} fontSize={9.5} fill="var(--red)">requires approval</text>
                  )}
                  {node.services && node.services.length > 0 && (
                    <text x={16} y={54} fontSize={9.5} fill="var(--text-faint)">
                      {node.services.length} service{node.services.length > 1 ? "s" : ""}
                    </text>
                  )}
                </g>
              );
            })}
          </g>
        </svg>

        <svg className="state-graph-minimap" viewBox={`0 0 ${graphWidth} ${graphHeight}`} preserveAspectRatio="xMidYMid meet">
          <rect width={graphWidth} height={graphHeight} fill="var(--bg-elevated)" />
          {positioned.map((node) => (
            <rect
              key={node.id} x={node.px} y={node.py} width={NODE_WIDTH} height={NODE_HEIGHT} rx={6}
              fill={colorFor(node.category)} opacity={node.id === activeNodeId ? 1 : 0.55}
            />
          ))}
        </svg>
      </div>
    </div>
  );
}
