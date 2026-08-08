import React, { useState, useEffect } from "react";
import { Link } from "react-router-dom";
import {
  Rocket,
  Sparkles,
  Brain,
  Briefcase,
  Users,
  Palette,
  Presentation,
  Code2,
  Mail,
  LineChart,
  GitBranch,
  CheckCircle2,
  ArrowRight,
  RefreshCw,
  Copy,
  ExternalLink,
  ChevronLeft,
  ChevronRight,
  ShieldCheck,
  TrendingUp,
  Award,
  DollarSign
} from "lucide-react";
import { api } from "../api/client.js";

const PRESET_IDEAS = [
  {
    title: "AI Legal Contract Auditor",
    prompt: "AI-driven contract auditing software for freelancers and small agencies to detect high-risk indemnity and payment clauses.",
    industry: "Legal Tech",
    target: "Freelancers & Solopreneurs",
  },
  {
    title: "Healthcare Compliance Monitor",
    prompt: "Automated HIPAA and SOC2 compliance monitoring platform that audits medical staff workflows and generates audit logs.",
    industry: "Healthcare Tech",
    target: "Mid-sized Medical Clinics",
  },
  {
    title: "Remote Burnout Tracker",
    prompt: "AI workforce wellbeing & workload distribution monitor that identifies team burnout patterns without intrusive surveillance.",
    industry: "HR & People Ops",
    target: "Remote Tech Companies",
  },
  {
    title: "B2B SaaS Sales Pipeline Auto-Enricher",
    prompt: "Autonomous multi-agent outbound research engine that enriches prospect data and drafts hyper-personalized video pitches.",
    industry: "Sales Automation",
    target: "B2B SaaS Revenue Teams",
  },
];

const AIDE_STEPS = [
  { num: 1, label: "GummySearch", desc: "Reddit Pain Point Mining" },
  { num: 2, label: "NotebookLM", desc: "Central AI Brain Context" },
  { num: 3, label: "Orbit JetPack", desc: "Business Plan Gen" },
  { num: 4, label: "Artificial Societies", desc: "Synthetic Personas" },
  { num: 5, label: "Meta-Prompting", desc: "Orchestration Prompts" },
  { num: 6, label: "Canva AI", desc: "Visual Brand Identity" },
  { num: 7, label: "Gamma AI", desc: "10-Slide Pitch Deck" },
  { num: 8, label: "Lovable.dev", desc: "Product MVP Spec" },
  { num: 9, label: "Apollo AI", desc: "Sales Lead Campaign" },
  { num: 10, label: "Shortcut AI", desc: "5-Yr Pro Forma Model" },
];

