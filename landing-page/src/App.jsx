import { useEffect, useState } from "react";
import Hero from "./components/Hero.jsx";
import Problem from "./components/Problem.jsx";
import IntelligenceLayers from "./components/IntelligenceLayers.jsx";
import Lifecycle from "./components/Lifecycle.jsx";
import ExampleWorkforces from "./components/ExampleWorkforces.jsx";
import Departments from "./components/Departments.jsx";
import Governance from "./components/Governance.jsx";
import WhyOorigoo from "./components/WhyOorigoo.jsx";
import Roadmap from "./components/Roadmap.jsx";
import BusinessModel from "./components/BusinessModel.jsx";
import FinalCTA from "./components/FinalCTA.jsx";
import Footer from "./components/Footer.jsx";

const NAV_LINKS = [
  { href: "#layers", label: "Platform" },
  { href: "#layers", label: "How it works" },
  { href: "#first-experience", label: "Workforces" },
  { href: "#departments", label: "Departments" },
  { href: "#roadmap", label: "Roadmap" },
];

function Nav() {
  const [scrolled, setScrolled] = useState(false);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    function onScroll() {
      setScrolled(window.scrollY > 12);
      const doc = document.documentElement;
      const max = doc.scrollHeight - doc.clientHeight;
      const pct = max > 0 ? (window.scrollY / max) * 100 : 0;
      const bar = document.getElementById("scrollProgress");
      if (bar) bar.style.width = `${pct}%`;
    }
    document.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
    return () => document.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header className={"nav" + (scrolled ? " scrolled" : "") + (open ? " open" : "")} id="nav">
      <div className="nav-inner">
        <a className="brand" href="#top">
          <span className="brand-mark">O</span>
          <span className="brand-name">Oorigoo</span>
        </a>
        <nav className="nav-links">
          {NAV_LINKS.map((l) => (
            <a key={l.label} href={l.href} onClick={() => setOpen(false)}>{l.label}</a>
          ))}
        </nav>
        <div className="nav-cta">
          <a className="btn ghost" href="#top">Sign in</a>
          <a className="btn primary" href="#get-started">Book a demo</a>
        </div>
        <button className="nav-toggle" aria-label="Toggle menu" onClick={() => setOpen((o) => !o)}>
          <span></span><span></span><span></span>
        </button>
      </div>
    </header>
  );
}

export default function App() {
  return (
    <>
      <div className="bg-glow" aria-hidden="true" />
      <div className="orb-field" aria-hidden="true">
        <span className="orb orb-a" />
        <span className="orb orb-b" />
        <span className="orb orb-c" />
      </div>
      <div className="grid-overlay" aria-hidden="true" />
      <div className="scroll-progress" id="scrollProgress" aria-hidden="true" />

      <Nav />

      <main id="top">
        <Hero />
        <Problem />
        <IntelligenceLayers />
        <Lifecycle />
        <ExampleWorkforces />
        <Departments />
        <Governance />
        <WhyOorigoo />
        <Roadmap />
        <BusinessModel />
        <FinalCTA />
      </main>

      <Footer />
    </>
  );
}
