<div align="center">

<a href="https://github.com/ehsanaiverse/CareerCopilot_AI/actions/workflows/ci.yml"><img src="https://github.com/ehsanaiverse/CareerCopilot_AI/actions/workflows/ci.yml/badge.svg" alt="CI"/></a>
<img src="https://img.shields.io/badge/Status-Active-brightgreen?style=for-the-badge&logo=amazonwebservices" alt="Active"/>
<img src="https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python"/>
<img src="https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI"/>
<img src="https://img.shields.io/badge/LangGraph-Workflows-FF6B6B?style=for-the-badge" alt="LangGraph"/>
<img src="https://img.shields.io/badge/LangChain-Integration-3776AB?style=for-the-badge" alt="LangChain"/>
<img src="https://img.shields.io/badge/Docker-Ready-2496ED?style=for-the-badge&logo=docker&logoColor=white" alt="Docker"/>

<br/>
<br/>

```
  ██████╗ █████╗ ██████╗ ███████╗███████╗██████╗      ██████╗ ██████╗ ██████╗ ██╗██╗      ██████╗ ████████╗
 ██╔════╝██╔══██╗██╔══██╗██╔════╝██╔════╝██╔══██╗    ██╔════╝██╔═══██╗██╔══██╗██║██║     ██╔═══██╗╚══██╔══╝
 ██║     ███████║██████╔╝█████╗  █████╗  ██████╔╝    ██║     ██║   ██║██████╔╝██║██║     ██║   ██║   ██║   
 ██║     ██╔══██║██╔══██╗██╔══╝  ██╔══╝  ██╔══██╗    ██║     ██║   ██║██╔═══╝ ██║██║     ██║   ██║   ██║   
 ╚██████╗██║  ██║██║  ██║███████╗███████╗██║  ██║    ╚██████╗╚██████╔╝██║     ██║███████╗╚██████╔╝   ██║   
  ╚═════╝╚═╝  ╚═╝╚═╝  ╚═╝╚══════╝╚══════╝╚═╝  ╚═╝    ╚═════╝ ╚═════╝ ╚═╝     ╚═╝╚══════╝ ╚═════╝    ╚═╝   
```

### Your Agentic Job Matcher & Career Strategist

*Stop applying blindly. Start landing interviews.*

