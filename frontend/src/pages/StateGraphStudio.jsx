import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Code2, Download, FileJson, GitBranch, Image, PlayCircle, Workflow } from "lucide-react";
import { api } from "../api/client.js";
import StateGraphCanvas from "../components/StateGraphCanvas.jsx";
import StateNodeInspector from "../components/StateNodeInspector.jsx";
import StateSimulationPlayer from "../components/StateSimulationPlayer.jsx";
import { toMermaid, toSvgString, downloadText } from "../utils/stateGraphExport.js";

const ARCHETYPES = [
  "specialist", "analyst", "research", "quality", "operations",
  "compliance", "reporting", "root_cause", "documentation", "security", "human_review",
];

export default function StateGraphStudio() {
  const [searchParams, setSearchParams] = useSearchParams();

  const [teams, setTeams] = useState([]);
  const [source, setSource] = useState(searchParams.get("archetype") ? "archetype" : "team");
  const [selectedTeamId, setSelectedTeamId] = useState(searchParams.get("team") || "");
  const [selectedArchetype, setSelectedArchetype] = useState(searchParams.get("archetype") || "analyst");
  const [viewMode, setViewMode] = useState(searchParams.get("agent") ? "agent" : "workforce");
  const [selectedAgentId, setSelectedAgentId] = useState(searchParams.get("agent") || "");

  const [workforceGraph, setWorkforceGraph] = useState(null);
  const [archetypeGraph, setArchetypeGraph] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const [selectedNode, setSelectedNode] = useState(null);
  const [simSteps, setSimSteps] = useState([]);
  const [simLoading, setSimLoading] = useState(false);
  const [activeIndex, setActiveIndex] = useState(null);

  useEffect(() => {
    api.listWorkforces().then((list) => {
      setTeams(list);
      if (!selectedTeamId && list.length > 0 && source === "team") setSelectedTeamId(list[0].id);
    }).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (source !== "team" || !selectedTeamId) return;
    setLoading(true);
    setError("");
    api.getWorkforceStateGraph(selectedTeamId)
      .then((g) => {
        setWorkforceGraph(g);
        if (viewMode === "agent" && !selectedAgentId && g.nodes.length > 2) {
          const firstAgent = g.nodes.find((n) => n.id !== "__start__" && n.id !== "__end__" && n.id !== "__integrations__");
          if (firstAgent) setSelectedAgentId(firstAgent.id);
        }
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [source, selectedTeamId]);

  useEffect(() => {
    if (source !== "archetype" || !selectedArchetype) return;
    setLoading(true);
    setError("");
    api.getArchetypeStateGraph(selectedArchetype)
      .then(setArchetypeGraph)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [source, selectedArchetype]);

  useEffect(() => {
    setSelectedNode(null);
    setSimSteps([]);
    setActiveIndex(null);
  }, [source, selectedTeamId, selectedArchetype, viewMode, selectedAgentId]);

  useEffect(() => {
    const params = {};
    if (source === "archetype") {
      params.archetype = selectedArchetype;
    } else if (selectedTeamId) {
      params.team = selectedTeamId;
      if (viewMode === "agent" && selectedAgentId) params.agent = selectedAgentId;
    }
    setSearchParams(params, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [source, selectedTeamId, selectedArchetype, viewMode, selectedAgentId]);

  const displayGraph = useMemo(() => {
    if (source === "archetype") return archetypeGraph;
    if (viewMode === "workforce") return workforceGraph;
    return workforceGraph?.agent_graphs?.[selectedAgentId] || null;
  }, [source, archetypeGraph, workforceGraph, viewMode, selectedAgentId]);

  const canSimulateOrExportCode = source === "archetype" || (viewMode === "agent" && !!selectedAgentId);

  const handleNodeClick = useCallback((node) => {
    if (source === "team" && viewMode === "workforce" && !["__start__", "__end__", "__integrations__"].includes(node.id)) {
      setViewMode("agent");
      setSelectedAgentId(node.id);
      return;
    }
    setSelectedNode(node);
  }, [source, viewMode]);

  async function handleRunSimulation() {
    setSimLoading(true);
    setError("");
    try {
      const entityType = source === "archetype" ? "archetype" : "agent";
      const entityId = source === "archetype" ? selectedArchetype : selectedAgentId;
      const result = await api.simulateStateGraph(entityType, entityId);
      setSimSteps(result.steps);
    } catch (err) {
      setError(err.message);
    } finally {
      setSimLoading(false);
    }
  }

  async function handleExportCode() {
    try {
      if (source === "archetype") {
        await api.exportArchetypeStateGraphCode(selectedArchetype);
      } else {
        await api.exportAgentStateGraphCode(selectedTeamId, selectedAgentId);
      }
    } catch (err) {
      setError(err.message);
    }
  }

  function handleExportJson() {
    if (!displayGraph) return;
    downloadText(`state-graph-${displayGraph.agent_id || displayGraph.team_id || "graph"}.json`, JSON.stringify(displayGraph, null, 2), "application/json");
  }

  function handleExportMermaid() {
    if (!displayGraph) return;
    downloadText(`state-graph-${displayGraph.agent_id || displayGraph.team_id || "graph"}.mmd`, toMermaid(displayGraph.nodes, displayGraph.edges), "text/plain");
  }

  function handleExportSvg() {
    if (!displayGraph) return;
    const title = displayGraph.agent_name || displayGraph.team_name || "State Graph";
    downloadText(`state-graph-${displayGraph.agent_id || displayGraph.team_id || "graph"}.svg`, toSvgString(displayGraph.nodes, displayGraph.edges, title), "image/svg+xml");
  }

  const activeStateId = activeIndex != null ? simSteps[activeIndex]?.state_id : null;

  return (
    <div>
      <div className="page-header">
        <h1 className="page-title">
          <Workflow size={20} style={{ marginRight: 8, verticalAlign: -3 }} />
          State Graph Studio
        </h1>
        <p className="page-subtitle">
          Every agent's real LangGraph execution lifecycle -- 10 states from context packing through bounded
          self-correction to telemetry emit -- plus the team-level pipeline that sequences them, made visual.
        </p>
      </div>

      <div className="card">
        <div className="grid grid-3" style={{ alignItems: "end" }}>
          <div>
            <div className="row-sub" style={{ marginBottom: 6 }}>Source</div>
            <select className="field" value={source} onChange={(e) => setSource(e.target.value)}>
              <option value="team">Generated Workforce</option>
              <option value="archetype">Built-in Archetype</option>
            </select>
          </div>

          {source === "team" ? (
            <div>
              <div className="row-sub" style={{ marginBottom: 6 }}>Workforce Team</div>
              <select className="field" value={selectedTeamId} onChange={(e) => { setSelectedTeamId(e.target.value); setSelectedAgentId(""); }}>
                {teams.length === 0 && <option value="">No workforces yet</option>}
                {teams.map((t) => (
                  <option key={t.id} value={t.id}>{t.name}</option>
                ))}
              </select>
            </div>
          ) : (
            <div>
              <div className="row-sub" style={{ marginBottom: 6 }}>Archetype</div>
              <select className="field" value={selectedArchetype} onChange={(e) => setSelectedArchetype(e.target.value)}>
                {ARCHETYPES.map((a) => (
                  <option key={a} value={a}>{a.replace(/_/g, " ")}</option>
                ))}
              </select>
            </div>
          )}

          {source === "team" && (
            <div>
              <div className="row-sub" style={{ marginBottom: 6 }}>View Mode</div>
              <div className="flex-gap">
                <button
                  className={"btn sm" + (viewMode === "workforce" ? "" : " ghost")}
                  onClick={() => setViewMode("workforce")}
                >
                  <GitBranch size={13} /> Pipeline
                </button>
                <button
                  className={"btn sm" + (viewMode === "agent" ? "" : " ghost")}
                  onClick={() => setViewMode("agent")}
                  disabled={!workforceGraph || workforceGraph.nodes.length <= 2}
                >
                  <Workflow size={13} /> Agent Deep-Dive
                </button>
              </div>
            </div>
          )}
        </div>

        {source === "team" && viewMode === "agent" && workforceGraph && (
          <div style={{ marginTop: 14 }}>
            <div className="row-sub" style={{ marginBottom: 6 }}>Agent</div>
            <select className="field" value={selectedAgentId} onChange={(e) => setSelectedAgentId(e.target.value)}>
              {workforceGraph.nodes
                .filter((n) => !["__start__", "__end__", "__integrations__"].includes(n.id))
                .map((n) => (
                  <option key={n.id} value={n.id}>{n.label}</option>
                ))}
            </select>
          </div>
        )}
      </div>

      <div className="card" style={{ marginTop: 16 }}>
        <div className="flex-between" style={{ marginBottom: 14, flexWrap: "wrap", gap: 10 }}>
          <div className="section-label" style={{ marginBottom: 0 }}>
            {displayGraph ? (displayGraph.agent_name || displayGraph.team_name) : "Graph"}
          </div>
          <div className="flex-gap" style={{ flexWrap: "wrap" }}>
            <button className="btn sm" onClick={handleRunSimulation} disabled={!canSimulateOrExportCode || simLoading}>
              {simLoading ? <span className="spinner" /> : <PlayCircle size={13} />} Run Simulation
            </button>
            <button className="btn ghost sm" onClick={handleExportCode} disabled={!canSimulateOrExportCode} title="Export standalone LangGraph Python">
              <Code2 size={13} /> Export .py
            </button>
            <button className="btn ghost sm" onClick={handleExportJson} disabled={!displayGraph}>
              <FileJson size={13} /> JSON
            </button>
            <button className="btn ghost sm" onClick={handleExportMermaid} disabled={!displayGraph}>
              <Download size={13} /> Mermaid
            </button>
            <button className="btn ghost sm" onClick={handleExportSvg} disabled={!displayGraph}>
              <Image size={13} /> SVG
            </button>
          </div>
        </div>

        {error && <div className="row-sub" style={{ color: "var(--red)", marginBottom: 12 }}>{error}</div>}
        {loading && <div className="empty-state">Loading state graph…</div>}

        {!loading && displayGraph && (
          <div className="state-graph-studio-body">
            <StateGraphCanvas
              nodes={displayGraph.nodes}
              edges={displayGraph.edges}
              activeStateId={activeStateId}
              selectedNodeId={selectedNode?.id}
              onNodeClick={handleNodeClick}
              height={560}
            />
            {selectedNode && <StateNodeInspector node={selectedNode} onClose={() => setSelectedNode(null)} />}
          </div>
        )}

        {!loading && !displayGraph && !error && (
          <div className="empty-state">
            {source === "team" && teams.length === 0
              ? "No workforces yet -- generate one from Document Ingestion first."
              : "Select a team or archetype above to view its state graph."}
          </div>
        )}
      </div>

      {simSteps.length > 0 && (
        <StateSimulationPlayer steps={simSteps} onActiveIndexChange={setActiveIndex} />
      )}
    </div>
  );
}
