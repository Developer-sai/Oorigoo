import Reveal from "./Reveal.jsx";
import TiltCard from "./TiltCard.jsx";

const TIERS = [
  {
    name: "Team",
    tagline: "For a single department getting its first AI workforce into production.",
    items: ["JD & SOP upload", "Workforce generation", "Core integrations", "Approval gates"],
  },
  {
    name: "Business",
    tagline: "For multi-team operations with shared knowledge and reporting.",
    featured: true,
    items: ["Multi-department workforces", "Knowledge memory", "Advanced workflows", "Audit trails"],
  },
  {
    name: "Enterprise",
    tagline: "Private cloud, on-premises and regulated deployments.",
    items: ["Compliance packages", "Custom integrations", "Managed AI workforce", "Dedicated support"],
  },
];

export default function BusinessModel() {
  return (
    <section className="section">
      <div className="container">
        <Reveal as="div" className="section-head">
          <div className="eyebrow">Business Model</div>
          <h2>Start with one team. Scale to the enterprise.</h2>
        </Reveal>
        <div className="pricing-grid">
          {TIERS.map((t) => (
            <Reveal key={t.name}>
              <TiltCard className={"glass-panel price-card" + (t.featured ? " featured" : "")}>
                {t.featured && <span className="price-badge">Most common</span>}
                <h3>{t.name}</h3>
                <div className="price-tagline">{t.tagline}</div>
                <ul>
                  {t.items.map((i) => <li key={i}>{i}</li>)}
                </ul>
                <a className="btn ghost" href="#top" style={{ width: "100%", justifyContent: "center" }}>
                  Talk to us
                </a>
              </TiltCard>
            </Reveal>
          ))}
        </div>
        <Reveal>
          <p className="section-sub" style={{ marginTop: 24, textAlign: "center" }}>
            Marketplace (future): organizations publish and share workforce templates, industry
            playbooks, agent skills, connectors, integrations and evaluation suites.
          </p>
        </Reveal>
      </div>
    </section>
  );
}
