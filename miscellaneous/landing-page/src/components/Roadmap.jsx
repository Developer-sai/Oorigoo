import Reveal from "./Reveal.jsx";

const PHASES = [
  { phase: "Phase 1", title: "Workforce Builder", now: true, items: ["Upload JD", "Generate AI workforce", "Deploy workflows", "Human approvals"] },
  { phase: "Phase 2", title: "Business Intelligence", items: ["SOP ingestion", "Policy understanding", "Organization mapping", "Knowledge graphs"] },
  { phase: "Phase 3", title: "Enterprise Operating System", items: ["Multi-department orchestration", "Workforce marketplace", "Shared enterprise memory", "Cross-functional AI teams"] },
  { phase: "Phase 4", title: "Autonomous Enterprise Platform", items: ["Self-improving workflows", "Performance optimization", "Workflow recommendations", "Org-wide orchestration under human governance"] },
];

export default function Roadmap() {
  return (
    <section className="section alt" id="roadmap">
      <div className="container">
        <Reveal as="div" className="section-head">
          <div className="eyebrow">Roadmap</div>
          <h2>From workforce builder to autonomous enterprise platform.</h2>
        </Reveal>
        <div className="roadmap-grid">
          {PHASES.map((p) => (
            <Reveal key={p.phase}>
              <div className={"glass-panel roadmap-card" + (p.now ? " now" : "")}>
                <div className="roadmap-phase">{p.phase}{p.now ? " · Live Today" : ""}</div>
                <h3>{p.title}</h3>
                <ul>
                  {p.items.map((i) => <li key={i}>{i}</li>)}
                </ul>
              </div>
            </Reveal>
          ))}
        </div>
      </div>
    </section>
  );
}
