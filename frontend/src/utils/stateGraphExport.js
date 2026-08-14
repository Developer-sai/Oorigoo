const NODE_WIDTH = 208;
const NODE_HEIGHT = 68;

function safeMermaidId(id) {
  return id.replace(/[^A-Za-z0-9_]/g, "_") || "n";
}

/** Client-side Mermaid renderer mirroring the shape of the backend's
 * app.services.diagram_layout.to_mermaid -- built here rather than round-
 * tripping to the backend since the full graph (nodes+edges) is already
 * in hand after the initial fetch. */
export function toMermaid(nodes, edges, direction = "TD") {
  const idMap = Object.fromEntries(nodes.map((n) => [n.id, safeMermaidId(n.id)]));
  const lines = [`flowchart ${direction}`];
  for (const n of nodes) {
    const label = String(n.label || n.id).replace(/"/g, "'");
    lines.push(`    ${idMap[n.id]}["${label}"]`);
  }
  for (const e of edges) {
    if (!(e.source in idMap) || !(e.target in idMap)) continue;
    const arrow = e.relation ? `-->|${e.relation.replace(/\|/g, "/")}|` : "-->";
    lines.push(`    ${idMap[e.source]} ${arrow} ${idMap[e.target]}`);
  }
  return lines.join("\n");
}

function layoutBounds(nodes) {
  if (!nodes.length) return { offsetX: 0, offsetY: 0, width: 400, height: 300 };
  const xs = nodes.map((n) => n.x || 0);
  const ys = nodes.map((n) => n.y || 0);
  const offsetX = -Math.min(...xs) + 40;
  const offsetY = -Math.min(...ys) + 40;
  const width = Math.max(...xs.map((x) => x + offsetX)) + NODE_WIDTH + 60;
  const height = Math.max(...ys.map((y) => y + offsetY)) + NODE_HEIGHT + 60;
  return { offsetX, offsetY, width, height };
}

/** A static, self-contained SVG string of the graph -- independent of the
 * interactive canvas's live pan/zoom transform, so "Export SVG" always
 * captures the whole diagram at its natural layout, not whatever happens
 * to be in the current viewport. */
export function toSvgString(nodes, edges, title = "State Graph") {
  const { offsetX, offsetY, width, height } = layoutBounds(nodes);
  const byId = Object.fromEntries(nodes.map((n) => [n.id, { ...n, px: (n.x || 0) + offsetX, py: (n.y || 0) + offsetY }]));

  const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

  const edgePaths = edges
    .map((e) => {
      const s = byId[e.source];
      const t = byId[e.target];
      if (!s || !t) return "";
      const sx = s.px + NODE_WIDTH / 2, sy = s.py + NODE_HEIGHT;
      const tx = t.px + NODE_WIDTH / 2, ty = t.py;
      const midY = (sy + ty) / 2;
      const stroke = e.kind === "interrupt" ? "#f5455c" : e.kind === "retry" ? "#f5a524" : "#3a3f52";
      return `<path d="M ${sx} ${sy} C ${sx} ${midY}, ${tx} ${midY}, ${tx} ${ty}" fill="none" stroke="${stroke}" stroke-width="1.6" opacity="0.85" marker-end="url(#arrow)" />`;
    })
    .join("\n  ");

  const nodeRects = Object.values(byId)
    .map((n) => `
  <g transform="translate(${n.px}, ${n.py})">
    <rect width="${NODE_WIDTH}" height="${NODE_HEIGHT}" rx="12" fill="#10131c" stroke="#2a2f42" stroke-width="1.3" />
    <text x="16" y="24" font-family="Inter, sans-serif" font-size="13" font-weight="600" fill="#e8eaf0">${esc((n.label || "").slice(0, 26))}</text>
    <text x="16" y="42" font-family="Inter, sans-serif" font-size="10.5" fill="#565c6e">${esc((n.category || "").replace(/_/g, " "))}</text>
  </g>`)
    .join("");

  return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">
  <title>${esc(title)}</title>
  <defs>
    <marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
      <path d="M0,0 L8,4 L0,8 Z" fill="#565c6e" />
    </marker>
  </defs>
  <rect width="${width}" height="${height}" fill="#0a0d14" />
  ${edgePaths}
  ${nodeRects}
</svg>`;
}

export function downloadText(filename, content, mime = "text/plain") {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
