import { useState } from "react";
import { Check, ChevronRight, Copy, X } from "lucide-react";

function SchemaTable({ title, schema }) {
  const entries = Object.entries(schema || {});
  if (!entries.length) return null;
  return (
    <div style={{ marginBottom: 14 }}>
      <div className="row-sub" style={{ marginBottom: 6 }}>{title}</div>
      {entries.map(([key, type]) => (
        <div key={key} className="flex-between" style={{ padding: "4px 0", fontSize: 12.5 }}>
          <code style={{ color: "var(--text)" }}>{key}</code>
          <span style={{ color: "var(--text-faint)" }}>{type}</span>
        </div>
      ))}
    </div>
  );
}

/** The "Just View" deep node inspector: schemas, tools, active skills,
 * verification guardrails, and the real Python handler snippet for
 * whichever state node the operator clicked -- read-only by design, no
 * graph-editing affordances. */
export default function StateNodeInspector({ node, onClose }) {
  const [copied, setCopied] = useState(false);

  if (!node) return null;

  function handleCopy() {
    navigator.clipboard?.writeText(node.handler_code || "").then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    });
  }

  return (
    <div className="state-node-inspector">
      <div className="flex-between" style={{ marginBottom: 4 }}>
        <div className="section-label" style={{ marginBottom: 0 }}>
          <ChevronRight size={12} style={{ verticalAlign: -1 }} /> Just View
        </div>
        <button className="btn ghost sm" onClick={onClose} title="Close inspector">
          <X size={14} />
        </button>
      </div>

      <div style={{ marginBottom: 16 }}>
        <div className="row-title" style={{ fontSize: 16 }}>{node.label}</div>
        <div className="tag-list" style={{ marginTop: 6 }}>
          <span className="tag">{(node.category || "").replace(/_/g, " ")}</span>
          {node.requires_human_approval && <span className="tag" style={{ color: "var(--red)", borderColor: "var(--red)" }}>requires human approval</span>}
        </div>
      </div>

      {node.description && (
        <div style={{ marginBottom: 16 }}>
          <div className="row-sub" style={{ marginBottom: 6 }}>What this state does</div>
          <p style={{ fontSize: 13, lineHeight: 1.55, color: "var(--text-dim)", margin: 0 }}>{node.description}</p>
        </div>
      )}

      {node.services && node.services.length > 0 && (
        <div style={{ marginBottom: 16 }}>
          <div className="row-sub" style={{ marginBottom: 6 }}>Services invoked</div>
          <div className="tag-list">
            {node.services.map((s) => (
              <span className="tag" key={s} style={{ fontFamily: "monospace", fontSize: 11 }}>{s}</span>
            ))}
          </div>
        </div>
      )}

      <SchemaTable title="Input schema" schema={node.input_schema} />
      <SchemaTable title="Output schema" schema={node.output_schema} />

      {node.handler_code && (
        <div>
          <div className="flex-between" style={{ marginBottom: 6 }}>
            <div className="row-sub" style={{ marginBottom: 0 }}>Python handler</div>
            <button className="btn ghost sm" onClick={handleCopy}>
              {copied ? <Check size={12} /> : <Copy size={12} />}
              {copied ? "Copied" : "Copy"}
            </button>
          </div>
          <pre className="output-block" style={{ fontFamily: "ui-monospace, 'SFMono-Regular', monospace", fontSize: 11.5 }}>
            {node.handler_code}
          </pre>
        </div>
      )}
    </div>
  );
}
