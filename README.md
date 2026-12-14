# Orthyn

**Local-First Architecture Intelligence Platform**

> Reconciling intended design, static code, and live runtime behavior in a single evidence-backed architecture graph.

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg)](https://www.python.org/)
[![Status](https://img.shields.io/badge/Status-Early_Development_(v0.1)-orange.svg)](#roadmap)

---

## Overview

**Orthyn** is a local-first architecture intelligence platform for individual developers, engineering teams, and enterprise architects. It reconciles what your team *intended* to build, what is *actually written* in code and configs, and what is *really happening* at runtime—all inside a single, evidence-backed architecture graph.

### In Plain English: Think of Your Codebase Like a Building

As a software project grows—especially now that AI coding assistants like Cursor, Copilot, and Claude generate hundreds of lines of code in seconds—teams run into a silent failure mode: **the code compiles, the tests pass, and the architecture quietly rots.**

Suppose your team agrees on a clear structural rule:

> *The frontend must never talk directly to the database; every request goes through the API layer.*

Three months later, under a tight deadline, a developer—or an AI agent—takes a shortcut and introduces a forbidden import. Or the code looks completely clean, yet a forgotten Docker/Nginx configuration silently routes live production traffic to a legacy database.

**Orthyn acts as a local architectural inspector on your machine.** It puts three sources of truth on the same table and compares them:

1. **Intent (Expected Architecture):** *"How is this system supposed to work?"* — Your `architecture.yaml` rules, ADRs, and approved boundaries.
2. **Code & Config (Declared Architecture):** *"What is actually written in the repo?"* — Static imports, modules, Docker Compose services, and API contracts.
3. **Runtime (Observed Architecture):** *"What is actually talking to what in production?"* — Live service-to-service traffic from OpenTelemetry traces.

Whenever these three realities disagree, Orthyn flags the contradiction with concrete proof:

* *"Your rules forbid A from accessing C, but `checkout.py` (line 42) imports it directly."*
* *"Static code looks clean, but live runtime traffic is still hitting `legacy-db`."*

```text
Intent   : Frontend -> API Gateway -> Payment Service -> Payment DB
Code     : Frontend -> API Gateway -> Payment Service -> Payment DB
Runtime  : Frontend -> API Gateway -> Payment Service -> Payment DB
                                                      \-> Legacy DB  [!] UNDECLARED DRIFT
```

### What Using Orthyn Looks Like

1. **Run locally, keep your code private:** Point Orthyn at your repository on your own machine—no source code is uploaded to external servers.
2. **Explore the live map:** Orthyn scans the codebase deterministically and renders an interactive graph showing how modules, services, and layers connect.
3. **Zero-friction setup for undocumented repos:** Have no architecture docs yet? Orthyn's *Discovery Wizard* infers your current layer structure and asks you to confirm or refine it into enforceable rules.
4. **Catch drift and blast radius early:** As new code lands, Orthyn highlights rule violations in red, shows which downstream modules are affected before you merge (*"changing this file impacts 4 modules"*), and optionally explains complex dependencies in plain language via an AI layer grounded strictly in verified evidence (`Evidence[]`).

---

## How Orthyn Differs

Existing tools typically observe only one layer of the system. Orthyn reconciles all three layers in one local-first model:

| Capability | Static Linters / Rule Tools *(e.g., SonarQube, ArchUnit, Erode)* | Observability Tools *(e.g., Grafana, OpenTelemetry)* | Code Graph Tools *(e.g., Enola)* | **Orthyn** |
| :--- | :---: | :---: | :---: | :---: |
| Local-first static code graph | Partial | No | Yes | **Yes** |
| Declarative architecture rules (`architecture.yaml`) | Yes | No | Yes | **Yes** |
| Runtime traffic reconciliation (Intent vs. Code vs. Live) | No | Traffic only (no rules) | No | **Yes** |
| Multi-source `Evidence[]` per dependency edge | No | No | Partial | **Yes** |
| Cold-start Architecture Discovery Wizard (for undocumented repos) | No | No | No | **Yes** |
| Subgraph-grounded, optional AI explanations & MCP context | No | No | Agent-driven | **Yes** |

---

## Core Design Principles

* **Local-First & Privacy by Default:** Source code never leaves your machine or private environment. Sensitive files (`.env`, credentials, secrets) are excluded from scanning by default.
* **Deterministic Graph First, AI Second:** Orthyn never uses an LLM to hallucinate architecture diagrams. Parsers (AST / Tree-sitter) build the deterministic graph first; AI is strictly an optional, provider-agnostic layer that reasons over relevant subgraphs and verified evidence.
* **Evidence-Backed Trust:** Every detected dependency, violation, and impact path links directly to concrete evidence (exact source line, rule definition, or runtime trace).
* **Open-Core Ready:** Core scanning, graphing, and local rule enforcement stay open and usable offline; team synchronization, centralized governance, and enterprise integrations layer cleanly on top.

---

## Architecture & Tech Stack

```text
[Source Code / Configs / Rules / OTel Traces]
                     |
                     v
       +---------------------------+
       |   Local Analysis Engine   |  (Python AST, Tree-sitter, Config & Runtime Adapters)
       +---------------------------+
                     |
                     v
       +---------------------------+
       | Unified Architecture Graph|  (NetworkX + SQLite: Nodes, Edges, Evidence[], Snapshots)
       +---------------------------+
            /        |        \
           v         v         v
    [Rules Engine] [API/CLI] [Optional AI / MCP Adapter]
                     |
                     v
          [Interactive Map UI]        (React + TypeScript + React Flow)
```

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| **Backend & API** | Python 3.11+, FastAPI, Pydantic | Core analysis API, data validation, and rule orchestration |
| **Static Analyzers** | Python `ast` (Phase 1), Tree-sitter (Phase 2) | Deterministic multi-language dependency extraction |
| **Graph & Storage** | NetworkX, SQLite *(PostgreSQL in Team Layer)* | Graph traversal, cycle/impact analysis, and local persistence |
| **CLI** | Typer, Rich | Local repository scanning, drift checks, and CI/CD hooks |
| **Frontend UI** | React, TypeScript, React Flow | Interactive hierarchical architecture map and evidence inspector |
| **Runtime (Phase 2)** | OpenTelemetry Collector | Ingesting live service graphs to reconcile against static code |
| **AI & Agents (Phase 2)** | Provider Adapter (Gemini / OpenAI / Ollama), MCP | Subgraph-grounded Q&A and guardrails for AI coding agents |
| **Quality & Testing** | Pytest, Ruff | Unit/integration testing, linting, and Precision/Recall benchmarks |

---

## Project Structure

```text
orthyn/
├── backend/
│   ├── app/
│   │   ├── api/                # FastAPI routers & request/response endpoints
│   │   ├── cli/                # Typer CLI commands (scan, check, diff) [planned]
│   │   ├── core/               # Unified Graph models (Node, Edge, Evidence, Snapshot)
│   │   ├── analyzers/          # Static code (AST/Tree-sitter), config & runtime parsers
│   │   ├── rules/              # architecture.yaml loader & violation evaluation engine
│   │   ├── __init__.py
│   │   └── main.py             # FastAPI application entry point
│   ├── tests/                  # Pytest unit & integration test suite
│   └── pyproject.toml          # Python dependencies, build metadata, and Ruff config
├── frontend/                   # React + TypeScript + React Flow interactive map UI
├── benchmarks/                 # Controlled repos with injected violations (Precision/Recall)
├── docs/                       # Architecture Decision Records (ADRs), schemas, specs
├── .env.example                # Safe environment variable template (no secrets)
├── .gitignore
├── LICENSE                     # Apache License 2.0
└── README.md
```

---

## Installation & Usage

### Prerequisites
* **Python 3.11+**
* **Git**
* **Node.js 20+** *(required once frontend development begins)*

### 1. Clone the Repository
```bash
git clone https://github.com/enesatagan/orthyn.git
cd orthyn
```

### 2. Create and Activate a Virtual Environment

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install Dependencies (Editable Mode + Dev Tools)
```bash
python -m pip install --upgrade pip
pip install -e "./backend[dev]"
```

### 4. Configure Environment & Run the Local Engine
```bash
cp .env.example .env
uvicorn app.main:app --app-dir backend --reload
```

Verify the engine is running:
* Health endpoint: `http://127.0.0.1:8000/health`
* Interactive API docs (Swagger UI): `http://127.0.0.1:8000/docs`

### 5. Defining Architectural Rules (Target Format)
Orthyn evaluates repositories against a declarative `architecture.yaml` file at the project root:

```yaml
architecture:
  layers:
    - name: frontend
      path: frontend/**
    - name: api
      path: backend/api/**
    - name: service
      path: backend/services/**
    - name: database
      path: backend/models/**

  rules:
    - id: frontend-no-database
      from: frontend
      to: database
      action: deny
      severity: critical

    - id: no-circular-dependencies
      type: cycle_detection
      severity: high
```

### 6. Running Linter & Tests
```bash
ruff check backend
pytest backend/tests
```



---

## Roadmap

- [ ] **Phase 0 — Foundation:** Monorepo layout, `.venv` setup, FastAPI skeleton, Apache 2.0 license, contributor workflow
- [ ] **Phase 1 — Core PoC:** Unified Graph schema (`Node`/`Edge`/`Evidence`), Python AST analyzer, `architecture.yaml` rule engine, initial React Flow map
- [ ] **Phase 2A — Multi-Layer Analysis:** Tree-sitter support (Python + TypeScript/React), Docker Compose parser, Architecture Discovery Wizard, Git Architecture Diff
- [ ] **Phase 2B — Three Realities & AI:** OpenTelemetry runtime trace reconciliation, subgraph-grounded AI Architecture Guide, MCP server for coding agents
- [ ] **Phase 2C — Validation & Benchmarks:** Controlled benchmark suite measuring Precision, Recall, False Positive Rate, and analysis speed

---

## License

This project is licensed under the **Apache License 2.0** — see the [LICENSE](LICENSE) file for details.