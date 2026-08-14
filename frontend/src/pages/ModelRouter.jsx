import { useEffect, useState } from "react";
import { Cpu, DollarSign, Gauge, Zap } from "lucide-react";
import { api } from "../api/client.js";

const TIER_BADGE = { cheap: "complete", premium: "modified" };

export default function ModelRouter() {
  const [router, setRouter] = useState(null);
  const [budget, setBudget] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    function load() {
      Promise.all([api.getRouterStats(), api.getBudgetStats()])
        .then(([routerStats, budgetStats]) => {
          if (cancelled) return;
          setRouter(routerStats);
          setBudget(budgetStats);
        })
        .catch((err) => !cancelled && setError(err.message));
    }
    load();
    const interval = setInterval(load, 4000);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, []);

  if (error) {
    return (
      <div className="card" style={{ borderColor: "var(--red)", color: "var(--red)" }}>
        {error}
      </div>
    );
  }
  if (!router || !budget) return null;

  return (
    <div>
      <div className="page-header">
        <h1 className="page-title">Dynamic Model Router &amp; Budget Governor</h1>
        <p className="page-subtitle">
          Which calls went to a cheap/fast model vs. a premium one, and what it's costing across every team.
        </p>
      </div>

      <div className="grid grid-4">
        <div className="card stat-card">
          <div className="stat-label">
            <Zap size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
            Cheap-Route Share
          </div>
          <div className="stat-value accent">{router.savings_percent}%</div>
          <div className="row-sub" style={{ marginTop: 6 }}>
            {router.cheap_calls} of {router.total_calls} calls
          </div>
        </div>
        <div className="card stat-card">
          <div className="stat-label">
            <Cpu size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
            Premium-Route Calls
          </div>
          <div className="stat-value">{router.premium_calls}</div>
          <div className="row-sub" style={{ marginTop: 6 }}>reserved for complex reasoning</div>
        </div>
        <div className="card stat-card">
          <div className="stat-label">
            <Gauge size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
            Avg. Routing Latency
          </div>
          <div className="stat-value">{router.avg_latency_ms} ms</div>
          <div className="row-sub" style={{ marginTop: 6 }}>classification decision only</div>
        </div>
        <div className="card stat-card">
          <div className="stat-label">
            <DollarSign size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
            Total Spend Tracked
          </div>
          <div className="stat-value accent">${budget.total_spend_usd.toLocaleString()}</div>
          <div className="row-sub" style={{ marginTop: 6 }}>{budget.total_calls} calls, {budget.total_tokens.toLocaleString()} tokens</div>
        </div>
      </div>

      {/* Cheap vs. premium split bar */}
      <div className="card" style={{ marginTop: 16 }}>
        <div className="section-label">Route Split</div>
        <div
          style={{
            display: "flex", height: 10, borderRadius: 999, overflow: "hidden",
            border: "1px solid var(--panel-border)", background: "var(--bg-elevated)",
          }}
        >
          <div style={{ width: `${router.cheap_ratio * 100}%`, background: "var(--teal)" }} />
          <div style={{ width: `${(1 - router.cheap_ratio) * 100}%`, background: "var(--accent)" }} />
        </div>
        <div className="flex-gap" style={{ marginTop: 10, fontSize: 12, color: "var(--text-dim)" }}>
          <span><span style={{ color: "var(--teal)" }}>●</span> Cheap ({router.cheap_calls})</span>
          <span><span style={{ color: "var(--accent)" }}>●</span> Premium ({router.premium_calls})</span>
        </div>
      </div>

      <div className="grid grid-2" style={{ marginTop: 16 }}>
        <div className="card">
          <div className="section-label">Recent Routing Decisions</div>
          {router.recent_decisions.length === 0 ? (
            <div className="empty-state">No routed calls yet.</div>
          ) : (
            router.recent_decisions.map((d, i) => (
              <div className="list-row" key={i}>
                <div>
                  <div className="row-title">{d.model}</div>
                  <div className="row-sub">{d.provider} · {d.complexity} · {d.latency_ms} ms</div>
                </div>
                <span className={"badge " + (TIER_BADGE[d.cost_tier] || "pending")}>{d.cost_tier}</span>
              </div>
            ))
          )}
        </div>

        <div className="card">
          <div className="section-label">Spend by Model</div>
          {Object.keys(budget.spend_by_model).length === 0 ? (
            <div className="empty-state">No spend recorded yet.</div>
          ) : (
            Object.entries(budget.spend_by_model).map(([model, cost]) => (
              <div className="list-row" key={model}>
                <div className="row-title">{model}</div>
                <div className="row-sub">${cost.toLocaleString()}</div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
