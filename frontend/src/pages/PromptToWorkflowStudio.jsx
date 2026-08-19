import { useEffect, useMemo, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import {
  AlertTriangle, CheckCircle2, Code2, Download, MessageSquareText, PlayCircle,
  Sparkles, Wand2, Waypoints, Workflow,
} from "lucide-react";
import { api } from "../api/client.js";
import StateGraphCanvas from "../components/StateGraphCanvas.jsx";
import StateNodeInspector from "../components/StateNodeInspector.jsx";

export default function PromptToWorkflowStudio() {
  const navigate = useNavigate();
  const location = useLocation();

  const [templates, setTemplates] = useState([]);
  const [prompt, setPrompt] = useState(location.state?.prefillPrompt || "");
  const [industry, setIndustry] = useState("General");
  const [useDeepResearch, setUseDeepResearch] = useState(false);
  const [planning, setPlanning] = useState(false);
  const [error, setError] = useState("");

  const [dsl, setDsl] = useState(null);
  const [validation, setValidation] = useState(null);
  const [research, setResearch] = useState(null);
  const [graph, setGraph] = useState(null);
  const [selectedNode, setSelectedNode] = useState(null);

  const [editInstruction, setEditInstruction] = useState("");
  const [editing, setEditing] = useState(false);
  const [editLog, setEditLog] = useState([]);

  const [seedState, setSeedState] = useState({});
  const [running, setRunning] = useState(false);
  const [runResult, setRunResult] = useState(null);
  const [exportingCode, setExportingCode] = useState(false);
  const [exportingZip, setExportingZip] = useState(false);
  const [compiling, setCompiling] = useState(false);

  useEffect(() => {
    api.listDSLTemplates().then(setTemplates).catch(() => {});
  }, []);

  const seedKeys = useMemo(() => {
    if (!dsl) return [];
    const produced = new Set(dsl.nodes.flatMap((n) => n.output_keys));
    return Object.keys(dsl.state_schema).filter((k) => !produced.has(k));
  }, [dsl]);

  async function refreshGraph(dslId) {
    try {
      setGraph(await api.getDSLStateGraph(dslId));
    } catch {
      // non-fatal -- the rest of the Studio still works without the canvas
    }
  }

  async function handlePlan() {
    if (!prompt.trim()) return;
    setPlanning(true);
    setError("");
    setRunResult(null);
    setEditLog([]);
    try {
      const result = await api.planWorkflowFromPrompt(prompt.trim(), industry, useDeepResearch);
      setDsl(result.dsl);
      setValidation(result.validation);
      setResearch(result.deep_research);
      setSelectedNode(null);
      await refreshGraph(result.dsl.id);
    } catch (err) {
      setError(err.message);
    } finally {
      setPlanning(false);
    }
  }

  async function handleEdit() {
    if (!editInstruction.trim() || !dsl) return;
    setEditing(true);
    setError("");
    try {
      const result = await api.editWorkflowDSL(dsl.id, editInstruction.trim());
      setDsl(result.dsl);
      setValidation(result.validation);
      setEditLog((log) => [...log, {
        instruction: editInstruction.trim(), understood: result.diff.understood, summary: result.diff.summary,
      }]);
      if (result.diff.understood) setEditInstruction("");
      await refreshGraph(result.dsl.id);
    } catch (err) {
      setError(err.message);
    } finally {
      setEditing(false);
    }
  }

  async function handleRun() {
    if (!dsl) return;
    setRunning(true);
    setError("");
    try {
      const result = await api.runWorkflowDSL(dsl.id, seedState);
      setRunResult(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setRunning(false);
    }
  }

  async function handleResume() {
    if (!dsl || !runResult) return;
    setRunning(true);
    setError("");
    try {
      const result = await api.resumeWorkflowDSL(dsl.id, runResult.thread_id);
      setRunResult(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setRunning(false);
    }
  }

  async function handleExportCode() {
    if (!dsl) return;
    setExportingCode(true);
    setError("");
    try {
      await api.exportWorkflowDSLCode(dsl.id);
    } catch (err) {
      setError(err.message);
    } finally {
      setExportingCode(false);
    }
  }

  async function handleExportZip() {
    if (!dsl) return;
    setExportingZip(true);
    setError("");
    try {
      await api.exportWorkflowDSLZip(dsl.id);
    } catch (err) {
      setError(err.message);
    } finally {
      setExportingZip(false);
    }
  }

  async function handleCompileToWorkforce() {
    if (!dsl) return;
    setCompiling(true);
    setError("");
    try {
      const team = await api.compileDSLToWorkforce(dsl.id);
      navigate(`/workforce/${team.id}`, { state: { team } });
    } catch (err) {
      setError(err.message);
    } finally {
      setCompiling(false);
    }
  }

  const errorCount = validation?.issues.filter((i) => i.severity === "error").length || 0;
  const warningCount = validation?.issues.filter((i) => i.severity === "warning").length || 0;
  const isValid = !!validation?.is_valid;

  return (
    <div>
      <div className="page-header">
        <h1 className="page-title">
          <Wand2 size={20} style={{ marginRight: 8, verticalAlign: -3 }} />
          Prompt to Workflow
        </h1>
        <p className="page-subtitle">
          Describe a process in plain English and get a real, validated LangGraph workflow -- with actual
          conditional branches and parallel steps, not just a fixed line -- that you can revise conversationally,
          run, export as code, or turn into an Oorigoo workforce.
        </p>
      </div>

      <div className="card">
        <div className="section-label">Describe the Workflow</div>
        <textarea
          className="field"
          style={{ minHeight: 90, marginBottom: 12 }}
          placeholder='e.g. "Customer support ticket triage with documentation search and escalation to a human on low-confidence answers"'
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
        />

        {templates.length > 0 && (
          <div className="tag-list" style={{ marginBottom: 12 }}>
            {templates.map((t) => (
              <span
                key={t.category}
                className="tag"
                style={{ cursor: "pointer" }}
                title={t.description}
                onClick={() => setPrompt(`${t.name} -- ${t.keywords.slice(0, 3).join(", ")}`)}
              >
                {t.category} ({t.node_count} nodes)
              </span>
            ))}
          </div>
        )}

        <div className="flex-gap" style={{ alignItems: "center", flexWrap: "wrap" }}>
          <input
            className="field" style={{ maxWidth: 220 }} placeholder="Industry (optional)"
            value={industry} onChange={(e) => setIndustry(e.target.value)}
          />
          <label className="row-sub" style={{ display: "flex", alignItems: "center", gap: 6, cursor: "pointer" }}>
            <input type="checkbox" checked={useDeepResearch} onChange={(e) => setUseDeepResearch(e.target.checked)} />
            Enrich with web research (requires OpenRouter configured)
          </label>
          <button className="btn" onClick={handlePlan} disabled={planning || !prompt.trim()} style={{ marginLeft: "auto" }}>
            {planning ? <span className="spinner" /> : <Sparkles size={15} />}
            Plan Workflow
          </button>
        </div>

        {research && (
          <div className="output-block" style={{ marginTop: 14, fontSize: 12.5 }}>
            <strong>Research context:</strong> {research.available ? (research.summary || "No results found.") : "Not used -- " + research.sources_note}
            {research.available && research.summary && <div style={{ marginTop: 6, color: "var(--text-faint)" }}>{research.sources_note}</div>}
          </div>
        )}
      </div>

      {error && (
        <div className="card" style={{ borderColor: "var(--red)", color: "var(--red)", marginTop: 16 }}>{error}</div>
      )}

      {dsl && (
        <>
          <div className="card" style={{ marginTop: 16 }}>
            <div className="flex-between" style={{ marginBottom: 12, flexWrap: "wrap", gap: 10 }}>
              <div>
                <div className="row-title">{dsl.name}</div>
                <div className="row-sub">{dsl.description}</div>
              </div>
              <div className="flex-gap">
                <span className={"badge " + (isValid ? "complete" : "error")}>
                  {isValid ? <CheckCircle2 size={12} style={{ marginRight: 4, verticalAlign: -2 }} /> : <AlertTriangle size={12} style={{ marginRight: 4, verticalAlign: -2 }} />}
                  {isValid ? "Valid" : `${errorCount} error${errorCount === 1 ? "" : "s"}`}
                </span>
                {warningCount > 0 && <span className="badge pending">{warningCount} warning{warningCount === 1 ? "" : "s"}</span>}
              </div>
            </div>

            {validation && validation.issues.length > 0 && (
              <div className="output-block" style={{ marginBottom: 4, fontSize: 12 }}>
                {validation.issues.map((issue, i) => (
                  <div key={i} style={{ color: issue.severity === "error" ? "var(--red)" : "var(--amber)", marginBottom: 4 }}>
                    [{issue.severity}] {issue.message}
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="card" style={{ marginTop: 16 }}>
            <div className="section-label">
              <MessageSquareText size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
              Conversational Graph Engineer
            </div>
            <div className="row-sub" style={{ marginBottom: 10 }}>
              Try: "add a critic node after draft response", "make search docs and draft response parallel",
              "if confidence_score &lt; 0.8, loop back to search docs, else route to human review", "remove the search docs node".
            </div>

            {editLog.length > 0 && (
              <div className="output-block" style={{ marginBottom: 12, maxHeight: 180 }}>
                {editLog.map((entry, i) => (
                  <div key={i} style={{ marginBottom: 8 }}>
                    <div style={{ fontWeight: 600, fontSize: 11, color: "var(--text-dim)" }}>You: {entry.instruction}</div>
                    <div style={{ fontSize: 12, color: entry.understood ? "var(--teal)" : "var(--red)" }}>
                      {entry.understood ? entry.summary.join("; ") : "Didn't recognize a directive in that instruction."}
                    </div>
                  </div>
                ))}
              </div>
            )}

            <div className="flex-gap">
              <input
                className="field" placeholder='Describe the change…'
                value={editInstruction} onChange={(e) => setEditInstruction(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && handleEdit()}
              />
              <button className="btn secondary" onClick={handleEdit} disabled={editing || !editInstruction.trim()}>
                {editing ? <span className="spinner" /> : <MessageSquareText size={14} />} Apply
              </button>
            </div>
          </div>

          <div className="card" style={{ marginTop: 16 }}>
            <div className="flex-between" style={{ marginBottom: 14 }}>
              <div className="section-label" style={{ marginBottom: 0 }}>
                <Waypoints size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
                Workflow Graph
              </div>
              <div className="flex-gap">
                <button className="btn ghost sm" onClick={handleExportCode} disabled={exportingCode || !isValid}>
                  {exportingCode ? <span className="spinner" /> : <Code2 size={13} />} Download .py
                </button>
                <button className="btn ghost sm" onClick={handleExportZip} disabled={exportingZip || !isValid}>
                  {exportingZip ? <span className="spinner" /> : <Download size={13} />} Download ZIP
                </button>
                <button className="btn ghost sm" onClick={handleCompileToWorkforce} disabled={compiling || !isValid}>
                  {compiling ? <span className="spinner" /> : <Workflow size={13} />} Compile to Workforce
                </button>
              </div>
            </div>

            {graph && (
              <div className="state-graph-modal-body">
                <StateGraphCanvas
                  nodes={graph.nodes}
                  edges={graph.edges}
                  selectedNodeId={selectedNode?.id}
                  onNodeClick={setSelectedNode}
                  height={480}
                />
                {selectedNode && <StateNodeInspector node={selectedNode} onClose={() => setSelectedNode(null)} />}
              </div>
            )}
            <div className="row-sub" style={{ marginTop: 10 }}>
              Solid lines are direct steps; teal dashed lines are conditional branches -- their label shows the
              condition that routes down that path.
            </div>
          </div>

          <div className="card" style={{ marginTop: 16 }}>
            <div className="flex-between" style={{ marginBottom: 14 }}>
              <div className="section-label" style={{ marginBottom: 0 }}>Run This Workflow</div>
              <div className="flex-gap">
                {runResult?.status === "paused" && (
                  <button className="btn" onClick={handleResume} disabled={running}>
                    {running ? <span className="spinner" /> : <CheckCircle2 size={15} />} Approve &amp; Continue
                  </button>
                )}
                <button className="btn" onClick={handleRun} disabled={running || !isValid}>
                  {running ? <span className="spinner" /> : <PlayCircle size={15} />} Run Workflow
                </button>
              </div>
            </div>

            {seedKeys.length > 0 && (
              <div className="grid grid-3" style={{ marginBottom: 14 }}>
                {seedKeys.map((key) => (
                  <div key={key}>
                    <div className="row-sub" style={{ marginBottom: 6 }}>{key}</div>
                    <input
                      className="field"
                      value={seedState[key] || ""}
                      onChange={(e) => setSeedState((s) => ({ ...s, [key]: e.target.value }))}
                    />
                  </div>
                ))}
              </div>
            )}

            {runResult && (
              <div className="output-block">
                <div className="flex-between" style={{ marginBottom: 8 }}>
                  <span className={"badge " + (runResult.status === "paused" ? "pending" : "complete")}>{runResult.status}</span>
                  {runResult.status === "paused" && (
                    <span className="row-sub">Paused before: {runResult.next.join(", ")}</span>
                  )}
                </div>
                {runResult.trace.map((step, i) => (
                  <div key={i} style={{ marginBottom: 8 }}>
                    <div style={{ fontWeight: 600, fontSize: 12 }}>{step.label}</div>
                    <div style={{ fontSize: 12, color: "var(--text-faint)" }}>{step.output}</div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
