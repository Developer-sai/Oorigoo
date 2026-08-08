# Oorigoo — AI Workforce Operating System & AIDE 30-Minute Startup Studio

[![Python](https://img.shields.io/badge/Python-3.12-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688.svg)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-18-61DAFB.svg)](https://reactjs.org/)
[![Vite](https://img.shields.io/badge/Vite-6.4-646CFF.svg)](https://vitejs.dev/)
[![LangGraph](https://img.shields.io/badge/LangGraph-Workflow%20Engine-FF6F61.svg)](https://langchain-ai.github.io/langgraph/)
[![SQLite](https://img.shields.io/badge/SQLite-Persistence-003B57.svg)](https://www.sqlite.org/)
[![MIT AIDE Framework](https://img.shields.io/badge/MIT-AIDE%20Framework-A31F34.svg)](https://mit.edu)

**Oorigoo** is an end-to-end **AI Workforce Operating System** and **AIDE (AI-Driven Enterprise) 30-Minute Startup Studio**.

It reads how an organization actually works (Job Descriptions, SOPs, policies, department specs) and automatically builds, deploys, governs, and continuously improves dedicated AI workforces to execute complex business pipelines.

In addition, Oorigoo incorporates **Paul Cheek's (MIT) 30-Minute Startup Framework**, enabling founders and enterprises to turn an initial problem statement into a fully validated business, financial model, synthetic market validation, pitch deck, brand identity, sales outreach campaign, and a live, deployed Oorigoo AI workforce in under 30 minutes.

---

## 🚀 The AIDE 30-Minute Startup Studio (Paul Cheek / MIT Methodology)

Inspired by Paul Cheek’s live experiment in Belfast, Oorigoo features a dedicated **AIDE Studio** that automates the 10-step AI orchestration workflow:

| Step | Tool / AI Layer | Function in Oorigoo AIDE Engine |
| :--- | :--- | :--- |
| **1** | **GummySearch** | Mines Reddit & community forums for validated consumer & enterprise pain points. |
| **2** | **NotebookLM** | Synthesizes research into a living knowledge base & central AI context brain. |
| **3** | **Orbit JetPack** | Builds a disciplined business plan (TAM/SAM/SOM, pricing, CAC/LTV, GTM strategy). |
| **4** | **Artificial Societies** | Generates 3 target customer AI personas and simulates customer interviews/surveys. |
| **5** | **Meta-Prompting** | NotebookLM acts as conductor, generating specialized prompts for downstream tools. |
| **6** | **Canva AI** | Formulates visual brand guide, color palette tokens (`#6366F1`), and vector logo prompt. |
| **7** | **Gamma AI** | Constructs a 10-slide narrative investor pitch deck structure. |
| **8** | **Lovable.dev** | Defines product MVP feature matrix, tech stack, and vibecoding prompt. |
| **9** | **Apollo AI** | Outlines target buyer filters, cold email sequences, and lead conversion targets. |
| **10** | **Shortcut AI** | Generates 5-Year Pro Forma Financial Model (ARR trajectory, gross margin, payback). |
| **⚡ OS** | **Oorigoo Workforce OS** | **1-Click Deployment**: Automatically converts the venture into a governed AI workforce! |

---

## ⚡ Key Architecture & Features

### 1. Business Intelligence (BI) Engine
Extracts a structured role specification from any uploaded document (or merged company JDs). Parses responsibilities, recurring tasks, KPIs, business rules, required skills, data dependencies, and operational risks.

### 2. Multi-Agent AI Workforce Generator
Picks from **11 agent archetypes** — plus a role-specific **Specialist Agent** built from that role's top responsibility — so Sales, Engineering, HR, Legal, or QA roles produce custom, relevant pipelines:
- `Specialist` (Role-specific lead)
- `Research` & `Analyst`
- `Quality` & `Root Cause`
- `Security` & `Compliance`
- `Documentation` & `Operations`
- `Reporting`
- `Human Review` (Mandatory Governance Checkpoint)

### 3. LangGraph Workflow Engine & Human Governance Layer
Executes multi-agent pipelines in real time with human-in-the-loop interrupts before high-impact nodes:
- **Approve**: Resumes execution, publishes final report, fires Slack/webhook/email integrations.
- **Modify**: Edits output, resumes run, and records correction for continuous learning.
- **Reject**: Halts execution with audit trail rationale.

### 4. Continuous Learning Feedback Loop
When a human manager modifies an agent's output in the Governance Console, that correction is stored in SQLite and automatically injected into that agent archetype's system prompt on future runs — a verifiable feedback loop.

### 5. Knowledge Graph & Company Hub
Connects every role, document, KPI, rule, skill, workforce, and agent. Maps the client organization's internal structure (Teams/Departments, Employees, and New Hires) and links generated AI workforces directly to employee records.

---

## 📁 Repository Layout

```
Oorigoo/
├── backend/            # FastAPI + LangGraph + SQLite service (Python 3.12, venv)
│   ├── app/
│   │   ├── core/       # Config, JWT Auth, SQLite DB, Schemas, Middleware
│   │   ├── routers/    # AIDE, Workforce, Workflows, Governance, Company, Docs, Insights
│   │   ├── services/   # AIDE Engine, BI Engine, Workforce Generator, LangGraph Engine, Learning
│   │   └── tests/      # Isolated Pytest suite (47 unit tests)
│   └── requirements.txt
├── frontend/           # React + Vite Operator Console & AIDE Studio (Node.js)
│   ├── src/
│   │   ├── pages/      # AIDEStudio, Dashboard, CompanyHub, DocumentIngestion, WorkforceStudio, GovernanceConsole, KnowledgeGraph
│   │   └── api/        # REST API & WebSocket client
├── landing-page/       # React + Vite Marketing Site (Node.js)
└── docker-compose.yml  # Multi-container orchestration
```

---

## 🛠️ Quick Start & Local Setup

### Prerequisites
- Python 3.10+ (Python 3.12 recommended)
- Node.js 18+ and `npm`

### 1. Backend Setup

```bash
cd backend
python -m venv venv

# Windows PowerShell:
.\venv\Scripts\pip install -r requirements.txt

# Seed demo organization (Acme Corp, 8 teams, 285 employees):
.\venv\Scripts\python -m app.seed_demo

# Start FastAPI dev server on http://127.0.0.1:8000
.\venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

- **API Documentation (Swagger)**: `http://127.0.0.1:8000/docs`
- **Health Check**: `http://127.0.0.1:8000/api/health`

### 2. Frontend Operator Console & AIDE Studio

```bash
cd frontend
npm install
npm run dev
```

- Opens on `http://localhost:5173` (proxies `/api` calls to `:8000`).

### 3. Landing Page

```bash
cd landing-page
npm install
npm run dev
```

- Opens on `http://localhost:5500`.

---

## 🔑 Demo Credentials

`app/seed_demo.py` creates a demo organization ("Acme Corp"):

- **Email**: `admin@acmecorp.com`
- **Password**: `Admin123!`

---

## 🧪 Testing

Run the backend unit test suite (47 tests):

```bash
cd backend
.\venv\Scripts\pip install -r requirements-dev.txt
.\venv\Scripts\python -m pytest
```

---

## 🐳 Docker Deployment

```bash
docker compose up --build
```

- Backend API: `http://localhost:8000`
- Operator Console: `http://localhost:8080`
- Landing Page: `http://localhost:8081`

---

## 📄 License

Distributed under the MIT License. See `LICENSE` for more details.