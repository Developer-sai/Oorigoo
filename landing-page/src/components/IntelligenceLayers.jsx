import Reveal from "./Reveal.jsx";
import TiltCard from "./TiltCard.jsx";

const LAYERS = [
  { n: 1, title: "Business Understanding", body: "Learns your company, teams, responsibilities, workflows, terminology and business rules." },
  { n: 2, title: "Task Discovery", body: "Finds repetitive work, automation opportunities, approvals, risks and dependencies." },
  { n: 3, title: "AI Workforce Generator", body: "Creates specialized agents with skills, prompts, tools, permissions, memory and responsibilities." },
  { n: 4, title: "Workflow Generator", body: "Builds production workflows: goal, planning, research, execution, QA, compliance, approval." },
  { n: 5, title: "Enterprise Integration", body: "Connects Slack, email, and any webhook-based tool — the same interface most CRMs, ERPs, and ticketing systems already expose." },
  { n: 6, title: "Knowledge Memory", body: "Remembers policies, past decisions, reports and organizational knowledge — and keeps improving." },
  { n: 7, title: "Governance", body: "Humans stay responsible for approvals, compliance, financial, legal and customer decisions." },
];

export default function IntelligenceLayers() {
  return (
    <section className="section alt" id="layers">
      <div className="container">
        <Reveal as="div" className="section-head">
          <div className="eyebrow">Intelligence Engine</div>
          <h2>Seven layers between your documents and production work.</h2>
          <p className="section-sub">
            Oorigoo is not a chatbot factory. It's an operating system that understands the
            organization, generates the workforce, wires it into your systems, and keeps humans
            in control.
          </p>
        </Reveal>
        <div className="grid-3">
          {LAYERS.map((l) => (
            <Reveal key={l.n}>
              <TiltCard className="glass-panel layer-card">
                <div className="layer-num">{l.n}</div>
                <div>
                  <h3>{l.title}</h3>
                  <p>{l.body}</p>
                </div>
              </TiltCard>
            </Reveal>
          ))}
        </div>
      </div>
    </section>
  );
}
