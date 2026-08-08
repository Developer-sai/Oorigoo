import Reveal from "./Reveal.jsx";
import TiltCard from "./TiltCard.jsx";

const FLOW = [
  { label: "AI Agent" },
  { label: "Recommendation" },
  { label: "Human Review", highlight: true },
  { label: "Approve · Modify · Reject" },
  { label: "Execution" },
];

const RESPONSIBLE_FOR = ["Approvals", "Compliance", "Financial actions", "Legal decisions", "Customer communication", "Security"];

export default function Governance() {
  return (
    <section className="section alt" id="governance">
      <div className="container governance-grid">
        <Reveal>
          <div className="eyebrow">Human-Controlled AI</div>
          <h2>Oorigoo automates execution. Humans govern.</h2>
          <p className="section-sub">
            Organizations trust AI when approval gates and auditability are built into the
            workflow. Humans always remain responsible for judgment and accountability.
          </p>
          <div className="section-label" style={{ marginTop: 24 }}>Humans stay responsible for</div>
          <div className="pill-list">
            {RESPONSIBLE_FOR.map((r) => <span className="pill" key={r}>{r}</span>)}
          </div>
        </Reveal>
        <Reveal>
          <TiltCard className="glass-panel governance-visual">
            <div className="flow-vertical">
              {FLOW.map((node, i) => (
                <div key={node.label} style={{ display: "contents" }}>
                  <div className={"v-node" + (node.highlight ? " highlight" : "")} style={{ "--i": i * 2 }}>
                    {node.label}
                  </div>
                  {i < FLOW.length - 1 && <div className="v-arrow" style={{ "--i": i * 2 + 1 }}>↓</div>}
                </div>
              ))}
            </div>
          </TiltCard>
        </Reveal>
      </div>
    </section>
  );
}
