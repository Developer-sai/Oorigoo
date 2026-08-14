import { useEffect, useRef, useState } from "react";
import { Boxes, Check, Download, Sparkles, Upload, Waypoints, X } from "lucide-react";
import { api } from "../api/client.js";
import StateGraphModal from "../components/StateGraphModal.jsx";

const ARCHETYPES = [
  "specialist", "analyst", "research", "quality", "operations",
  "compliance", "reporting", "root_cause", "documentation", "security", "human_review",
];

const SKILL_MD_TEMPLATE = `---
name: my-skill
description: Describe what this skill does and when to use it. Be specific -- agents match tasks against this text.
---

# My Skill

Step-by-step instructions for the agent to follow.
`;

export default function SkillsHub() {
  const [skills, setSkills] = useState([]);
  const [error, setError] = useState("");
  const [uploading, setUploading] = useState(false);
  const fileInputRef = useRef(null);

  const [draft, setDraft] = useState(SKILL_MD_TEMPLATE);
  const [validation, setValidation] = useState(null);
  const [validating, setValidating] = useState(false);

  const [bindingId, setBindingId] = useState(null);
  const [bindSelection, setBindSelection] = useState([]);

  const [learningRecords, setLearningRecords] = useState([]);
  const [distillingId, setDistillingId] = useState(null);
  const [stateGraphArchetype, setStateGraphArchetype] = useState(null);

  async function refresh() {
    try {
      const [skillList, records] = await Promise.all([api.listSkills(), api.getLearningRecords()]);
      setSkills(skillList);
      setLearningRecords(records.slice(0, 8));
    } catch (err) {
      setError(err.message);
    }
  }

  useEffect(() => {
    refresh();
  }, []);

  async function handleUpload(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setError("");
    try {
      await api.uploadSkill(file);
      await refresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  }

  async function handleValidate() {
    setValidating(true);
    try {
      const result = await api.validateSkill(draft);
      setValidation(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setValidating(false);
    }
  }

  async function handleCreateFromDraft() {
    if (!validation?.is_valid) {
      await handleValidate();
      return;
    }
    setUploading(true);
    try {
      const file = new File([draft], "SKILL.md", { type: "text/markdown" });
      await api.uploadSkill(file);
      await refresh();
      setDraft(SKILL_MD_TEMPLATE);
      setValidation(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setUploading(false);
    }
  }

  function startBinding(skill) {
    setBindingId(skill.id);
    setBindSelection(skill.bound_archetypes || []);
  }

  async function saveBinding() {
    try {
      await api.bindSkill(bindingId, bindSelection);
      setBindingId(null);
      await refresh();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleDistill(recordId) {
    setDistillingId(recordId);
    setError("");
    try {
      await api.distillSkill(recordId);
      await refresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setDistillingId(null);
    }
  }

  return (
    <div>
      <div className="page-header">
        <h1 className="page-title">Agent Skills</h1>
        <p className="page-subtitle">
          Open <a href="https://agentskills.io" target="_blank" rel="noreferrer" style={{ color: "var(--accent)" }}>agentskills.io</a>-standard
          skills: import, validate, bind to agent archetypes, and export as portable packages usable in Claude Code, Cursor, Copilot, or Goose.
        </p>
      </div>

      {error && (
        <div className="card" style={{ borderColor: "var(--red)", color: "var(--red)" }}>
          {error}
        </div>
      )}

      <div className="card">
        <div className="section-label">
          <Waypoints size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
          Built-in Archetypes
        </div>
        <div className="row-sub" style={{ marginBottom: 12 }}>
          Every archetype's real internal execution state graph -- context packing, tool resolution, skill
          activation, model inference, bounded self-correction, and telemetry emit.
        </div>
        <div className="grid grid-4">
          {ARCHETYPES.map((a) => (
            <div className="card" key={a} style={{ background: "var(--bg-elevated)", padding: 14 }}>
              <div className="row-title" style={{ fontSize: 13, textTransform: "capitalize" }}>{a.replace(/_/g, " ")}</div>
              <button className="btn ghost sm" style={{ marginTop: 10, width: "100%" }} onClick={() => setStateGraphArchetype(a)}>
                <Waypoints size={12} /> View State Graph
              </button>
            </div>
          ))}
        </div>
      </div>

      <div className="grid grid-2">
        <div className="card">
          <div className="flex-between" style={{ marginBottom: 12 }}>
            <div className="section-label" style={{ marginBottom: 0 }}>
              <Boxes size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
              Registered Skills ({skills.length})
            </div>
            <label className="btn secondary" style={{ cursor: "pointer" }}>
              {uploading ? <span className="spinner" /> : <Upload size={14} />} Import (.md / .zip)
              <input
                ref={fileInputRef}
                type="file"
                accept=".md,.zip"
                style={{ display: "none" }}
                onChange={handleUpload}
                disabled={uploading}
              />
            </label>
          </div>

          {skills.length === 0 ? (
            <div className="empty-state">No skills registered yet. Import a SKILL.md or .zip package to start.</div>
          ) : (
            skills.map((skill) => (
              <div className="card" key={skill.id} style={{ background: "var(--bg-elevated)" }}>
                <div className="flex-between">
                  <div>
                    <div className="row-title">{skill.frontmatter.name}</div>
                    <div className="row-sub" style={{ marginTop: 4, maxWidth: 480 }}>{skill.frontmatter.description}</div>
                  </div>
                  <span className={"badge " + (skill.source === "distilled" ? "modified" : "complete")}>{skill.source}</span>
                </div>

                <div className="tag-list">
                  {(skill.bound_archetypes.length ? skill.bound_archetypes : ["all archetypes"]).map((a) => (
                    <span className="tag" key={a}>{a}</span>
                  ))}
                  {skill.frontmatter.license && <span className="tag">license: {skill.frontmatter.license}</span>}
                  {skill.resource_files.length > 0 && <span className="tag">{skill.resource_files.length} resource file(s)</span>}
                </div>

                {bindingId === skill.id ? (
                  <div style={{ marginTop: 10 }}>
                    <div className="tag-list" style={{ marginBottom: 10 }}>
                      {ARCHETYPES.map((a) => (
                        <label key={a} style={{ display: "flex", alignItems: "center", gap: 4, fontSize: 12, color: "var(--text-dim)" }}>
                          <input
                            type="checkbox"
                            checked={bindSelection.includes(a)}
                            onChange={(e) =>
                              setBindSelection((sel) => (e.target.checked ? [...sel, a] : sel.filter((x) => x !== a)))
                            }
                          />
                          {a}
                        </label>
                      ))}
                    </div>
                    <div className="flex-gap">
                      <button className="btn" onClick={saveBinding}><Check size={14} /> Save</button>
                      <button className="btn ghost" onClick={() => setBindingId(null)}><X size={14} /> Cancel</button>
                    </div>
                  </div>
                ) : (
                  <div className="flex-gap" style={{ marginTop: 10 }}>
                    <button className="btn secondary" onClick={() => startBinding(skill)}>Bind to Archetypes</button>
                    <button className="btn ghost" onClick={() => api.exportSkill(skill.id).catch((err) => setError(err.message))}>
                      <Download size={14} /> Export .zip
                    </button>
                  </div>
                )}
              </div>
            ))
          )}
        </div>

        <div>
          <div className="card">
            <div className="section-label">Create / Validate a Skill</div>
            <textarea
              className="field"
              rows={12}
              style={{ fontFamily: "monospace", fontSize: 12.5 }}
              value={draft}
              onChange={(e) => {
                setDraft(e.target.value);
                setValidation(null);
              }}
            />
            <div className="flex-gap" style={{ marginTop: 10 }}>
              <button className="btn secondary" onClick={handleValidate} disabled={validating}>
                {validating ? <span className="spinner" /> : null} Validate
              </button>
              <button className="btn" onClick={handleCreateFromDraft} disabled={uploading}>
                {uploading ? <span className="spinner" /> : <Sparkles size={14} />} Create Skill
              </button>
            </div>
            {validation && (
              <div style={{ marginTop: 12 }}>
                {validation.is_valid ? (
                  <div className="row-sub" style={{ color: "var(--teal)" }}>✓ Valid per the agentskills.io spec.</div>
                ) : (
                  <ul style={{ margin: 0, paddingLeft: 18, color: "var(--red)", fontSize: 12.5 }}>
                    {validation.errors.map((e, i) => <li key={i}>{e}</li>)}
                  </ul>
                )}
              </div>
            )}
          </div>

          <div className="card">
            <div className="section-label">Distill From Human Corrections</div>
            <div className="row-sub" style={{ marginBottom: 10 }}>
              Compile a Governance Console "Modify" edit into a standard, exportable skill.
            </div>
            {learningRecords.length === 0 ? (
              <div className="empty-state">No corrections recorded yet.</div>
            ) : (
              learningRecords.map((r) => (
                <div className="list-row" key={r.id}>
                  <div>
                    <div className="row-title">{r.archetype} · {r.industry}</div>
                    <div className="row-sub">{r.trigger_rule || r.corrected_output.slice(0, 60)}</div>
                  </div>
                  <button
                    className="btn secondary"
                    onClick={() => handleDistill(r.id)}
                    disabled={distillingId === r.id}
                  >
                    {distillingId === r.id ? <span className="spinner" /> : "Distill"}
                  </button>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      <StateGraphModal
        open={!!stateGraphArchetype}
        onClose={() => setStateGraphArchetype(null)}
        mode="archetype"
        archetype={stateGraphArchetype}
      />
    </div>
  );
}
