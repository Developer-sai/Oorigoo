import { useEffect, useState } from "react";
import { AlertTriangle, Brain, CheckCircle2, DollarSign, ShieldCheck, Sparkles } from "lucide-react";
import { api } from "../api/client.js";

export default function ROIMetrics() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    function load() {
      api
        .getROIMetrics()
        .then((res) => !cancelled && setData(res))
        .catch((err) => !cancelled && setError(err.message));
    }
    load();
    const interval = setInterval(load, 5000);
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
  if (!data) return null;

  const { workslop, verification, governance, learning, token_economics: tokens, model_router: router } = data;
  const passRatePercent = Math.round(verification.pass_rate * 100);

  return (
    <div>
      <div className="page-header">
        <h1 className="page-title">Enterprise ROI &amp; Verification</h1>
        <p className="page-subtitle">
          What governance actually caught, what verification actually blocked, and what it's actually costing.
        </p>
      </div>

      <div className="grid grid-4">
        <div className="card stat-card">
          <div className="stat-label">
            <AlertTriangle size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
            Workslop Intercepted
          </div>
          <div className="stat-value accent">{workslop.intercepted_count}</div>
          <div className="row-sub" style={{ marginTop: 6 }}>
            ~${workslop.estimated_cost_saved_usd.toLocaleString()} rework cost estimate
          </div>
        </div>
        <div className="card stat-card">
          <div className="stat-label">
            <DollarSign size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
            LLM Spend Tracked
          </div>
          <div className="stat-value accent">${tokens.total_spend_usd.toLocaleString()}</div>
          <div className="row-sub" style={{ marginTop: 6 }}>{tokens.total_calls} provider calls</div>
        </div>
        <div className="card stat-card">
          <div className="stat-label">
            <ShieldCheck size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
            Verification Pass Rate
          </div>
          <div className="stat-value">{passRatePercent}%</div>
          <div className="row-sub" style={{ marginTop: 6 }}>{verification.total_checks} outputs checked</div>
        </div>
        <div className="card stat-card">
          <div className="stat-label">
            <Brain size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
            Distilled Skills Learned
          </div>
          <div className="stat-value">{learning.total_corrections}</div>
          <div className="row-sub" style={{ marginTop: 6 }}>from human MODIFY edits</div>
        </div>
      </div>

      <div className="grid grid-2" style={{ marginTop: 16 }}>
        <div className="card">
          <div className="section-label">
            <CheckCircle2 size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
            Governance Interceptions
          </div>
          <div className="list-row">
            <div className="row-title">Approved as-is</div>
            <span className="badge approved">{governance.approved}</span>
          </div>
          <div className="list-row">
            <div className="row-title">Modified &amp; learned</div>
            <span className="badge modified">{governance.modified}</span>
          </div>
          <div className="list-row">
            <div className="row-title">Rejected</div>
            <span className="badge rejected">{governance.rejected}</span>
          </div>
          <div className="list-row">
            <div className="row-title">Awaiting review</div>
            <span className="badge pending">{governance.pending}</span>
          </div>
        </div>

        <div className="card">
          <div className="section-label">
            <Sparkles size={12} style={{ marginRight: 4, verticalAlign: -2 }} />
            Model Router &amp; Token Economics
          </div>
          <div className="list-row">
            <div className="row-title">Cheap-model routing</div>
            <div className="row-sub">{router.savings_percent}% of calls</div>
          </div>
          <div className="list-row">
            <div className="row-title">Avg. routing decision latency</div>
            <div className="row-sub">{router.avg_latency_ms} ms</div>
          </div>
          <div className="list-row">
            <div className="row-title">Total tokens metered</div>
            <div className="row-sub">{tokens.total_tokens.toLocaleString()}</div>
          </div>
        </div>
      </div>

      <div className="card" style={{ marginTop: 16 }}>
        <div className="section-label">About the workslop estimate</div>
        <p className="row-sub" style={{ fontSize: 12.5, lineHeight: 1.6 }}>
          {workslop.intercepted_count} is real, measured data: governance requests a human actually MODIFIED or
          REJECTED. The ${workslop.estimated_cost_saved_usd.toLocaleString()} figure is an estimate built from it
          ({workslop.intercepted_count} &times; {workslop.rework_hours_per_incident}h/incident &times; $
          {workslop.hourly_cost_usd}/h, both configurable in app.core.config) -- not a measurement of your
          organization's actual rework time avoided.
        </p>
      </div>
    </div>
  );
}
