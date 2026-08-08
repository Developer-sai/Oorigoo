import Reveal from "./Reveal.jsx";
import TiltCard from "./TiltCard.jsx";

const DEPARTMENTS = [
  { name: "Engineering", body: "Software, QA, DevOps, Security, Platform" },
  { name: "Sales", body: "SDR, AE, Sales Manager, Revenue Operations" },
  { name: "Marketing", body: "SEO, Content, Performance, Campaigns, Brand" },
  { name: "HR", body: "Recruitment, Onboarding, Learning, Performance" },
  { name: "Finance", body: "Accounting, FP&A, Audit, Procurement" },
  { name: "Insurance", body: "Underwriting, Claims, Quality, Compliance" },
  { name: "Healthcare", body: "Administration, Operations, Compliance" },
  { name: "Manufacturing", body: "Quality, Supply chain, Planning" },
  { name: "Government", body: "Documentation, Compliance, Citizen services" },
  { name: "Legal", body: "Contract review, Research, Compliance" },
  { name: "Customer Support", body: "Ticket analysis, Resolution drafting, Escalation" },
  { name: "Operations", body: "Reporting, Process control, Vendor management" },
];

export default function Departments() {
  return (
    <section className="section" id="departments">
      <div className="container">
        <Reveal as="div" className="section-head">
          <div className="eyebrow">Horizontal Coverage</div>
          <h2>Every department, one operating system.</h2>
          <p className="section-sub">
            Sales Manager, Software Engineer, QA Engineer, Recruiter, Insurance Underwriter,
            Financial Analyst, Legal Counsel — any role, any function.
          </p>
        </Reveal>
        <div className="grid-4">
          {DEPARTMENTS.map((d) => (
            <Reveal key={d.name}>
              <TiltCard className="industry-card">
                <h3>{d.name}</h3>
                <p>{d.body}</p>
              </TiltCard>
            </Reveal>
          ))}
        </div>
      </div>
    </section>
  );
}
