import Reveal from "./Reveal.jsx";
import TiltCard from "./TiltCard.jsx";

const NODES = [
  "Upload knowledge", "Business understanding", "Task discovery", "Workforce generation",
  "Workflow generation", "Human review", "Deployment", "Monitoring & learning",
];

export default function Lifecycle() {
  return (
    <section className="section">
      <div className="container">
        <Reveal as="div" className="section-head">
          <div className="eyebrow">AI Workforce Lifecycle</div>
          <h2>From static document to running, governed workforce.</h2>
        </Reveal>
        <Reveal>
          <TiltCard className="glass-panel" style={{ padding: 28 }}>
            <div className="lifecycle-flow">
              {NODES.map((n, i) => (
                <div key={n} style={{ display: "contents" }}>
                  <div className="lifecycle-node">
                    <span style={{ color: "var(--accent)", marginRight: 6 }}>{String(i + 1).padStart(2, "0")}</span>
                    {n}
                  </div>
                  {i < NODES.length - 1 && <span className="lifecycle-arrow">→</span>}
                </div>
              ))}
            </div>
            <p className="section-sub" style={{ marginTop: 20, marginBottom: 0 }}>
              Deployment is not the end — monitoring feeds learning, and learning feeds continuous improvement.
            </p>
          </TiltCard>
        </Reveal>
      </div>
    </section>
  );
}