export default function AIDEStudio() {
  const [ideaPrompt, setIdeaPrompt] = useState("");
  const [industry, setIndustry] = useState("Technology");
  const [targetMarket, setTargetMarket] = useState("B2B SaaS");
  const [generating, setGenerating] = useState(false);
  const [ventures, setVentures] = useState([]);
  const [selectedVenture, setSelectedVenture] = useState(null);
  const [activeTab, setActiveTab] = useState("plan");
  const [slideIndex, setSlideIndex] = useState(0);
  const [currentStepIndex, setCurrentStepIndex] = useState(0);
  const [copied, setCopied] = useState("");
  const [error, setError] = useState(null);

  useEffect(() => {
    loadVentures();
  }, []);

  async function loadVentures() {
    try {
      const data = await api.listAIDEVentures();
      setVentures(data);
      if (data.length > 0 && !selectedVenture) {
        setSelectedVenture(data[data.length - 1]);
      }
    } catch (err) {
      console.error("Failed to load ventures", err);
    }
  }

  async function handleGenerate(e) {
    e?.preventDefault();
    if (!ideaPrompt.trim()) return;
    setGenerating(true);
    setError(null);
    setCurrentStepIndex(0);

    // Simulate real-time 10-step progress visualization
    const stepInterval = setInterval(() => {
      setCurrentStepIndex((prev) => {
        if (prev < 9) return prev + 1;
        clearInterval(stepInterval);
        return 9;
      });
    }, 400);

    try {
      const venture = await api.generateAIDEVenture({
        idea_prompt: ideaPrompt,
        industry,
        target_market: targetMarket,
      });
      clearInterval(stepInterval);
      setCurrentStepIndex(9);
      setVentures((prev) => [...prev, venture]);
      setSelectedVenture(venture);
      setGenerating(false);
    } catch (err) {
      clearInterval(stepInterval);
      setGenerating(false);
      setError(err.message || "Failed to generate AIDE venture");
    }
  }

  function handleSelectPreset(preset) {
    setIdeaPrompt(preset.prompt);
    setIndustry(preset.industry);
    setTargetMarket(preset.target);
  }

  function copyToClipboard(text, label) {
    navigator.clipboard.writeText(text);
    setCopied(label);
    setTimeout(() => setCopied(""), 2000);
  }

  const v = selectedVenture;

  return (
    <div className="page-container">
      {/* Header Banner */}
      <div className="card" style={{ marginBottom: 24, background: "linear-gradient(135deg, #1e1b4b 0%, #312e81 50%, #4338ca 100%)", color: "#fff", border: "1px solid rgba(255,255,255,0.15)" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: 16 }}>
          <div style={{ maxWidth: 720 }}>
            <div style={{ display: "inline-flex", alignItems: "center", gap: 6, padding: "4px 12px", borderRadius: 20, background: "rgba(255,255,255,0.15)", backdropFilter: "blur(4px)", fontSize: 12, fontWeight: 600, marginBottom: 12 }}>
              <Rocket size={14} color="#38bdf8" /> MIT AIDE Methodology — Paul Cheek Experiment
            </div>
            <h1 style={{ fontSize: 26, fontWeight: 800, margin: "0 0 8px 0", letterSpacing: "-0.02em" }}>
              The 30-Minute Startup Studio
            </h1>
            <p style={{ margin: 0, opacity: 0.9, lineHeight: 1.5, fontSize: 14 }}>
              Transform an idea into a fully structured business framework, synthetic market validation, investor pitch deck, visual brand guide, 5-year financial model, and a deployed Oorigoo AI Workforce in under 30 minutes.
            </p>
          </div>

          <div style={{ background: "rgba(0,0,0,0.25)", padding: 16, borderRadius: 12, border: "1px solid rgba(255,255,255,0.1)", textAlign: "right" }}>
            <div style={{ fontSize: 12, opacity: 0.8, marginBottom: 4 }}>Orchestrated AIDE Steps</div>
            <div style={{ fontSize: 22, fontWeight: 800, color: "#38bdf8" }}>10 Specialized AIs</div>
            <div style={{ fontSize: 11, opacity: 0.7, marginTop: 4 }}>1-Click Oorigoo Workforce OS Deploy</div>
          </div>
        </div>
      </div>

      {/* Generator Form & Preset Ideas */}
      <div className="card" style={{ marginBottom: 24 }}>
        <div className="card-header" style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 16 }}>
          <Sparkles size={20} className="text-primary" />
          <h3 style={{ margin: 0, fontSize: 18 }}>Launch a New AIDE Venture</h3>
        </div>

        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 16 }}>
          {PRESET_IDEAS.map((preset, idx) => (
            <button
              key={idx}
              className="btn btn-secondary"
              style={{ fontSize: 12, padding: "6px 12px", borderRadius: 20 }}
              onClick={() => handleSelectPreset(preset)}
            >
              🚀 {preset.title}
            </button>
          ))}
        </div>

        <form onSubmit={handleGenerate}>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 200px 200px", gap: 12, marginBottom: 16 }}>
            <div>
              <label style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 4 }}>
                Startup Business Idea or Customer Problem
              </label>
              <input
                type="text"
                className="input"
                placeholder="e.g. AI-driven contract auditor for freelancers to catch high-risk clauses..."
                value={ideaPrompt}
                onChange={(e) => setIdeaPrompt(e.target.value)}
                required
              />
            </div>
            <div>
              <label style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 4 }}>
                Industry Segment
              </label>
              <input
                type="text"
                className="input"
                placeholder="e.g. Legal Tech"
                value={industry}
                onChange={(e) => setIndustry(e.target.value)}
              />
            </div>
            <div>
              <label style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 4 }}>
                Target Customer Segment
              </label>
              <input
                type="text"
                className="input"
                placeholder="e.g. Freelancers & Agencies"
                value={targetMarket}
                onChange={(e) => setTargetMarket(e.target.value)}
              />
            </div>
          </div>

          <button
            type="submit"
            className="btn btn-primary"
            disabled={generating || !ideaPrompt.trim()}
            style={{ width: "100%", justifyContent: "center", padding: 12, fontSize: 15, fontWeight: 700, borderRadius: 8, background: "linear-gradient(135deg, #4f46e5 0%, #6366f1 100%)" }}
          >
            {generating ? (
              <>
                <RefreshCw size={18} className="spin" /> Orchestrating 10-Step AIDE AI Tools... ({currentStepIndex + 1}/10)
              </>
            ) : (
              <>
                <Sparkles size={18} /> Execute 30-Minute AIDE Pipeline & Deploy Workforce
              </>
            )}
          </button>
        </form>

        {error && <div className="alert alert-danger" style={{ marginTop: 12 }}>{error}</div>}

        {/* Live Stepper Visualization */}
        {generating && (
          <div style={{ marginTop: 20, paddingTop: 20, borderTop: "1px solid var(--border-color)" }}>
            <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 12, color: "var(--primary-color)" }}>
              Current Step: Step {currentStepIndex + 1} — {AIDE_STEPS[currentStepIndex]?.label}: {AIDE_STEPS[currentStepIndex]?.desc}
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(10, 1fr)", gap: 6 }}>
              {AIDE_STEPS.map((step, idx) => {
                const isActive = idx === currentStepIndex;
                const isDone = idx < currentStepIndex;
                return (
                  <div
                    key={step.num}
                    style={{
                      padding: 8,
                      borderRadius: 6,
                      textAlign: "center",
                      fontSize: 10,
                      fontWeight: 600,
                      background: isDone ? "#10b98122" : isActive ? "#6366f133" : "var(--bg-card-subtle)",
                      border: `1px solid ${isDone ? "#10b981" : isActive ? "#6366f1" : "var(--border-color)"}`,
                      color: isDone ? "#10b981" : isActive ? "#818cf8" : "var(--text-muted)",
                      transition: "all 0.3s ease"
                    }}
                  >
                    <div>Step {step.num}</div>
                    <div style={{ marginTop: 2, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                      {step.label}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>

      {/* Generated Ventures Selector */}
      {ventures.length > 0 && (
        <div style={{ display: "flex", gap: 8, alignItems: "center", overflowX: "auto", paddingBottom: 8, marginBottom: 20 }}>
          <span style={{ fontSize: 13, fontWeight: 600, color: "var(--text-muted)", whiteSpace: "nowrap" }}>Ventures ({ventures.length}):</span>
          {ventures.map((venture) => (
            <button
              key={venture.id}
              className={`btn ${selectedVenture?.id === venture.id ? "btn-primary" : "btn-secondary"}`}
              onClick={() => {
                setSelectedVenture(venture);
                setSlideIndex(0);
              }}
              style={{ fontSize: 13, whiteSpace: "nowrap", padding: "6px 14px", borderRadius: 20 }}
            >
              ⚡ {venture.title}
            </button>
          ))}
        </div>
      )}

      {/* Venture Detail Workspace */}
      {v ? (
        <div>
          {/* Venture Banner Header */}
          <div className="card" style={{ marginBottom: 20, borderLeft: `4px solid ${v.brand?.primary_color || "#6366f1"}` }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: 16 }}>
              <div>
                <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 4 }}>
                  <h2 style={{ margin: 0, fontSize: 22, fontWeight: 800 }}>{v.title}</h2>
                  <span style={{ padding: "2px 8px", borderRadius: 12, background: "#10b98122", color: "#10b981", border: "1px solid #10b98144", fontSize: 12, fontWeight: 600 }}>
                    AIDE Validated
                  </span>
                </div>
                <div style={{ fontSize: 14, color: "var(--text-muted)", fontStyle: "italic", marginBottom: 8 }}>
                  "{v.brand?.tagline}"
                </div>
                <div style={{ fontSize: 13, color: "var(--text-color)", maxWidth: 700 }}>
                  <strong>Problem Statement:</strong> {v.problem_statement}
                </div>
              </div>

              <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
                {v.workforce_team_id && (
                  <Link to={`/workforce/${v.workforce_team_id}`} className="btn btn-primary" style={{ gap: 6 }}>
                    <GitBranch size={16} /> Open Deployed AI Workforce
                  </Link>
                )}
              </div>
            </div>
          </div>

          {/* Tab Navigation */}
          <div style={{ display: "flex", gap: 4, borderBottom: "1px solid var(--border-color)", marginBottom: 20, flexWrap: "wrap" }}>
            {[
              { id: "plan", label: "Disciplined Business Plan", icon: Briefcase },
              { id: "validation", label: "Synthetic Customer Validation", icon: Users },
              { id: "brand", label: "Brand & Logo Specs", icon: Palette },
              { id: "pitch", label: "Investor Pitch Deck (10 Slides)", icon: Presentation },
              { id: "product", label: "Lovable MVP & Product Spec", icon: Code2 },
              { id: "sales", label: "Apollo Sales Campaign", icon: Mail },
              { id: "financials", label: "5-Year Pro Forma Financials", icon: LineChart },
            ].map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                onClick={() => setActiveTab(id)}
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 6,
                  padding: "10px 16px",
                  border: "none",
                  borderBottom: activeTab === id ? "2px solid var(--primary-color)" : "2px solid transparent",
                  background: "transparent",
                  color: activeTab === id ? "var(--primary-color)" : "var(--text-muted)",
                  fontWeight: activeTab === id ? 700 : 500,
                  cursor: "pointer",
                  fontSize: 13,
                  transition: "all 0.2s ease"
                }}
              >
                <Icon size={16} />
                {label}
              </button>
            ))}
          </div>

          {/* TAB 1: Business Plan */}
          {activeTab === "plan" && (
            <div style={{ display: "grid", gridTemplateColumns: "2fr 1fr", gap: 20 }}>
              <div className="card">
                <h3 style={{ marginTop: 0, display: "flex", alignItems: "center", gap: 8 }}>
                  <Brain size={18} className="text-primary" /> Orbit JetPack Business Plan (MIT Framework)
                </h3>
                <div style={{ whiteSpace: "pre-wrap", lineHeight: 1.6, fontSize: 14, color: "var(--text-color)" }}>
                  {v.business_plan_summary}
                </div>
              </div>

              <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
                <div className="card">
                  <h4 style={{ margin: "0 0 12px 0", fontSize: 14, fontWeight: 700 }}>Market Economics & TAM</h4>
                  <div style={{ marginBottom: 12 }}>
                    <div style={{ fontSize: 11, color: "var(--text-muted)" }}>Total Addressable Market (TAM)</div>
                    <div style={{ fontSize: 24, fontWeight: 800, color: "#10b981" }}>${v.tam_usd_billions} Billion</div>
                  </div>
                  <div style={{ marginBottom: 12 }}>
                    <div style={{ fontSize: 11, color: "var(--text-muted)" }}>Target Pricing Model</div>
                    <div style={{ fontSize: 14, fontWeight: 700 }}>{v.pricing_model}</div>
                  </div>
                  <div>
                    <div style={{ fontSize: 11, color: "var(--text-muted)" }}>Go-To-Market Strategy</div>
                    <div style={{ fontSize: 13, fontWeight: 600, color: "var(--primary-color)" }}>{v.go_to_market_strategy}</div>
                  </div>
                </div>

                <div className="card">
                  <h4 style={{ margin: "0 0 12px 0", fontSize: 14, fontWeight: 700, display: "flex", alignItems: "center", gap: 6 }}>
                    <Sparkles size={16} color="#eab308" /> GummySearch Reddit Pain Points
                  </h4>
                  <ul style={{ margin: 0, paddingLeft: 16, fontSize: 13, display: "flex", flexDirection: "column", gap: 8 }}>
                    {v.reddit_pain_points?.map((pt, i) => (
                      <li key={i} style={{ lineHeight: 1.4 }}>{pt}</li>
                    ))}
                  </ul>
                </div>
              </div>
            </div>
          )}

          {/* TAB 2: Synthetic Validation */}
          {activeTab === "validation" && (
            <div>
              <div className="card" style={{ marginBottom: 16, background: "var(--bg-card-subtle)" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <div>
                    <h3 style={{ margin: "0 0 4px 0" }}>Artificial Societies — Synthetic Customer Interviews</h3>
                    <p style={{ margin: 0, fontSize: 13, color: "var(--text-muted)" }}>
                      Simulated buyer personas testing core assumptions, objections, and willingness-to-pay before human outreach.
                    </p>
                  </div>
                  <div style={{ textAlign: "right" }}>
                    <div style={{ fontSize: 11, color: "var(--text-muted)" }}>Average WTP</div>
                    <div style={{ fontSize: 20, fontWeight: 800, color: "#10b981" }}>
                      ${Math.round(v.synthetic_validations.reduce((acc, x) => acc + x.willingness_to_pay_usd_monthly, 0) / (v.synthetic_validations.length || 1))}/mo
                    </div>
                  </div>
                </div>
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 16 }}>
                {v.synthetic_validations?.map((p) => (
                  <div key={p.id} className="card">
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: 10 }}>
                      <div>
                        <div style={{ fontWeight: 800, fontSize: 16 }}>{p.persona_name}</div>
                        <div style={{ fontSize: 12, color: "var(--text-muted)" }}>{p.role_title} • {p.industry}</div>
                      </div>
                      <span style={{ padding: "2px 8px", borderRadius: 10, background: "#10b98122", color: "#10b981", fontSize: 12, fontWeight: 700 }}>
                        Score {(p.sentiment_score * 100).toFixed(0)}%
                      </span>
                    </div>

                    <div style={{ background: "var(--bg-card-subtle)", padding: 10, borderRadius: 8, fontSize: 13, fontStyle: "italic", marginBottom: 12, borderLeft: "3px solid var(--primary-color)" }}>
                      {p.reaction}
                    </div>

                    <div style={{ marginBottom: 10 }}>
                      <div style={{ fontSize: 11, fontWeight: 700, color: "var(--text-muted)", marginBottom: 4 }}>Key Objections:</div>
                      <ul style={{ margin: 0, paddingLeft: 16, fontSize: 12 }}>
                        {p.key_objections?.map((obj, i) => (
                          <li key={i}>{obj}</li>
                        ))}
                      </ul>
                    </div>

                    <div>
                      <div style={{ fontSize: 11, fontWeight: 700, color: "var(--text-muted)", marginBottom: 4 }}>Willingness to Pay:</div>
                      <div style={{ fontSize: 16, fontWeight: 800, color: "#10b981" }}>
                        ${p.willingness_to_pay_usd_monthly}/month
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* TAB 3: Brand & Logo */}
          {activeTab === "brand" && (
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 20 }}>
              <div className="card">
                <h3 style={{ marginTop: 0, display: "flex", alignItems: "center", gap: 8 }}>
                  <Palette size={18} className="text-primary" /> Canva AI Brand Guide & Palette
                </h3>

                <div style={{ marginBottom: 16 }}>
                  <div style={{ fontSize: 12, color: "var(--text-muted)" }}>Company Name</div>
                  <div style={{ fontSize: 24, fontWeight: 800, color: v.brand?.primary_color }}>{v.brand?.company_name}</div>
                </div>

                <div style={{ marginBottom: 16 }}>
                  <div style={{ fontSize: 12, color: "var(--text-muted)" }}>Tagline</div>
                  <div style={{ fontSize: 15, fontWeight: 600 }}>{v.brand?.tagline}</div>
                </div>

                <div style={{ marginBottom: 16 }}>
                  <div style={{ fontSize: 12, color: "var(--text-muted)" }}>Brand Voice</div>
                  <div style={{ fontSize: 14 }}>{v.brand?.brand_voice}</div>
                </div>

                <div>
                  <div style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 8 }}>Brand Color Palette</div>
                  <div style={{ display: "flex", gap: 12 }}>
                    {[
                      { name: "Primary", color: v.brand?.primary_color },
                      { name: "Secondary", color: v.brand?.secondary_color },
                      { name: "Accent", color: v.brand?.accent_color },
                    ].map((c, i) => (
                      <div key={i} style={{ textAlign: "center" }}>
                        <div style={{ width: 60, height: 60, borderRadius: 8, background: c.color, border: "1px solid var(--border-color)", marginBottom: 4 }} />
                        <div style={{ fontSize: 11, fontWeight: 700 }}>{c.name}</div>
                        <div style={{ fontSize: 10, color: "var(--text-muted)" }}>{c.color}</div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>

              <div className="card">
                <h3 style={{ marginTop: 0 }}>Canva Logo Generation Prompt</h3>
                <p style={{ fontSize: 13, color: "var(--text-muted)" }}>
                  Use this prompt in Canva AI Logo Generator or Midjourney to produce vector logos:
                </p>

                <div style={{ background: "var(--bg-card-subtle)", padding: 14, borderRadius: 8, fontFamily: "monospace", fontSize: 12, border: "1px solid var(--border-color)", marginBottom: 12, whiteSpace: "pre-wrap" }}>
                  {v.brand?.logo_prompt}
                </div>

                <button
                  className="btn btn-secondary"
                  onClick={() => copyToClipboard(v.brand?.logo_prompt, "logo")}
                >
                  <Copy size={14} /> {copied === "logo" ? "Copied!" : "Copy Logo Prompt"}
                </button>
              </div>
            </div>
          )}

          {/* TAB 4: Investor Pitch Deck */}
          {activeTab === "pitch" && (
            <div className="card">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
                <div>
                  <h3 style={{ margin: 0 }}>Gamma AI — 10-Slide Investor Deck</h3>
                  <div style={{ fontSize: 12, color: "var(--text-muted)" }}>Targeting: {v.pitch_deck?.target_investor}</div>
                </div>
                <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                  <button
                    className="btn btn-secondary"
                    disabled={slideIndex === 0}
                    onClick={() => setSlideIndex((prev) => Math.max(0, prev - 1))}
                  >
                    <ChevronLeft size={16} /> Prev
                  </button>
                  <span style={{ fontSize: 13, fontWeight: 700 }}>
                    Slide {slideIndex + 1} of {v.pitch_deck?.slides?.length || 10}
                  </span>
                  <button
                    className="btn btn-secondary"
                    disabled={slideIndex === (v.pitch_deck?.slides?.length || 10) - 1}
                    onClick={() => setSlideIndex((prev) => Math.min((v.pitch_deck?.slides?.length || 10) - 1, prev + 1))}
                  >
                    Next <ChevronRight size={16} />
                  </button>
                </div>
              </div>

              {v.pitch_deck?.slides?.[slideIndex] && (
                <div style={{ background: "linear-gradient(135deg, #0f172a 0%, #1e293b 100%)", color: "#fff", padding: 32, borderRadius: 12, minHeight: 280, display: "flex", flexDirection: "column", justifyContent: "space-between", border: "1px solid rgba(255,255,255,0.1)" }}>
                  <div>
                    <div style={{ fontSize: 12, color: "#818cf8", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.05em", marginBottom: 6 }}>
                      Slide {v.pitch_deck.slides[slideIndex].slide_number}
                    </div>
                    <h2 style={{ margin: "0 0 12px 0", fontSize: 24, fontWeight: 800 }}>
                      {v.pitch_deck.slides[slideIndex].title}
                    </h2>
                    <p style={{ fontSize: 16, color: "#38bdf8", fontWeight: 600, margin: "0 0 20px 0" }}>
                      "{v.pitch_deck.slides[slideIndex].key_takeaway}"
                    </p>

                    <ul style={{ margin: 0, paddingLeft: 20, fontSize: 14, lineHeight: 1.8 }}>
                      {v.pitch_deck.slides[slideIndex].bullet_points?.map((pt, i) => (
                        <li key={i}>{pt}</li>
                      ))}
                    </ul>
                  </div>

                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11, opacity: 0.6, borderTop: "1px solid rgba(255,255,255,0.1)", paddingTop: 12, marginTop: 20 }}>
                    <span>{v.title} • Confidential Pitch Deck</span>
                    <span>MIT AIDE Framework</span>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* TAB 5: Lovable MVP Spec */}
          {activeTab === "product" && (
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 20 }}>
              <div className="card">
                <h3 style={{ marginTop: 0, display: "flex", alignItems: "center", gap: 8 }}>
                  <Code2 size={18} className="text-primary" /> Lovable.dev Product Specification
                </h3>

                <div style={{ marginBottom: 12 }}>
                  <div style={{ fontSize: 12, color: "var(--text-muted)" }}>MVP Product Name</div>
                  <div style={{ fontSize: 18, fontWeight: 700 }}>{v.product_spec?.mvp_name}</div>
                </div>

                <div style={{ marginBottom: 16 }}>
                  <div style={{ fontSize: 12, color: "var(--text-muted)" }}>Value Proposition</div>
                  <div style={{ fontSize: 14 }}>{v.product_spec?.value_proposition}</div>
                </div>

                <div style={{ marginBottom: 16 }}>
                  <div style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 6 }}>Core Features</div>
                  <ul style={{ margin: 0, paddingLeft: 16, fontSize: 13, display: "flex", flexDirection: "column", gap: 6 }}>
                    {v.product_spec?.core_features?.map((feat, i) => (
                      <li key={i}><strong>{feat}</strong></li>
                    ))}
                  </ul>
                </div>

                <div>
                  <div style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 6 }}>Tech Stack</div>
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    {v.product_spec?.tech_stack?.map((tech, i) => (
                      <span key={i} style={{ padding: "4px 10px", borderRadius: 12, background: "var(--bg-card-subtle)", fontSize: 12, fontWeight: 600, border: "1px solid var(--border-color)" }}>
                        {tech}
                      </span>
                    ))}
                  </div>
                </div>
              </div>

              <div className="card">
                <h3 style={{ marginTop: 0 }}>Vibecoding Plain English Prompt</h3>
                <p style={{ fontSize: 13, color: "var(--text-muted)" }}>
                  Paste this directly into Lovable.dev, Bolt.new, or v0.dev to generate the working application prototype:
                </p>

                <div style={{ background: "var(--bg-card-subtle)", padding: 14, borderRadius: 8, fontFamily: "monospace", fontSize: 12, border: "1px solid var(--border-color)", marginBottom: 12, whiteSpace: "pre-wrap" }}>
                  {v.product_spec?.vibecoding_prompt}
                </div>

                <button
                  className="btn btn-secondary"
                  onClick={() => copyToClipboard(v.product_spec?.vibecoding_prompt, "vibecode")}
                >
                  <Copy size={14} /> {copied === "vibecode" ? "Copied!" : "Copy Vibecoding Prompt"}
                </button>
              </div>
            </div>
          )}

          {/* TAB 6: Apollo Sales Campaign */}
          {activeTab === "sales" && (
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 20 }}>
              <div className="card">
                <h3 style={{ marginTop: 0, display: "flex", alignItems: "center", gap: 8 }}>
                  <Mail size={18} className="text-primary" /> Apollo AI Lead Generation Campaign
                </h3>

                <div style={{ marginBottom: 12 }}>
                  <div style={{ fontSize: 12, color: "var(--text-muted)" }}>Target Buyer Title</div>
                  <div style={{ fontSize: 15, fontWeight: 700 }}>{v.sales_campaign?.target_buyer_title}</div>
                </div>

                <div style={{ marginBottom: 16 }}>
                  <div style={{ fontSize: 12, color: "var(--text-muted)" }}>Ideal Customer Profile (ICP)</div>
                  <div style={{ fontSize: 14 }}>{v.sales_campaign?.ideal_customer_profile}</div>
                </div>

                <div style={{ background: "var(--bg-card-subtle)", padding: 12, borderRadius: 8, border: "1px solid var(--border-color)" }}>
                  <div style={{ fontSize: 11, color: "var(--text-muted)" }}>Benchmark Conversion Rate</div>
                  <div style={{ fontSize: 20, fontWeight: 800, color: "#10b981" }}>
                    {((v.sales_campaign?.estimated_lead_conversion_rate || 0.045) * 100).toFixed(1)}% Cold Email to Demo Rate
                  </div>
                </div>
              </div>

              <div className="card">
                <h3 style={{ marginTop: 0 }}>Outbound Cold Email Sequence</h3>

                <div style={{ marginBottom: 14 }}>
                  <div style={{ fontSize: 12, fontWeight: 700, color: "var(--text-muted)", marginBottom: 4 }}>Subject Line:</div>
                  <div style={{ background: "var(--bg-card-subtle)", padding: 8, borderRadius: 6, fontSize: 13, fontWeight: 600 }}>
                    {v.sales_campaign?.cold_email_subject}
                  </div>
                </div>

                <div style={{ marginBottom: 14 }}>
                  <div style={{ fontSize: 12, fontWeight: 700, color: "var(--text-muted)", marginBottom: 4 }}>Email Body 1 (Cold Outreach):</div>
                  <div style={{ background: "var(--bg-card-subtle)", padding: 12, borderRadius: 6, fontSize: 12, whiteSpace: "pre-wrap", border: "1px solid var(--border-color)" }}>
                    {v.sales_campaign?.cold_email_body}
                  </div>
                </div>

                <button
                  className="btn btn-secondary"
                  onClick={() => copyToClipboard(v.sales_campaign?.cold_email_body, "email")}
                >
                  <Copy size={14} /> {copied === "email" ? "Copied!" : "Copy Email Sequence"}
                </button>
              </div>
            </div>
          )}

          {/* TAB 7: Financial Pro Forma */}
          {activeTab === "financials" && (
            <div>
              <div className="card" style={{ marginBottom: 20 }}>
                <h3 style={{ marginTop: 0, display: "flex", alignItems: "center", gap: 8 }}>
                  <LineChart size={18} className="text-primary" /> Shortcut AI 5-Year Financial Pro Forma
                </h3>

                <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 16, marginBottom: 20 }}>
                  <div style={{ background: "var(--bg-card-subtle)", padding: 16, borderRadius: 10, border: "1px solid var(--border-color)" }}>
                    <div style={{ fontSize: 12, color: "var(--text-muted)" }}>Year 1 Revenue</div>
                    <div style={{ fontSize: 22, fontWeight: 800, color: "#38bdf8" }}>${(v.pro_forma?.year1_revenue_usd / 1000).toFixed(0)}K ARR</div>
                  </div>
                  <div style={{ background: "var(--bg-card-subtle)", padding: 16, borderRadius: 10, border: "1px solid var(--border-color)" }}>
                    <div style={{ fontSize: 12, color: "var(--text-muted)" }}>Year 3 Revenue</div>
                    <div style={{ fontSize: 22, fontWeight: 800, color: "#818cf8" }}>${(v.pro_forma?.year3_revenue_usd / 1000000).toFixed(1)}M ARR</div>
                  </div>
                  <div style={{ background: "var(--bg-card-subtle)", padding: 16, borderRadius: 10, border: "1px solid var(--border-color)" }}>
                    <div style={{ fontSize: 12, color: "var(--text-muted)" }}>Year 5 Revenue</div>
                    <div style={{ fontSize: 22, fontWeight: 800, color: "#10b981" }}>${(v.pro_forma?.year5_revenue_usd / 1000000).toFixed(1)}M ARR</div>
                  </div>
                  <div style={{ background: "var(--bg-card-subtle)", padding: 16, borderRadius: 10, border: "1px solid var(--border-color)" }}>
                    <div style={{ fontSize: 12, color: "var(--text-muted)" }}>Gross Margin</div>
                    <div style={{ fontSize: 22, fontWeight: 800, color: "#eab308" }}>{v.pro_forma?.gross_margin_percent}%</div>
                  </div>
                </div>

                <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 16 }}>
                  <div className="card" style={{ background: "var(--bg-card-subtle)" }}>
                    <div style={{ fontSize: 12, color: "var(--text-muted)" }}>CAC vs. LTV Ratio</div>
                    <div style={{ fontSize: 20, fontWeight: 800, marginTop: 4 }}>
                      ${v.pro_forma?.cac_usd} CAC / ${v.pro_forma?.ltv_usd} LTV
                    </div>
                    <div style={{ fontSize: 12, color: "#10b981", fontWeight: 700, marginTop: 2 }}>
                      {(v.pro_forma?.ltv_usd / (v.pro_forma?.cac_usd || 1)).toFixed(1)}x LTV:CAC Efficiency
                    </div>
                  </div>

                  <div className="card" style={{ background: "var(--bg-card-subtle)" }}>
                    <div style={{ fontSize: 12, color: "var(--text-muted)" }}>Payback Period</div>
                    <div style={{ fontSize: 20, fontWeight: 800, marginTop: 4 }}>
                      {v.pro_forma?.payback_period_months} Months
                    </div>
                    <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 2 }}>
                      Ultra-fast capital recovery
                    </div>
                  </div>

                  <div className="card" style={{ background: "var(--bg-card-subtle)" }}>
                    <div style={{ fontSize: 12, color: "var(--text-muted)" }}>Lean Staffing Plan</div>
                    <div style={{ fontSize: 20, fontWeight: 800, marginTop: 4 }}>
                      {v.pro_forma?.headcount_year1} FTEs (Yr 1) ➔ {v.pro_forma?.headcount_year5} FTEs (Yr 5)
                    </div>
                    <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 2 }}>
                      AI workforce replaces 80% ops headcount
                    </div>
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      ) : (
        <div className="card" style={{ textAlign: "center", padding: 40, color: "var(--text-muted)" }}>
          <Brain size={48} style={{ opacity: 0.5, marginBottom: 12 }} />
          <h3>No AIDE Venture Selected</h3>
          <p>Launch a venture above or select an existing venture to view the 10-step AI orchestration results.</p>
        </div>
      )}
    </div>
  );
}
