import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ClipboardPaste, FileText, MessagesSquare, Plus, Sparkles, UploadCloud, X } from "lucide-react";
import { api } from "../api/client.js";
import ConsultationChat from "../components/ConsultationChat.jsx";

const SECTIONS = [
  ["responsibilities", "Responsibilities"],
  ["kpis", "KPIs"],
  ["business_rules", "Business Rules"],
  ["required_skills", "Required Skills"],
  ["data_dependencies", "Data Sources"],
  ["risks", "Risks"],
];

export default function DocumentIngestion() {
  const [primaryFile, setPrimaryFile] = useState(null);
  const [extraFiles, setExtraFiles] = useState([]);
  const [role, setRole] = useState(null);
  const [loading, setLoading] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState("");
  const [consulting, setConsulting] = useState(false);
  const [pasting, setPasting] = useState(false);
  const [pastedText, setPastedText] = useState("");
  const primaryInput = useRef(null);
  const extraInput = useRef(null);
  const navigate = useNavigate();

  function reset() {
    setPrimaryFile(null);
    setExtraFiles([]);
    setRole(null);
    setError("");
    setPasting(false);
    setPastedText("");
  }

  function addExtraFiles(fileList) {
    const files = Array.from(fileList || []);
    if (files.length) setExtraFiles((prev) => [...prev, ...files]);
  }

  async function handleAnalyze() {
    if (!primaryFile) return;
    setLoading(true);
    setError("");
    try {
      const result = await api.uploadDocuments([primaryFile, ...extraFiles]);
      setRole(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handlePasteAnalyze() {
    if (!pastedText.trim()) return;
    setLoading(true);
    setError("");
    try {
      const result = await api.parseJDText(pastedText);
      setRole(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleDemo() {
    setLoading(true);
    setError("");
    try {
      const result = await api.loadDemoDocument();
      setRole(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleGenerate(consultationSessionId) {
    setGenerating(true);
    setError("");
    try {
      const team = await api.generateWorkforce(role, { consultationSessionId });
      navigate(`/workforce/${team.id}`, { state: { team } });
    } catch (err) {
      setError(err.message);
      setGenerating(false);
    }
  }

  async function handleConsultationResolved(session) {
    await handleGenerate(session.id);
  }

  return (
    <div>
      <div className="page-header">
        <h1 className="page-title">Document Ingestion</h1>
        <p className="page-subtitle">
          Upload any job description — Sales, Software Engineering, Testing, Management, or anything
          else — plus optional company policies/SOPs. Oorigoo's Business Intelligence Engine extracts
          the role and builds a workforce specific to it.
        </p>
      </div>

      {!role && (
        <div className="card">
          {pasting ? (
            <>
              <div className="flex-between" style={{ marginBottom: 10 }}>
                <div className="section-label" style={{ marginBottom: 0 }}>Paste a JD or Workflow Description</div>
                <button className="btn ghost" onClick={() => setPasting(false)}>
                  <X size={14} /> Switch to Upload
                </button>
              </div>
              <textarea
                className="field"
                rows={12}
                placeholder="Paste a job description, SOP, or plain-text description of the workflow you want automated..."
                value={pastedText}
                onChange={(e) => setPastedText(e.target.value)}
              />
              <div className="flex-gap" style={{ marginTop: 12 }}>
                <button className="btn" onClick={handlePasteAnalyze} disabled={loading || !pastedText.trim()}>
                  {loading ? <span className="spinner" /> : <Sparkles size={15} />}
                  Analyze Pasted Text
                </button>
              </div>
            </>
          ) : !primaryFile ? (
            <>
              <div
                className="dropzone"
                onClick={() => primaryInput.current?.click()}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  if (e.dataTransfer.files?.[0]) setPrimaryFile(e.dataTransfer.files[0]);
                }}
              >
                <UploadCloud size={28} style={{ marginBottom: 10, opacity: 0.7 }} />
                <div style={{ fontWeight: 600, color: "var(--text)" }}>
                  Click or drag a job description here (.txt / .md / .pdf / .docx)
                </div>
                <div style={{ fontSize: 12, marginTop: 6 }}>
                  Any role — Sales, Engineering, Testing, Management, and more
                </div>
              </div>
              <div className="flex-between" style={{ marginTop: 14 }}>
                <div className="row-sub">No file on hand?</div>
                <button className="btn ghost" onClick={() => setPasting(true)}>
                  <ClipboardPaste size={14} /> Paste Text Instead
                </button>
              </div>
            </>
          ) : (
            <>
              <div className="section-label">Job Description</div>
              <div className="list-row">
                <div className="row-title">{primaryFile.name}</div>
                <button className="btn ghost" onClick={() => setPrimaryFile(null)}>
                  <X size={14} /> Remove
                </button>
              </div>

              <div className="divider" />

              <div className="flex-between">
                <div className="section-label" style={{ marginBottom: 0 }}>
                  Company Docs (optional — policies, SOPs, handbooks)
                </div>
                <button className="btn secondary" onClick={() => extraInput.current?.click()}>
                  <Plus size={14} /> Add Document
                </button>
              </div>
              {extraFiles.length === 0 ? (
                <div className="row-sub" style={{ marginTop: 10 }}>
                  No supporting documents added yet.
                </div>
              ) : (
                extraFiles.map((f, i) => (
                  <div className="list-row" key={f.name + i}>
                    <div className="row-title">{f.name}</div>
                    <button
                      className="btn ghost"
                      onClick={() => setExtraFiles((prev) => prev.filter((_, idx) => idx !== i))}
                    >
                      <X size={14} />
                    </button>
                  </div>
                ))
              )}

              <div className="divider" />
              <div className="flex-gap">
                <button className="btn" onClick={handleAnalyze} disabled={loading}>
                  {loading ? <span className="spinner" /> : <Sparkles size={15} />}
                  Analyze Documents
                </button>
                <button className="btn ghost" onClick={reset}>
                  Start Over
                </button>
              </div>
            </>
          )}

          <input
            ref={primaryInput}
            type="file"
            accept=".txt,.md,.pdf,.docx"
            hidden
            onChange={(e) => e.target.files?.[0] && setPrimaryFile(e.target.files[0])}
          />
          <input
            ref={extraInput}
            type="file"
            accept=".txt,.md,.pdf,.docx"
            multiple
            hidden
            onChange={(e) => addExtraFiles(e.target.files)}
          />

          {!primaryFile && (
            <>
              <div className="divider" />
              <div className="flex-between">
                <div className="row-sub">No document on hand? Try the built-in Insurance Quality Analyst case study.</div>
                <button className="btn secondary" onClick={handleDemo} disabled={loading}>
                  <FileText size={15} /> Load Demo Document
                </button>
              </div>
            </>
          )}
        </div>
      )}

      {error && (
        <div className="card" style={{ borderColor: "var(--red)", color: "var(--red)" }}>
          {error}
        </div>
      )}

      {role && (
        <>
          <div className="card">
            <div className="flex-between">
              <div>
                <div className="row-title">{role.role_title}</div>
                <div className="row-sub">
                  {role.industry} · extracted from {role.source_document}
                </div>
              </div>
              <div className="flex-gap">
                <button className="btn ghost" onClick={reset}>
                  Start Over
                </button>
                {!consulting && (
                  <button className="btn secondary" onClick={() => setConsulting(true)} disabled={generating}>
                    <MessagesSquare size={14} /> Consult First
                  </button>
                )}
                <button className="btn" onClick={() => handleGenerate()} disabled={generating || consulting}>
                  {generating ? <span className="spinner" /> : <Sparkles size={15} />}
                  Generate AI Workforce
                </button>
              </div>
            </div>
          </div>

          {consulting && (
            <ConsultationChat
              role={role}
              onResolved={handleConsultationResolved}
              onCancel={() => setConsulting(false)}
            />
          )}

          <div className="grid grid-2">
            {SECTIONS.map(([key, label]) => (
              <div className="card" key={key}>
                <div className="section-label">{label}</div>
                {role[key]?.length ? (
                  <div className="tag-list">
                    {role[key].map((item, i) => (
                      <span className="tag" key={i}>
                        {item}
                      </span>
                    ))}
                  </div>
                ) : (
                  <div className="row-sub">Nothing detected in this document</div>
                )}
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
