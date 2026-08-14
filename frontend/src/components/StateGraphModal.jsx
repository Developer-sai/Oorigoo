import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ExternalLink, X } from "lucide-react";
import { api } from "../api/client.js";
import StateGraphCanvas from "./StateGraphCanvas.jsx";
import StateNodeInspector from "./StateNodeInspector.jsx";

/** Instant popup viewer for a single agent's or archetype's state graph,
 * usable from anywhere in the app (Workforce Studio, Skills Hub) without
 * navigating away. Full editing/simulation lives in the dedicated
 * State Graph Studio page -- this modal links there rather than
 * duplicating every control. */
export default function StateGraphModal({ open, onClose, mode, teamId, agentId, archetype }) {
  const [graph, setGraph] = useState(null);
  const [error, setError] = useState("");
  const [selectedNode, setSelectedNode] = useState(null);

  useEffect(() => {
    if (!open) return;
    setGraph(null);
    setError("");
    setSelectedNode(null);
    const request =
      mode === "agent" ? api.getAgentStateGraph(teamId, agentId)
      : mode === "workforce" ? api.getWorkforceStateGraph(teamId)
      : api.getArchetypeStateGraph(archetype);
    request.then(setGraph).catch((err) => setError(err.message));
  }, [open, mode, teamId, agentId, archetype]);

  if (!open) return null;

  const studioLink =
    mode === "agent" ? `/state-graphs?team=${teamId}&agent=${agentId}`
    : mode === "workforce" ? `/state-graphs?team=${teamId}`
    : `/state-graphs?archetype=${archetype}`;

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-panel" onClick={(e) => e.stopPropagation()}>
        <div className="flex-between" style={{ marginBottom: 14 }}>
          <div>
            <div className="row-title" style={{ fontSize: 16 }}>
              {graph ? graph.agent_name || graph.team_name : "State Graph"}
            </div>
            <div className="row-sub">
              {graph ? `${graph.nodes.length} states` : "Loading…"}
            </div>
          </div>
          <div className="flex-gap">
            <Link to={studioLink} className="btn ghost sm" onClick={onClose}>
              <ExternalLink size={13} /> Open in Studio
            </Link>
            <button className="btn ghost sm" onClick={onClose}><X size={14} /></button>
          </div>
        </div>

        {error && <div className="empty-state">{error}</div>}
        {!error && !graph && <div className="empty-state">Loading state graph…</div>}

        {graph && (
          <div className="state-graph-modal-body">
            <StateGraphCanvas
              nodes={graph.nodes}
              edges={graph.edges}
              selectedNodeId={selectedNode?.id}
              onNodeClick={setSelectedNode}
              height={420}
            />
            {selectedNode && (
              <StateNodeInspector node={selectedNode} onClose={() => setSelectedNode(null)} />
            )}
          </div>
        )}
      </div>
    </div>
  );
}
