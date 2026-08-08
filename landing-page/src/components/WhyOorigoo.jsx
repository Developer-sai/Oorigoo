import Reveal from "./Reveal.jsx";

const REASONS = [
  "Reduce operational cost", "Save employee time", "Increase productivity", "Improve consistency",
  "Reduce manual errors", "Accelerate reporting", "Preserve organizational knowledge",
  "Scale without headcount growth", "Keep governance and auditability intact",
];

export default function WhyOorigoo() {
  return (
    <section className="section">
      <div className="container">
        <Reveal as="div" className="section-head">
          <div className="eyebrow">Why Companies Buy Oorigoo</div>
          <h2>Not because they want AI. Because they want outcomes.</h2>
        </Reveal>
        <Reveal>
          <div className="pill-list">
            {REASONS.map((r) => <span className="pill" key={r}>{r}</span>)}
          </div>
        </Reveal>
      </div>
    </section>
  );
}
