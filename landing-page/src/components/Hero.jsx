import Reveal from "./Reveal.jsx";
import TiltCard from "./TiltCard.jsx";
import CountUp from "./CountUp.jsx";

const PIPELINE = [
  { name: "Lead", sub: "Qualification" },
  { name: "Research", sub: "Agent" },
  { name: "Proposal", sub: "Agent" },
  { name: "CRM", sub: "Agent" },
  { name: "Forecast", sub: "Agent" },
  { name: "Manager", sub: "Approval", human: true },
];

export default function Hero() {
  return (
    <section className="hero">
      <div className="container hero-grid">
        <Reveal className="hero-copy">
          <div className="eyebrow">
            <span className="pulse-dot" />
            AI Workforce Operating System
          </div>
          <h1 className="gradient-text">Transform business knowledge into intelligent workforces</h1>
          <p className="lede">
            Your job descriptions, SOPs, policies and process docs only describe work. Oorigoo reads
            them, understands how your organization operates, and builds governed AI workforces that
            actually do the work — with humans accountable for judgment.
          </p>
          <div className="hero-actions">
            <a className="btn primary lg shine" href="#first-experience">Upload a job description</a>
            <a className="btn ghost lg" href="#layers">See how it works</a>
          </div>
          <div className="hero-note">Open-source foundations · Runs fully offline · No vendor lock-in</div>
        </Reveal>

        <Reveal className="hero-visual">
          <TiltCard className="glass-panel pipeline-demo">
            <div className="panel-label">Sales Manager JD → generated workforce</div>
            <div className="pipeline-flow">
              {PIPELINE.map((node, i) => (
                <div key={node.name} style={{ display: "contents" }}>
                  <div className={"flow-node" + (node.human ? " human" : "")} style={{ "--i": i * 2 }}>
                    {node.name}
                    <br />
                    <span>{node.sub}</span>
                  </div>
                  {i < PIPELINE.length - 1 && (
                    <div className="flow-arrow" style={{ "--i": i * 2 + 1 }}>
                      <em />
                    </div>
                  )}
                </div>
              ))}
            </div>
            <div className="panel-metrics">
              <div className="metric">
                <div className="metric-value"><CountUp target={7} /></div>
                <div className="metric-label">Intelligence layers</div>
              </div>
              <div className="metric">
                <div className="metric-value"><CountUp target={12} suffix="+" /></div>
                <div className="metric-label">Departments covered</div>
              </div>
              <div className="metric">
                <div className="metric-value"><CountUp target={100} suffix="%" /></div>
                <div className="metric-label">Human governed</div>
              </div>
            </div>
            <div className="panel-caption">Organizational knowledge transforming into a connected AI workforce.</div>
          </TiltCard>
        </Reveal>
      </div>
    </section>
  );
}
