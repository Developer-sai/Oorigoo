import Reveal from "./Reveal.jsx";
import TiltCard from "./TiltCard.jsx";

const EXAMPLES = [
  {
    upload: ["Software Engineer JD", "+ Engineering SOPs", "+ Architecture docs", "+ GitHub", "+ Jira", "+ Confluence"],
    agents: ["Software Architect", "Coding", "Testing", "Documentation", "Security", "Code Review", "Release", "DevOps", "QA"],
    human: "Human Reviewer",
  },
  {
    upload: ["Sales Manager JD", "+ CRM documentation", "+ Sales SOP", "+ Salesforce", "+ Pricing rules"],
    agents: ["Lead Qualification", "Research", "Proposal", "CRM", "Meeting", "Forecast", "Reporting"],
    human: "Manager Approval",
  },
  {
    upload: ["HR Manager JD", "+ Policies", "+ Employee handbook", "+ HR SOP"],
    agents: ["Recruitment", "Interview Coordinator", "Onboarding", "Policy", "Payroll Assistant", "Performance", "Training"],
    human: "HR Manager Approval",
  },
];

export default function ExampleWorkforces() {
  return (
    <section className="section alt" id="first-experience">
      <div className="container">
        <Reveal as="div" className="section-head">
          <div className="eyebrow">The First Experience</div>
          <h2>Upload one job description. Get a workforce.</h2>
          <p className="section-sub">
            Oorigoo analyzes responsibilities, KPIs, business goals, decision points, required
            systems, knowledge, compliance and approvals — then generates agents specifically for
            your company. Not templates.
          </p>
        </Reveal>
        <div className="grid-3">
          {EXAMPLES.map((ex) => (
            <Reveal key={ex.upload[0]}>
              <TiltCard className="glass-panel workforce-card">
                <div className="wf-role">Upload</div>
                <div className="pill-list" style={{ marginTop: 0, marginBottom: 20 }}>
                  {ex.upload.map((u) => <span className="pill" key={u}>{u}</span>)}
                </div>
                <div className="wf-role">Generated workforce</div>
                <div className="wf-agents">
                  {ex.agents.map((a) => (
                    <div className="wf-agent" key={a}>
                      <span className="dot" />
                      {a}
                    </div>
                  ))}
                  <div className="wf-agent human">
                    <span className="dot" />
                    {ex.human}
                  </div>
                </div>
              </TiltCard>
            </Reveal>
          ))}
        </div>
      </div>
    </section>
  );
}