**🚀 Live Demo: [careercopilot-ai-1kc3.onrender.com](https://careercopilot-ai-1kc3.onrender.com)** — free-tier hosting, so the first load after idle may take ~50 seconds to wake up. Bring your own API key in Settings to use the AI features.

<br/>


</div>

---


## Screenshots

| Home | Job Matching |
|---|---|
| ![Home](docs/screenshots/home.png) | ![Job Matching](docs/screenshots/jobs.png) |

| Career Plan | Settings (Bring Your Own Key) |
|---|---|
| ![Career Plan](docs/screenshots/career-plan.png) | ![Settings](docs/screenshots/settings.png) |

---

## Architecture

```mermaid
flowchart TB
    U[User Browser] --> FE[Vanilla JS Frontend<br/>frontend/]
    FE -->|REST /api| API[FastAPI Backend<br/>backend/main.py + backend/api/]
    API --> ORCH[LangGraph Orchestrator<br/>backend/graphs/orchestrator.py]
    ORCH --> G1[Resume Parser Graph]
    ORCH --> G2[Job Matcher Graph]
    ORCH --> G3[ATS Analyzer Graph]
    ORCH --> G4[Career Strategist Graph]
    ORCH --> G5[Interview Coach Graph]
    ORCH --> G6[Chat + Cover Letter Graphs]
    G1 & G2 & G3 & G4 & G5 & G6 --> SVC[Services Layer<br/>backend/services/]
    SVC --> LLM[LLM Providers - BYOK<br/>Gemini / OpenAI / Groq / DeepSeek / Qwen]
    SVC --> JOBS[Job Sources<br/>LinkedIn / Remotive / Jobicy]
    API --> STORE[(In-Memory Store<br/>backend/store)]
    API --> PDF[PDF / DOCX Export]
    subgraph Deploy[Deployment]
        GH[GitHub Actions CI<br/>244 tests, Python 3.11/3.12] -->|checks pass| RENDER[Render - Docker<br/>auto-deploy from main]
    end
```

---

## Overview

**CareerCopilot AI** is a multi-workflow AI system that automates every stage of the modern job search. Built on **LangGraph** and **LangChain**, it deploys six specialized workflows — **Resume Parser**, **Job Matcher**, **ATS Analyzer**, **Career Strategist**, **Interview Coach**, and **Chat Assistant** — that work together through shared state to find your dream roles, optimize your resume, and build a personalized career roadmap.

Users bring their own API key (Gemini, OpenAI, Groq, DeepSeek, or Qwen) via the Settings panel — no server-side keys required.

> **No more spray-and-pray applications. Just targeted, data-driven career moves.**

---

## Features

| Feature | Description |
|---|---|
| **Resume Parsing** | PDF/DOCX extraction into structured profiles with skill detection |
| **Multi-Source Job Discovery** | Aggregates listings from LinkedIn, Remotive, and Jobicy with deduplication |
| **Skill-Based Job Matching** | Multi-factor scoring: skill overlap, experience, seniority, location, salary, and semantic similarity |
| **ATS Compatibility Scoring** | Keyword coverage, skill gaps, experience alignment, and LLM-powered recommendations |
| **Strategic Career Planning** | Skill gap analysis, market intelligence, learning roadmaps, and action plans |
| **Interview Preparation** | Question generation with answer evaluation across technical, behavioral, and system design categories |
| **Cover Letter Generation** | Tailored cover letters with tone selection (professional, enthusiastic, confident, creative) |
| **AI Chat Assistant** | Context-aware coaching with conversation history and tool usage tracking |
| **Model Settings** | Choose your AI provider and model from the UI — Gemini, OpenAI, DeepSeek, Qwen, Groq — with per-user API key |
| **Premium UI** | Glassmorphism design with dynamic particles, micro-animations, and dark-mode aesthetic |

---

## Tech Stack

### Backend — AI & Logic
- **Framework**: [FastAPI](https://fastapi.tiangolo.com/) (Python 3.11+)
- **AI Orchestration**: [LangGraph](https://langchain-ai.github.io/langgraph/) — stateful graph workflows
- **LLM Integration**: [LangChain](https://www.langchain.com/) — `ChatGoogleGenerativeAI`, `ChatOpenAI`, `ChatGroq` for per-provider model routing
- **LLM Fallback**: [LiteLLM](https://docs.litellm.ai/) — provider-aware model fallback
- **Database**: SQLite (in-memory store for demo; PostgreSQL-ready via SQLAlchemy 2.0)
- **Auth**: Guest user auth with `X-API-Key` / `X-Model` per-request headers
- **Resume Parsing**: PyMuPDF, python-docx
- **Scraping**: HTTPX, BeautifulSoup4
- **ML**: scikit-learn (skill matching, embeddings)

### Frontend — UI/UX
- **Styling**: Custom CSS with glassmorphism design system
- **Logic**: Vanilla JavaScript (Async/Await API integration)
- **Markdown**: marked.js for career plan rendering
- **Aesthetics**: Glassmorphism, micro-animations, backdrop filters, particle effects

### DevOps & Infrastructure
- **Hosting**: Render — Docker container, auto-deploy from `main` after CI passes
- **Containerization**: [Docker](https://www.docker.com/) — multi-stage build, non-root user
- **Dependency Management**: pip + uv

---

## Project Architecture

```
CareerCopilot_AI/
│
├── backend/                     # FastAPI + LangGraph Backend
│   ├── main.py                  # App entrypoint, CORS, static files, middleware
│   ├── core/
│   │   ├── config.py            # Pydantic settings (env-driven)
│   │   ├── models.py            # SQLAlchemy ORM models
│   │   ├── schemas.py           # Pydantic request/response schemas
│   │   ├── state.py             # LangGraph TypedDict state definitions
│   │   ├── store.py             # In-memory data store
│   │   └── types.py             # Shared type definitions
│   │
│   ├── graphs/                  # LangGraph workflow definitions
│   │   ├── orchestrator.py      # Pipeline registry & full-pipeline coordinator
│   │   ├── resume_graph.py      # Resume parsing workflow
│   │   ├── job_graph.py         # Job discovery & matching workflow
│   │   ├── ats_graph.py         # ATS scoring workflow
│   │   ├── career_graph.py      # Career planning workflow
│   │   ├── interview_graph.py   # Interview prep workflow
│   │   ├── cover_letter_graph.py# Cover letter generation workflow
│   │   └── chat_graph.py        # Conversational AI workflow
│   │
│   ├── services/                # Deterministic & LLM-powered services
│   │   ├── resume_parser.py     # PDF/DOCX -> structured profile
│   │   ├── job_normalizer.py    # Raw job data normalization
│   │   ├── job_deduplicator.py  # Cross-source deduplication
│   │   ├── skill_matcher.py     # Multi-factor skill matching
│   │   ├── skill_aliases.py     # Skill name normalization
│   │   ├── skill_gap_engine.py  # Gap analysis & learning paths
│   │   ├── ats_engine.py        # Deterministic ATS scoring
│   │   ├── market_analyzer.py   # Market intelligence aggregation
│   │   ├── embeddings.py        # Vector embedding service
│   │   ├── cache.py             # In-memory caching
│   │   ├── llm_service.py       # LangChain model factory, fallback, cost tracking
│   │   └── job_sources/         # Job board integrations
│   │       ├── base.py          # Abstract source interface
│   │       ├── linkedin.py      # LinkedIn Guest API
│   │       ├── remotive.py      # Remotive Public API
│   │       ├── jobicy.py        # Jobicy Public API
│   │       ├── generic_scraper.py
│   │       └── manager.py       # Source orchestrator
│   │
│   ├── api/                     # FastAPI route handlers
│   │   ├── router.py            # Central router (aggregates sub-routers)
│   │   ├── resume.py            # Resume upload & parsing endpoints
│   │   ├── jobs.py              # Job search, match, and ATS analysis endpoints
│   │   ├── ats.py               # ATS endpoints (placeholder; analysis runs via jobs.py)
│   │   ├── career.py            # Career planning endpoints
│   │   ├── interview.py         # Interview prep endpoints
│   │   ├── cover_letter.py      # Cover letter generation endpoints
│   │   ├── chat.py              # Chat assistant endpoints
│   │   ├── reviews.py           # User review endpoints
│   │   ├── applications.py      # Application tracking endpoints
│   │   ├── auth.py              # Auth endpoints
│   │   └── admin.py             # Admin & health check endpoints
│   │
│   ├── security/                # Auth & rate limiting
│   │   ├── auth.py              # Guest user auth
│   │   ├── rate_limit.py        # Per-IP rate limiting
│   │   └── sanitization.py      # Input sanitization
│   │
│   ├── observability/           # Monitoring & tracing
│   │   ├── tracing.py           # Request tracing middleware
│   │   └── metrics.py           # In-memory metrics collector
│   │
│   └── db/                      # Database layer
│       ├── session.py           # Async session management
│       └── migrations.py        # Alembic migration helpers
│
├── frontend/                    # Static Web Interface
│   ├── index.html               # Glassmorphic UI shell
│   ├── script.js                # API integration & state management
│   ├── style.css                # Custom animations, variables & theme
│   ├── workflow.js              # Workflow visualization
│   └── logo.png                 # App logo
│
├── tests/                       # Test suite
│   ├── unit/                    # Unit tests (ats_engine, job_deduplicator, etc.)
│   ├── integration/             # API integration tests
│   ├── graph/                   # LangGraph workflow tests
│   ├── security/                # Security/sanitization tests
│   └── evaluation/              # (placeholder)
│
├── Dockerfile                   # Multi-stage Docker build
├── docker-compose.yml           # Docker Compose config
├── .dockerignore                # Docker build exclusions
├── conftest.py                  # Pytest fixtures
├── .env.example                 # Environment variable template
├── pyproject.toml               # Project metadata & tool config
├── requirements.txt             # Python dependencies
└── README.md
```

---

## How It Works

<table>
<tr>
<td width="33%" align="center">
<h3>Resume Parser</h3>
<p>Extracts structured profiles from PDF/DOCX. Detects skills, experience, education, and certifications.</p>
</td>
<td width="33%" align="center">
<h3>Job Matcher</h3>
<p>Aggregates from LinkedIn, Remotive, and Jobicy. Normalizes, deduplicates, and scores matches using skill overlap and semantic similarity.</p>
</td>
<td width="33%" align="center">
<h3>ATS Analyzer</h3>
<p>Deterministic keyword/skill/education scoring plus LLM-powered explanations and recommendations.</p>
</td>
</tr>
<tr>
<td width="33%" align="center">
<h3>Career Strategist</h3>
<p>Identifies skill gaps against market demand, generates learning plans, project suggestions, and application strategies.</p>
</td>
<td width="33%" align="center">
<h3>Interview Coach</h3>
<p>Generates targeted questions (technical, behavioral, system design) and evaluates answers with detailed feedback.</p>
</td>
<td width="33%" align="center">
<h3>Chat Assistant</h3>
<p>Context-aware career coaching with tool usage. Answers questions about resume, jobs, ATS scores, and career plans.</p>
</td>
</tr>
</table>

---

## Getting Started

### Prerequisites
- Python **3.11+**
- **Docker** (recommended) or pip

### Option 1 — Docker (Recommended)

```bash
git clone https://github.com/ehsanaiverse/CareerCopilot_AI.git
cd CareerCopilot_AI
docker build -t career-copilot .
docker run -d -p 8000:8000 --name career-copilot -v $(pwd)/data:/app/data career-copilot
```

Open `http://localhost:8000` — configure your API key and model in Settings.

### Option 2 — Local Development

```bash
git clone https://github.com/ehsanaiverse/CareerCopilot_AI.git
cd CareerCopilot_AI
pip install -r requirements.txt
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

Open `http://localhost:8000` in your browser.

**API docs:** `http://localhost:8000/docs`

---

## API Overview

All endpoints are prefixed with `/api`. The optional per-user API key and model are sent via `X-API-Key` and `X-Model` headers.

| Endpoint | Method | Description |
|---|---|---|
| `/api/resumes` | `POST` | Upload and parse a resume (PDF/DOCX) |
| `/api/resumes/{id}` | `GET` / `DELETE` | Fetch or delete a parsed resume |
| `/api/jobs/search` | `POST` | Search jobs by keywords or resume |
| `/api/jobs/{id}/analyze` | `POST` | Run ATS analysis against a job |
| `/api/career/plan` | `POST` | Generate a career plan |
| `/api/career/market` | `GET` | Market intelligence for target roles |
| `/api/career/skill-gaps` | `GET` | Skill gap analysis vs. market demand |
| `/api/interviews` | `POST` | Start an interview session |
| `/api/interviews/{id}/answer` | `POST` | Submit an answer for evaluation |
| `/api/cover-letters` | `POST` | Generate a tailored cover letter |
| `/api/chat` | `POST` | Send a message to the AI assistant |
| `/api/applications` | `POST` / `GET` | Track and list job applications |
| `/api/reviews` | `GET` / `POST` | List or submit user reviews |
| `/api/docs` | `GET` | Interactive Swagger API documentation |

> **Note:** The dedicated `/api/ats/*` routes are currently placeholders. ATS analysis is fully available via [`/api/jobs/{job_id}/analyze`](#api-overview), which invokes the same `ats_graph` pipeline.

---

## Deployment

| Layer | Platform | Purpose |
|---|---|---|
| **Full Stack** | Render | Docker container running FastAPI + static frontend, auto-deployed from `main` after CI passes |


### Deploy on Render

The live demo runs on Render using the included `render.yaml` Blueprint (Docker runtime, health check at `/api/health`). Pushes to `main` deploy automatically after the GitHub Actions CI checks pass.

### Alternative: Deploy on Ubuntu VPS

```bash
# 1. Install Docker on Ubuntu 22.04 / 24.04
sudo apt update && sudo apt install -y git docker.io
sudo systemctl start docker && sudo systemctl enable docker
sudo usermod -aG docker ubuntu
newgrp docker

# 2. Clone and build
git clone https://github.com/ehsanaiverse/CareerCopilot_AI.git
cd CareerCopilot_AI
docker build -t career-copilot .

# 3. Run
docker run -d -p 8000:8000 --name career-copilot \
  -v $(pwd)/data:/app/data \
  career-copilot
```

> **Note:** Open port 8000 in your VPS firewall (and the provider's security list / security group). Users must configure their own API key and model in Settings before using the app.

---

## Roadmap

- [x] Resume parsing with skill detection
- [x] Multi-source job aggregation (LinkedIn, Remotive, Jobicy)
- [x] Skill-based job matching with scoring
- [x] ATS compatibility analysis
- [x] Career planning with skill gap analysis
- [x] Interview preparation with answer evaluation
- [x] Cover letter generation with tone selection
- [x] Conversational AI chat assistant
- [x] User-configurable model and API key (bring your own key)
- [x] Docker deployment on Render with CI-gated auto-deploy
- [x] Multi-language resume support

---

## Contributing

Contributions are welcome! Please open an issue first to discuss what you'd like to change, then submit a pull request.

1. Fork the repository
2. Create your feature branch: `git checkout -b feature/your-feature`
3. Commit your changes: `git commit -m 'Add your feature'`
4. Push to the branch: `git push origin feature/your-feature`
5. Open a Pull Request

---

<div align="center">

Built by **Ehsan Ullah** and **Mouzan Raza**

Originally co-built during a remote hackathon and continued as an open project. Ehsan: [@ehsanaiverse](https://github.com/ehsanaiverse) · Mouzan: [@Dev-with-Mouzan](https://github.com/Dev-with-Mouzan)

*If CareerCopilot helped you land a role, consider giving this repo a star — it means the world!*


</div>
