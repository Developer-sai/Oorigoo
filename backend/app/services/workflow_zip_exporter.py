"""Packages an approved WorkforceTeam into a self-contained, runnable ZIP:
the same standalone LangGraph Python export app.services.
langgraph_code_generator already produces (`workflow.py`), plus a tiny
FastAPI test server (`app.py`) and a single-page dark-mode UI
(`templates/index.html`) so a user can actually *run* the exported
workflow and watch it step through, not just read the code.

Everything in the bundle is offline by design, same as workflow.py
itself: no API key, no network call, `pip install -r requirements.txt`
and it runs. `app.py` is a thin wrapper around workflow.py's own
`build_graph()` -- it doesn't reimplement graph logic, just exposes it
over HTTP for the bundled UI to drive.
"""
from __future__ import annotations

import ast
import io
import json
import zipfile

from app.core.schemas import WorkforceTeam
from app.services import langgraph_code_generator

_REQUIREMENTS = "langgraph==0.2.62\nfastapi>=0.115\nuvicorn[standard]>=0.32\n"

_APP_PY_TEMPLATE = '''"""Standalone test server for the exported workflow -- a thin FastAPI
wrapper around workflow.py's own build_graph(), so the bundled UI
(templates/index.html) can run the workflow, watch it pause at a human
checkpoint, and resume it, over plain HTTP. No dependency on Oorigoo
itself; this file only ever imports from workflow.py, a sibling in this
same bundle.

Run:  python app.py    then open http://localhost:8000
"""
from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from workflow import GraphState, build_graph

app = FastAPI(title={team_name!r})
_compiled = build_graph()
_INDEX_HTML = (Path(__file__).parent / "templates" / "index.html").read_text(encoding="utf-8")


class RunRequest(BaseModel):
    context: str = ""


class ResumeRequest(BaseModel):
    thread_id: str


def _state_response(thread_id: str, state) -> dict:
    return {{
        "thread_id": thread_id,
        "status": "paused" if state.next else "complete",
        "next": list(state.next),
        "outputs": state.values.get("outputs", {{}}),
    }}


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    return _INDEX_HTML


@app.post("/api/run")
async def run_workflow(body: RunRequest) -> dict:
    thread_id = uuid.uuid4().hex
    config = {{"configurable": {{"thread_id": thread_id}}}}
    initial_state: GraphState = {{"outputs": {{}}, "context": body.context}}
    await _compiled.ainvoke(initial_state, config)
    state = await _compiled.aget_state(config)
    return _state_response(thread_id, state)


@app.post("/api/resume")
async def resume_workflow(body: ResumeRequest) -> dict:
    config = {{"configurable": {{"thread_id": body.thread_id}}}}
    state = await _compiled.aget_state(config)
    if not state.next:
        raise HTTPException(status_code=409, detail="This run is not paused -- nothing to resume.")
    await _compiled.ainvoke(None, config)
    state = await _compiled.aget_state(config)
    return _state_response(body.thread_id, state)


@app.get("/api/state/{{thread_id}}")
async def get_state(thread_id: str) -> dict:
    config = {{"configurable": {{"thread_id": thread_id}}}}
    state = await _compiled.aget_state(config)
    return _state_response(thread_id, state)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
'''

