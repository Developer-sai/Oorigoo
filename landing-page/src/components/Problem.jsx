import Reveal from "./Reveal.jsx";

const TIME_GOES = [
  "Reporting", "Documentation", "Data collection", "KPI monitoring", "Customer support",
  "Sales operations", "HR operations", "Finance operations", "Compliance", "QA",
  "Project management", "Engineering support",
];

const ALREADY_OWN = [
  "Job Descriptions", "SOPs", "Process maps (BPMN)", "Policies", "Confluence", "SharePoint",
  "Google Drive", "PDF / Word / Excel", "Training material", "Compliance rules", "Jira workflows",
  "CRM & ERP docs", "API specifications", "Product documentation", "Org charts", "Historical reports",
];

export default function Problem() {
  return (
    <section className="section">
      <div className="container">
        <Reveal as="div" className="section-head">
          <div className="eyebrow">The Problem</div>
          <h2>Documents describe work. They don't do work.</h2>
          <p className="section-sub">
            Companies spend millions every year on repetitive, rule-driven, documentation-heavy work
            that spans functions. Employees spend more time coordinating work than creating value.
          </p>
        </Reveal>

        <div className="two-col">
          <Reveal>
            <div className="section-label">Where the time goes</div>
            <div className="pill-list">
              {TIME_GOES.map((t) => <span className="pill" key={t}>{t}</span>)}
            </div>
          </Reveal>
          <Reveal>
            <div className="section-label">What you already own</div>
            <p className="section-sub" style={{ marginBottom: 0 }}>
              Every company already possesses enormous operational knowledge. Oorigoo builds context
              from all of it.
            </p>
            <div className="pill-list">
              {ALREADY_OWN.map((t) => <span className="pill" key={t}>{t}</span>)}
            </div>
          </Reveal>
        </div>
      </div>
    </section>
  );
}
