import Reveal from "./Reveal.jsx";
import TiltCard from "./TiltCard.jsx";

export default function FinalCTA() {
  return (
    <section className="section cta-section" id="get-started">
      <div className="container">
        <Reveal>
          <TiltCard className="cta-box glass-panel">
            <div className="eyebrow" style={{ justifyContent: "center" }}>Long-Term Vision</div>
            <h2>
              Today you hire people with job descriptions.
              <br />
              Tomorrow you also provision AI workforces from them.
            </h2>
            <p className="section-sub">
              Not by replacing people — by giving every employee an intelligent, governed AI
              workforce that learns from the organization and helps every department operate
              faster and with greater confidence.
            </p>
            <div className="hero-actions center">
              <a className="btn primary lg shine" href="#top">Book a Demo</a>
              <a className="btn ghost lg" href="#first-experience">See a Generated Workforce</a>
            </div>
          </TiltCard>
        </Reveal>
      </div>
    </section>
  );
}