_INDEX_HTML_TEMPLATE = '''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>{team_name} -- Workflow Test Runner</title>
<style>
  :root {{ color-scheme: dark; }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 32px; min-height: 100vh;
    background: #0a0d14; color: #e8eaf0;
    font-family: -apple-system, "Segoe UI", Inter, sans-serif;
  }}
  .wrap {{ max-width: 760px; margin: 0 auto; }}
  h1 {{ font-size: 22px; margin: 0 0 4px; }}
  .sub {{ color: #8b91a3; font-size: 13px; margin: 0 0 24px; }}
  .card {{
    background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.08);
    border-radius: 12px; padding: 20px; margin-bottom: 16px;
  }}
  textarea {{
    width: 100%; min-height: 100px; background: #10131c; color: #e8eaf0;
    border: 1px solid rgba(255,255,255,0.08); border-radius: 8px; padding: 10px;
    font-family: inherit; font-size: 13px; resize: vertical;
  }}
  button {{
    background: linear-gradient(135deg, #6f5cff, #4c3ce0); color: white; border: none;
    border-radius: 8px; padding: 10px 18px; font-weight: 600; font-size: 13px;
    cursor: pointer; margin-top: 12px;
  }}
  button:disabled {{ opacity: 0.5; cursor: not-allowed; }}
  button.secondary {{ background: #10131c; border: 1px solid rgba(255,255,255,0.08); }}
  .badge {{
    display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 11px;
    font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em;
  }}
  .badge.paused {{ background: rgba(245,165,36,0.15); color: #f5a524; }}
  .badge.complete {{ background: rgba(45,212,191,0.15); color: #2dd4bf; }}
  .step {{ border-bottom: 1px solid rgba(255,255,255,0.08); padding: 10px 0; }}
  .step:last-child {{ border-bottom: none; }}
  .step-name {{ font-weight: 600; font-size: 13px; margin-bottom: 4px; }}
  pre {{
    white-space: pre-wrap; font-size: 12.5px; color: #8b91a3; margin: 0;
    max-height: 160px; overflow-y: auto;
  }}
  #error {{ color: #f5455c; font-size: 12.5px; margin-top: 8px; }}
</style>
</head>
<body>
<div class="wrap">
  <h1>{team_name}</h1>
  <p class="sub">Standalone LangGraph workflow test runner -- runs fully offline.</p>

  <div class="card">
    <div style="margin-bottom: 8px; font-size: 12px; color: #8b91a3;">Seed context</div>
    <textarea id="context" placeholder="Paste any seed context for the first agent..."></textarea>
    <button id="runBtn" onclick="runWorkflow()">Run Workflow</button>
    <div id="error"></div>
  </div>

  <div class="card" id="statusCard" style="display:none;">
    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom: 12px;">
      <strong>Run <span id="threadId"></span></strong>
      <span id="statusBadge" class="badge"></span>
    </div>
    <div id="steps"></div>
    <button id="resumeBtn" class="secondary" onclick="resumeWorkflow()" style="display:none;">
      Approve &amp; Continue
    </button>
  </div>
</div>

<script>
let currentThreadId = null;

function renderState(data) {{
  document.getElementById("statusCard").style.display = "block";
  document.getElementById("threadId").textContent = data.thread_id;
  const badge = document.getElementById("statusBadge");
  badge.className = "badge " + data.status;
  badge.textContent = data.status;

  const steps = document.getElementById("steps");
  steps.innerHTML = "";
  for (const [agentId, output] of Object.entries(data.outputs)) {{
    if (agentId === "_latest") continue;
    const div = document.createElement("div");
    div.className = "step";
    div.innerHTML = "<div class=\\"step-name\\">" + agentId + "</div><pre></pre>";
    div.querySelector("pre").textContent = output;
    steps.appendChild(div);
  }}

  const resumeBtn = document.getElementById("resumeBtn");
  resumeBtn.style.display = data.status === "paused" ? "inline-block" : "none";
  if (data.status === "paused") {{
    const div = document.createElement("div");
    div.className = "step";
    div.innerHTML = "<div class=\\"step-name\\">Paused before: " + data.next.join(", ") + "</div>";
    steps.appendChild(div);
  }}
}}

async function runWorkflow() {{
  const btn = document.getElementById("runBtn");
  btn.disabled = true;
  document.getElementById("error").textContent = "";
  try {{
    const res = await fetch("/api/run", {{
      method: "POST", headers: {{"Content-Type": "application/json"}},
      body: JSON.stringify({{context: document.getElementById("context").value}}),
    }});
    if (!res.ok) throw new Error((await res.json()).detail || res.statusText);
    const data = await res.json();
    currentThreadId = data.thread_id;
    renderState(data);
  }} catch (err) {{
    document.getElementById("error").textContent = err.message;
  }} finally {{
    btn.disabled = false;
  }}
}}

async function resumeWorkflow() {{
  if (!currentThreadId) return;
  const btn = document.getElementById("resumeBtn");
  btn.disabled = true;
  document.getElementById("error").textContent = "";
  try {{
    const res = await fetch("/api/resume", {{
      method: "POST", headers: {{"Content-Type": "application/json"}},
      body: JSON.stringify({{thread_id: currentThreadId}}),
    }});
    if (!res.ok) throw new Error((await res.json()).detail || res.statusText);
    renderState(await res.json());
  }} catch (err) {{
    document.getElementById("error").textContent = err.message;
  }} finally {{
    btn.disabled = false;
  }}
}}
</script>
</body>
</html>
'''

_README_TEMPLATE = """# {team_name} -- Standalone Workflow Bundle

Exported by Oorigoo. This bundle has zero dependency on Oorigoo itself --
everything it needs is in this folder.

## Contents

- `workflow.py` -- the real, runnable LangGraph `StateGraph` for this workforce
  (one node per agent, in pipeline order, paused before any agent that
  requires human approval). Runs fully offline out of the box via a
  built-in heuristic responder; swap it out for a real LLM call to
  upgrade output quality without touching the graph structure.
- `app.py` + `templates/index.html` -- a small local test server + UI for
  running the workflow interactively in a browser.
- `sample_input.json` -- example seed context extracted from the role this
  workforce was generated for.
- `requirements.txt` -- the only third-party packages this bundle needs.

## Run it

```bash
pip install -r requirements.txt

# Option A: one-shot CLI run
python workflow.py

# Option B: interactive test UI
python app.py
# then open http://localhost:8000
```

## Agents in this workflow

{agent_list}
"""


def _agent_list_markdown(team: WorkforceTeam) -> str:
    ordered = sorted(team.agents, key=lambda a: a.order)
    lines = []
    for a in ordered:
        gate = " *(requires human approval)*" if a.requires_human_approval else ""
        lines.append(f"{a.order + 1}. **{a.name}** ({a.archetype.value}){gate} -- {a.goal}")
    return "\n".join(lines)


def build_workflow_zip(team: WorkforceTeam) -> bytes:
    """Builds the ZIP bundle in memory. Self-checks every generated .py
    file with ast.parse() before packaging -- a bug here must fail loudly
    in this module's own tests, never hand back a broken bundle."""
    workflow_code = langgraph_code_generator.generate_code(team, filename="workflow.py")
    ast.parse(workflow_code)

    app_code = _APP_PY_TEMPLATE.format(team_name=team.name)
    ast.parse(app_code)

    index_html = _INDEX_HTML_TEMPLATE.format(team_name=team.name.replace("<", "&lt;").replace(">", "&gt;"))
    readme = _README_TEMPLATE.format(team_name=team.name, agent_list=_agent_list_markdown(team))

    seed_context = team.source_role.raw_text_excerpt or "\n".join(team.source_role.responsibilities)
    sample_input = json.dumps({"context": seed_context}, indent=2)

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("workflow.py", workflow_code)
        archive.writestr("app.py", app_code)
        archive.writestr("templates/index.html", index_html)
        archive.writestr("requirements.txt", _REQUIREMENTS)
        archive.writestr("sample_input.json", sample_input)
        archive.writestr("README.md", readme)
    return buffer.getvalue()
