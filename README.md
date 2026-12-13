# GrowthOS

**AI-powered Growth Intelligence and Execution Platform** for digital-first businesses.

GrowthOS turns company research into evidence-backed growth decisions and measurable execution. It is not a chatbot, a dashboard template, or a collection of automation scripts: it is a structured operating system that carries a company from public-source research through diagnosis, prioritisation, experiment design, execution, measurement and outcome review.

- **Live application:** <https://growthos-woad.vercel.app>
---

## Table of contents

1. [What GrowthOS is](#1-what-growthos-is)
2. [The business problem](#2-the-business-problem)
3. [The solution](#3-the-solution)
4. [Product capabilities](#4-product-capabilities)
5. [End-to-end operational workflow](#5-end-to-end-operational-workflow)
6. [Architecture](#6-architecture)
7. [Research and AI architecture](#7-research-and-ai-architecture)
8. [Data architecture](#8-data-architecture)
9. [Technology stack](#9-technology-stack)
10. [Integrations](#10-integrations)
11. [API architecture](#11-api-architecture)
12. [Deployment architecture](#12-deployment-architecture)
13. [Local development](#13-local-development)
14. [Testing and quality](#14-testing-and-quality)
15. [Reliability, security and limitations](#15-reliability-security-and-limitations)
16. [Product validation and roadmap](#16-product-validation-and-roadmap)
17. [Project structure](#17-project-structure)
18. [License and contribution](#18-license-and-contribution)

---

## 1. What GrowthOS is

GrowthOS is a multi-tenant web application for founders, startup operators, product managers and growth teams who need to decide *where* to invest next and then actually run the work. A company is onboarded once; its public website and other public sources are researched; the collected evidence feeds diagnostic findings; findings become prioritised opportunities; opportunities become experiments; experiments produce execution tasks, metrics and outcome reviews.

### The business problem it solves

Growth work is usually split across a research spreadsheet, a notes document, a metrics dashboard, a task board and a handful of AI chats. Evidence is lost between them, recommendations are disconnected from the data that justified them, and nobody can tell afterwards whether an experiment changed anything. GrowthOS keeps one company-scoped chain of records from source URL to outcome.

### Who it is for

- **SaaS, e-commerce, digital agency and online-service businesses** that sell through a website and run continuous growth experiments.
- **Founders and operators** who need a defensible next action rather than a generic list of ideas.
- **Product and marketing teams** who want research, diagnosis, experiment design and execution tracking in one workspace.
- **Reviewers and engineers** evaluating whether an AI product can stay honest about what it knows.

### Core value proposition

> Turn a company's public footprint into cited evidence, cite that evidence into a diagnosis, and force every opportunity, experiment and task to stay connected to the record that justified it.

GrowthOS is deliberately conservative about AI: deterministic collectors gather sources, AI analyses are grounded against the evidence store, unsupported content is withheld, and the absence of data is reported instead of invented.

---

## 2. The business problem

| Problem | Where GrowthOS addresses it |
| --- | --- |
| Company and market research is fragmented across tabs, documents and tools. | Research runs and evidence records are company-scoped (`research_runs`, `research_pages`, `evidence`). |
| Customer and competitor intelligence is never consolidated. | Five research agents (website, news, market, competitors, customer voice) share one bounded pool; reports consolidate the evidence. |
| Teams cannot identify the actual growth bottleneck. | Diagnostic frameworks run per business model and produce severity, confidence and evidence-linked findings. |
| Recommendations are generic and unsupported. | Intelligence and opportunity generation pass deterministic grounding checks; unsupported claims are withheld or rejected. |
| Opportunities never become executable work. | Opportunities link to experiments, and experiments can be converted into execution tasks with a preserved source reference. |
| Execution and measurement are disconnected. | Execution tasks carry source references; metrics link to experiments; experiment outcomes compare results against targets and baselines. |
| Results do not feed future decisions. | Experiment learnings, outcome snapshots and analytics insights are stored against the same company record. |

---

## 3. The solution

GrowthOS implements a loop rather than a one-shot report:

```
Research → Diagnose → Prioritise → Experiment → Execute → Measure → Learn
```

| Stage | Purpose | Inputs | Outputs | How data moves on |
| --- | --- | --- | --- | --- |
| **Onboard** | Create the company and its context. | Name, website, business model, industry, objective, target customer. | `companies`, `company_profiles`, `growth_objectives`. | Every later record is company-scoped. |
| **Research** | Collect public evidence. | Company website and name. | `research_runs`, `research_pages`, `evidence`. | Evidence IDs are cited by reports, diagnostics and opportunities. |
| **Business intelligence** | Turn evidence into a structured understanding. | Evidence for the run. | `intelligence_reports`, `intelligence_findings`. | The report's evidence IDs feed diagnosis and opportunities. |
| **Diagnose** | Identify bottlenecks with a framework. | Intelligence and evidence. | `diagnostic_runs`, `diagnostic_findings`. | Findings carry severity, confidence and suggested next steps. |
| **Prioritise** | Turn findings into ranked opportunities. | Intelligence report plus diagnostic findings. | `opportunities`, `opportunity_evidence`. | Deterministic priority score; status moves through the opportunity workflow. |
| **Experiment** | Design a testable intervention. | Opportunity or strategy. | `experiments`, `experiment_results`, `experiment_tasks`, `experiment_learnings`. | Experiment handoff is one per opportunity (409 on a second). |
| **Execute** | Do the work and record it. | Strategy, experiment, workflow finding/improvement or manual entry. | `execution_tasks`, dependencies, activity history, `execution_actions`. | Source type/id/label/context are preserved; conversion is idempotent. |
| **Measure** | Record real numbers. | User-entered or CSV-imported observations. | `metrics`, `metric_observations`, `experiment_outcomes`. | Outcomes are compared to target and baseline deterministically. |
| **Learn** | Review what happened. | Results, learnings, execution progress. | Learning notes, outcome snapshots, analytics insights. | Insights and limitations stay attached to the company. |
| **Administer** | Operate the product. | Platform admin grant. | Product analytics, feedback queue. | Admin access is checked server-side on every request. |

---

## 4. Product capabilities

Status legend: **Implemented** (works end to end), **Partial** (works with a documented limit), **Planned** (not built).

### 4.1 Workspace and company management

**Implemented.** Registration creates a user and a private workspace. A company belongs to exactly one workspace (`companies.workspace_id`), and every company-scoped route resolves the authenticated user's workspace before touching data. Companies support create/list/read/update/delete, a company profile (identity, business context, audience, market), growth objectives, activity log and aggregate stats.

### 4.2 Business Intelligence and company research

**Implemented, with external-source limits.** A research run crawls the company's own site (BFS, sitemap discovery, robots.txt, SSRF-safe URL validation), follows relevant internal and external links, and records every fetched page with status, title, extracted text, word count, duration and failure detail. The intelligence endpoint returns a structured company understanding with provenance; `/reports` lists run-scoped intelligence reports.

### 4.3 Multi-agent research orchestration

**Implemented.** Five agents share one discovery/extraction pool:

| Agent | Concern |
| --- | --- |
| `website` | The company's own pages. |
| `news` | Press, blog, announcements. |
| `market` | Industry, customer and solution context. |
| `competitors` | Comparison/alternative pages and the companies they name. |
| `customer_voice` | Testimonials plus public review/community sites the company links to. |

Each URL is fetched once per run. Agents can now reuse an already-scanned page without a second fetch; reuse never consumes the shared page budget. Agent statuses are `completed`, `partially_completed`, `failed` and `skipped`, and `skipped` is reserved for an agent with no credible sources.

### 4.4 Evidence collection, source attribution and grounding

**Implemented.** Every evidence row stores company, research run, source URL, title, source type, dimension, extracted statement, supporting excerpt, observation date, classification and a reliability object (agent, category, domain, directness, extraction, relevance, source class, self-published flag, recency). AI output is checked against these statements by `backend/app/ai/grounding.py`; unsupported numbers and absolute claims are detected before persistence.

### 4.5 Research reports and partial-report handling

**Partial.** A run-scoped intelligence report is generated after a run finishes when an AI provider is configured. The report validator checks citations, role contradictions, registered-office claims, pricing completeness and lexical support. Unsupported sections are replaced with an explicit withheld notice, unsupported findings are dropped individually, and the audit is stored in `aiUsageJson.grounding` with `partial: true`. A report can still fail generation as a whole (for example, no grounded content at all); the run then records `report.status = "failed"` with a `reason` and sanitized claim fingerprints.

### 4.6 Growth Diagnosis

**Implemented.** Diagnostic runs are generated per business model (`saas`, `ecommerce`, `agency`, `services`, `other`) and produce findings with problem statement, description, category, severity, confidence, evidence IDs, root-cause hypothesis, validation method, suggested next step, impact, urgency, effort and a deterministic priority score. A finding without evidence is explicitly marked as a hypothesis.

### 4.7 Growth Opportunities and prioritisation

**Implemented.** Opportunities carry title, description, supporting evidence, expected impact, confidence, effort, risk, status and next action. The generation engine builds them from intelligence/diagnostics, filters invalid evidence references and rejects normalized duplicates. `priorityScore` is deterministic (`round(confidence × 0.4) + round((10 − effort) × 0.3) + status bonus`); AI-supplied scores are ignored. Manual create/update/delete, evidence linking, status transitions and experiment handoff are supported.

### 4.8 Experiment design and management

**Implemented.** Experiments support hypothesis, problem, action, audience, success metric, baseline, target, guardrail metrics, dates, owner, status, opportunity/strategy/diagnostic-finding links, design detail, results, tasks and a learning note. Baselines are accepted only when measured and evidence-backed. Status changes are recorded, and a second experiment handoff for the same opportunity is rejected with 409.

### 4.9 Execution and task management

**Implemented.** Execution tasks can be created manually or converted from a strategy, experiment, workflow finding or workflow improvement. They have owner, status, priority/rationale, dates, estimated/actual effort, acceptance criteria, progress, blocker, completion notes, evidence, version, dependencies and immutable activity history. Circular dependencies and self-dependencies are rejected; incomplete dependencies block progress; concurrent updates use version checks (409).

### 4.10 Measurement and outcome review

**Implemented.** Metrics have category, unit, direction, definition, frequency, target, measured baseline and links to a growth objective, experiment or workflow improvement. Observations are append-only with reporting periods, explicit actual/estimate values, duplicate prevention and auditable corrections. Experiment outcomes are deterministic: target met → success; target missed and worse than baseline → failure; otherwise inconclusive. No statistical significance is claimed.

### 4.11 Analytics and performance visibility

**Implemented.** `/analytics` provides date-range and metric selection, a dependency-free SVG trend chart, metric management and observation entry, experiment outcome tables, strategy and execution analytics, workflow-improvement comparisons, missing-data reporting and evidence-backed insights. Execution progress is always separated from business impact.

### 4.12 Integrations and configuration

**Partial.** The integrations API stores provider records with status and JSON settings. The UI presents a manual catalog (Google Analytics, Search Console, HubSpot, Shopify, Stripe, Meta Ads, Google Ads, CRM, other) and none of these providers is connected in this deployment. There is no OAuth flow or live data sync.

### 4.13 Authentication, workspace isolation and administration

**Implemented.** Email/password registration and login, PBKDF2-HMAC-SHA256 password hashing, random bearer tokens stored only as SHA-256 hashes, seven-day sessions by default, logout revocation and auth rate limiting. Tenant isolation is enforced server-side through `get_workspace`. Platform administration is granted through UUID-based `platform_admins` database rows (managed by `backend/scripts/platform_admin.py`); the `/admin` view shows product analytics and the feedback queue.

---

## 5. End-to-end operational workflow

```mermaid
flowchart TD
    A[Company onboarding] --> B[Research run]
    B --> C[Research pages]
    C --> D[Evidence records]
    D --> E[Business intelligence report]
    E --> F[Growth diagnosis]
    F --> G[Opportunities]
    G --> H[Experiments]
    H --> I[Execution tasks]
    I --> J[Metrics and observations]
    J --> K[Experiment outcomes]
    K --> L[Analytics and insights]
    L -. feeds the next decision .-> G
    D --> G
    E --> G
    F --> H
    H --> J
```

Users move through the loop in the app shell: **Business Intelligence** starts and reviews research; **Growth Diagnosis** runs the diagnostic frameworks; **Opportunities** manages the prioritised backlog and hands one experiment to an opportunity; **Experiments** designs, runs and records results; **Execution** turns sources into tasks and tracks dependencies; **Analytics** records metrics and reviews outcomes.

Record relationships in one line: a workspace owns companies; a company owns research runs, evidence, reports, diagnostics, opportunities, experiments, execution tasks, metrics and workflow audits; a research run owns pages and produces evidence; a report cites evidence; a diagnostic finding links to opportunities; an opportunity links to experiments; an experiment links to results, tasks, learnings, metrics and outcomes; a metric owns observations.

---

## 6. Architecture

```mermaid
flowchart TB
    subgraph EXPERIENCE["PRODUCT EXPERIENCE"]
        UI["Next.js workspace<br/>Research · BI · Diagnosis<br/>Opportunities · Experiments<br/>Execution · Analytics"]
        API_CLIENT["Typed API client<br/>frontend/lib/api.ts"]
        UI --> API_CLIENT
    end

    subgraph PLATFORM["GROWTHOS BACKEND · FASTAPI"]
        ROUTER["API layer<br/>Authentication · Validation<br/>Workspace isolation"]
        ORCHESTRATOR["Research orchestrator<br/>Shared discovery and page pool<br/>Budgets · Deduplication · Agent status"]
        subgraph AGENTS["FIVE SPECIALISED RESEARCH AGENTS"]
            WEBSITE["Website agent<br/>Company-owned pages"]
            NEWS["News agent<br/>Press and announcements"]
            MARKET["Market agent<br/>Industry and customer context"]
            COMPETITORS["Competitor agent<br/>Alternatives and comparisons"]
            VOICE["Customer voice agent<br/>Testimonials and public reviews"]
        end
        EVIDENCE["Evidence and intelligence layer<br/>Source attribution · Reliability metadata<br/>Citation checks · Grounding · Withholding"]
        GROWTH["Growth decision engine<br/>Diagnosis → Prioritisation<br/>Experiment design → Execution"]
        MEASURE["Measurement and learning<br/>Metrics · Outcomes · Analytics"]
        AI["AI provider registry<br/>Structured generation · Fallbacks<br/>Retries · Circuit breakers"]

        ROUTER --> ORCHESTRATOR
        ORCHESTRATOR --> WEBSITE
        ORCHESTRATOR --> NEWS
        ORCHESTRATOR --> MARKET
        ORCHESTRATOR --> COMPETITORS
        ORCHESTRATOR --> VOICE
        WEBSITE --> EVIDENCE
        NEWS --> EVIDENCE
        MARKET --> EVIDENCE
        COMPETITORS --> EVIDENCE
        VOICE --> EVIDENCE
        EVIDENCE --> GROWTH
        GROWTH --> MEASURE
        AI -. supports analysis .-> EVIDENCE
        AI -. supports generation .-> GROWTH
    end

    subgraph DATA["PERSISTENCE"]
        DB[("PostgreSQL<br/>Supabase")]
    end

    subgraph SOURCES["EXTERNAL INPUTS"]
        WEB["Company websites<br/>Sitemaps and public pages"]
        DISCOVERY["Public discovery<br/>Google News · Bing News<br/>Wikipedia"]
        PROVIDERS["AI providers<br/>Gemini → Groq → Cloudflare"]
    end

    API_CLIENT -->|"HTTPS · JSON /api/v1"| ROUTER
    ORCHESTRATOR --> WEB
    ORCHESTRATOR --> DISCOVERY
    AI --> PROVIDERS
    ROUTER <--> DB
    ORCHESTRATOR <--> DB
    EVIDENCE <--> DB
    GROWTH <--> DB
    MEASURE <--> DB
```



**Frontend responsibilities.** The Next.js App Router application renders the workspace shell, pages and forms. All data access goes through `frontend/lib/api.ts` (`growthosApi`); UI components do not contain business logic. Server Components handle layout and initial rendering; client components handle interactive workflows. Types in `frontend/types/index.ts` mirror the API's camelCase JSON.

**Backend responsibilities.** FastAPI exposes `/api/v1`. Routers validate requests with Pydantic, call services or repositories, and return camelCase schemas. Repositories are tenant-scoped through the workspace dependency. Long-running research runs execute in background threads inside the backend process.

**Database ownership.** SQLAlchemy models own persistence; Alembic owns the schema in production (`alembic upgrade head` runs before Uvicorn on Render). In development only, `Base.metadata.create_all` runs at startup for convenience.

**Workspace isolation.** `get_current_session` resolves a hashed bearer token to a live session; `get_current_user` loads the active user; `get_workspace` returns the user's workspace. Company-scoped routes call `require_company(db, company_id, workspace.id)` before reading or writing, so a guessed company ID from another workspace returns 404 rather than data.

**Background execution.** Research is a background thread with a database-backed lease (`worker_id`, `lease_expires_at`), heartbeat and ownership checks. It is not a durable queue: a process exit interrupts the run, and startup recovery marks interrupted runs failed so the UI can offer a retry.

**Error handling and recovery.** Domain exceptions map to structured 4xx responses; unexpected errors return a generic 500 with a request ID while the exception is logged server-side. AI failures are classified (quota, rate limit, timeout, auth, transient, invalid output) and may open a temporary circuit breaker. Research failures are recorded per page and per agent instead of aborting the run.

**External provider boundaries.** The backend is the only component that holds database and AI credentials. The browser receives the public API URL and a bearer token. Research fetches are SSRF-validated and robots.txt-respecting; redirects are validated hop by hop.

**Avoiding unsupported claims.** Deterministic evidence collection is separate from AI analysis. AI output passes schema validation, citation validation, claim-level checks and a numeric/absolute grounding gate. Unsupported content is withheld, dropped or rejected; it is never persisted as a successful section or finding.

---

## 7. Research and AI architecture

### 7.1 Creating and orchestrating a run

`POST /companies/{id}/research` validates the source URL, checks duplicate active runs, enforces rolling limits and creates a `research_runs` row with a persisted config. A background thread takes a lease and executes `app/research/jobs.py`. Progress, agent states and page counts are checkpointed so the run detail endpoint can show live status. Runs can be resumed after a pause or interruption.

### 7.2 Agents and the shared pool

`app/research/agents.py` defines five agents over one `_Pool`:

- The **website** agent crawls the company's own site.
- The other agents derive candidate links from scanned pages (path hints such as `/news`, `/compare`, `/reviews`, `/customers`) and from discovery providers.
- Every candidate goes through the same robots.txt policy, SSRF validation, URL normalization and page/time budget.
- `MAX_EXTERNAL_PER_AGENT = 4`, `DEFAULT_MAX_PAGES = 40`, `DEFAULT_TIME_BUDGET = 90s` bound the work.
- Pages are stored once per URL; an agent may now adopt an already-scanned page for its own dimension without a second fetch.

### 7.3 Discovery providers

`app/research/discovery.py` combines:

| Provider | Purpose | Notes |
| --- | --- | --- |
| company sitemap | Company-owned pages. | Primary source. |
| Google News RSS | News, market, competitor and voice queries. | Item links are redirector URLs on `news.google.com`. |
| Bing News RSS | Same query families. | Item links carry the publisher URL as a query parameter. |
| Wikipedia opensearch | Supplementary context. | Never treated as a primary company source. |

Relevance is a hint (`high`, `medium`, `low`, `unknown`) based on title/company match, with a company-context identity filter that downgrades namesakes (for example mountaineering content for an AI website company). The filter is heuristic, not semantic proof.

**Known external limitation:** Google News no longer exposes the publisher through an HTTP redirect. `resolve_hit` follows redirects with `resolve_url`; the final URL remains on `news.google.com` (a JavaScript shell), so the hit is marked `resolution_error="The redirector did not expose a publisher URL."` Bing, the company site, and Wikipedia remain usable. Direct review sites (G2, Trustpilot) commonly return 403 to non-browser clients, and Reddit blocks unauthenticated automated access.

### 7.4 Fetching and extraction

Fetches are SSRF-safe (public hosts only), robots.txt is fetched once per site with RFC 9309 semantics, main/article content is preferred, and thin pages, auth/cart paths and unsupported content types are skipped. PDFs are extracted with `pypdf`, and image analysis is optional and capability-gated. Each page records `scanned` or `failed` with a user-safe reason.

### 7.5 Evidence

Evidence rows are created from scanned pages with enough text (or image analyses), preserving source URL, title, excerpt, statement, observation date and reliability metadata. Evidence references that do not resolve for the company are flagged and filtered before AI use.

### 7.6 Grounding and withholding

- `generate_structured` validates AI output against the Pydantic schema.
- `validate_draft` checks citations and drops findings that cite unknown evidence; it rejects only when nothing survives.
- `validate_citations` checks role contradictions, registered-office-as-HQ claims, pricing components, funding dates, uncited entities and lexical support. Contradictory findings are dropped individually; unattributed errors reject the draft.
- `_sanitize_unsupported` detects unsupported numeric/absolute claims. Offending sections become a withheld notice, offending findings are dropped, the summary can be withheld, and a sanitized fingerprint audit is stored. The report is persisted as partial if any grounded content remains.

### 7.7 Types of knowledge (do not conflate these)

| Type | What it is | Where it lives |
| --- | --- | --- |
| **Collected evidence** | Text actually fetched from a public source, with provenance. | `evidence`, `research_pages`. |
| **AI-generated analysis** | Structured summaries and findings produced by an LLM from supplied evidence. | `intelligence_reports`, `intelligence_findings`, report sections. |
| **Inferred hypothesis** | A reasoned guess explicitly labelled as such (for example a diagnostic finding with no evidence IDs, or a competitor opportunity). | `diagnostic_findings` with hypothesis basis, `opportunities`. |
| **Verified business metric** | A number the user or an import actually recorded, with a definition and period. | `metrics`, `metric_observations`, `experiment_results`. |

### 7.8 Failures and unavailable AI

When no provider is configured, AI endpoints return a clear 503 and deterministic features continue to work. In production Gemini is configured (with Groq and Cloudflare as fallback entries), but availability is never guaranteed. Provider failures are retried with bounded backoff, may fall back to the next eligible provider, and open a temporary circuit after repeated failures. Every AI-backed generation is metered once per logical request against the workspace's rolling 24-hour limit.

---

## 8. Data architecture

PostgreSQL in production, SQLite for local development and the default test suite. All product tables are company- or workspace-scoped; the main tables are:

| Area | Tables | Responsibility |
| --- | --- | --- |
| Identity | `users`, `workspaces`, `auth_sessions`, `platform_admins`, `platform_admin_bootstrap` | Accounts, private workspace, hashed sessions, admin grants. |
| Company | `companies`, `company_profiles`, `company_intelligence_profiles`, `growth_objectives` | Company identity, business context, structured intelligence. |
| Research | `research_runs`, `research_pages`, `evidence` | Runs, fetched pages, cited evidence. |
| Intelligence | `intelligence_reports`, `intelligence_findings` | Run-scoped reports and their findings. |
| Diagnosis | `diagnostic_runs`, `diagnostic_findings` | Framework runs and evidence-linked findings. |
| Opportunities | `opportunities`, `opportunity_evidence` | Prioritised opportunities and linked evidence. |
| Experiments | `experiments`, `experiment_results`, `experiment_tasks`, `experiment_learnings`, `experiment_outcomes` | Design, measurements, tasks, learning, deterministic outcomes. |
| Execution | `execution_tasks`, `execution_task_dependencies`, `execution_task_activities`, `execution_actions` | Work items, dependencies, history, recorded actions. |
| Measurement | `metrics`, `metric_observations` | Metric definitions and append-only time series. |
| Strategy | `growth_strategies`, `strategy_versions` | Generated strategies and version snapshots. |
| Workflow audit | `workflow_audits`, `workflows`, `workflow_steps`, `workflow_findings`, `workflow_improvements` | Operating-area maps, findings and improvements. |
| Operations | `integrations`, `activity_log`, `usage_records`, `product_events`, `feedback` | Provider records, audit trail, limits, first-party analytics, feedback. |

```mermaid
flowchart TB
    WORKSPACE["WORKSPACE<br/>Users · Sessions · Admin grants"]
    COMPANY["COMPANY<br/>Profile · Objectives · Business context"]

    subgraph INTELLIGENCE["1 · RESEARCH AND UNDERSTANDING"]
        RUN["Research run"]
        PAGES["Scanned pages"]
        EVIDENCE["Evidence<br/>URL · Excerpt · Source type<br/>Reliability · Provenance"]
        REPORT["Intelligence report<br/>Findings and citations"]
        DIAGNOSIS["Diagnostic run<br/>Evidence-linked findings"]
        RUN --> PAGES --> EVIDENCE
        EVIDENCE --> REPORT
        EVIDENCE --> DIAGNOSIS
    end

    subgraph DECISIONS["2 · DECISIONS AND EXPERIMENTS"]
        OPPORTUNITY["Prioritised opportunities<br/>Evidence links · Score · Status"]
        EXPERIMENT["Experiments<br/>Hypothesis · Baseline · Target"]
        LEARNING["Results and learnings<br/>Outcome classification"]
        OPPORTUNITY --> EXPERIMENT --> LEARNING
    end

    subgraph EXECUTION["3 · EXECUTION AND MEASUREMENT"]
        TASKS["Execution tasks<br/>Dependencies · Activity history"]
        METRICS["Metric definitions"]
        OBSERVATIONS["Metric observations<br/>Actuals · Periods"]
        OUTCOMES["Experiment outcomes<br/>Success · Failure · Inconclusive"]
        TASKS --> METRICS
        METRICS --> OBSERVATIONS
        OBSERVATIONS --> OUTCOMES
        LEARNING --> OUTCOMES
    end

    WORKSPACE --> COMPANY
    COMPANY --> RUN
    COMPANY --> OPPORTUNITY
    COMPANY --> EXPERIMENT
    COMPANY --> TASKS
    COMPANY --> METRICS
    REPORT --> DIAGNOSIS
    REPORT --> OPPORTUNITY
    DIAGNOSIS --> OPPORTUNITY
    EVIDENCE -. cited by .-> OPPORTUNITY
    EXPERIMENT --> TASKS
    OUTCOMES -. informs next decision .-> OPPORTUNITY
```

*Conceptual domain model: this view shows the main records and how the growth loop connects. It intentionally omits implementation-level tables such as join tables, audit records, usage metering and individual activity tables; those remain listed above and defined in the SQLAlchemy models.*



Foreign keys and indexes are declared in `backend/app/models/*.py` and applied by the 20 Alembic revisions in `backend/alembic/versions/` (head: `20261216_platform_admins`).

---

## 9. Technology stack

| Layer | Technology | Verified detail |
| --- | --- | --- |
| Frontend | Next.js App Router, React, TypeScript | `next 16.4.6`, `react 19.3.0`, `typescript ^5`, strict TS with `@/*` alias. |
| Styling | Tailwind CSS v4 | `tailwindcss 4.3.3`, `@tailwindcss/turbopack 4.3.3`, theme tokens in `globals.css`. |
| Forms and validation | React Hook Form, Zod | `react-hook-form ^7`, `zod ^4.6.7`, `@hookform/resolvers ^7.0.8`. |
| Icons | lucide-react | `^0`. |
| Backend | FastAPI, Uvicorn | `fastapi >=0.115`, `uvicorn[standard] >=0.30`. |
| ORM and migrations | SQLAlchemy 2, Alembic | `SQLAlchemy >=2.0,<3`, `alembic >=1.13`. |
| Database | PostgreSQL (Supabase in production), SQLite for dev/tests | `psycopg[binary] >=3.1`; `docker-compose.yml` uses `postgres:16-alpine`. |
| Authentication | First-party bearer sessions | PBKDF2-HMAC-SHA256 passwords; SHA-256 token hashes; `auth_sessions`. |
| AI providers | Provider-independent chain | Gemini, Groq, Cloudflare in the production pool; OpenAI, Anthropic, NVIDIA, Cohere, SambaNova adapters exist with environment-based eligibility. |
| Research/discovery | httpx, BeautifulSoup, pypdf, Pillow | Google News RSS, Bing News RSS, Wikipedia opensearch, sitemap parsing. |
| Hosting | Vercel (frontend), Render (backend), Supabase (database) | Free tiers; see [Deployment](#12-deployment-architecture). |
| Testing | pytest, Playwright | Backend pytest suite; committed Playwright suite in `frontend/tests/e2e/`. |

Python is not pinned by `requirements.txt`; the project targets Python 3.11+ and the Node engines requirement is `>= 20.9`.

---

## 10. Integrations

### 10.1 Working integrations

| Integration | What it does | Where implemented | Active? | Configuration | If missing |
| --- | --- | --- | --- | --- | --- |
| Gemini | Primary AI generation. | `backend/app/ai/client.py`, `service.py`, `registry.py` | Yes in production. | `GEMINI_API_KEY` (or `AI_API_KEY` with `AI_PROVIDER=gemini`), optional `GEMINI_MODEL`. | Provider is skipped; the chain falls through or returns 503. |
| Groq | AI fallback. | Same. | Configured as fallback entry; active only with a key. | `GROQ_API_KEY`, optional `GROQ_MODEL`. | Skipped. |
| Cloudflare Workers AI | AI fallback. | Same. | Configured as fallback entry; active only with a token and account ID. | `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, optional `CLOUDFLARE_MODEL`. | Skipped. |
| Company website/sitemap | Primary research source. | `backend/app/research/crawler.py`, `sitemap.py` | Yes. | None. | Research records the failure per page. |
| Google News RSS | External news/voice discovery. | `backend/app/research/discovery.py` | Yes, but publisher redirects are unresolved. | None. | Hits are marked unresolvable and excluded. |
| Bing News RSS | External news/voice discovery with direct publisher URLs. | Same. | Yes. | None. | Empty or failed provider is recorded. |
| Wikipedia API | Supplementary context. | Same. | Yes. | None. | Skipped. |

### 10.2 Manual or planned integrations

The `/integrations` page records a provider, status and JSON settings for Google Analytics, Google Search Console, HubSpot, Shopify, Stripe, Meta Ads, Google Ads, CRM (Salesforce/HubSpot) and "other". **No OAuth connection or live sync exists**; the UI states that none of these providers is connected in this deployment. Execution actions are manual records too: GrowthOS does not post, spend, email or change external systems.

Free-tier limits: AI providers have their own quotas and rate windows; Google News, Bing News and Wikipedia are free public endpoints with no SLA and can rate-limit or block automated clients.

---

## 11. API architecture

Base path: `/api/v1`. All product routes require `Authorization: Bearer <token>` unless noted. Representative groups:

| Group | Representative endpoints | Responsibility |
| --- | --- | --- |
| Health | `GET /health`, `GET /health/ready` | Liveness, DB readiness, deployed commit, applied migration. |
| Auth | `POST /auth/register`, `POST /auth/login`, `GET /auth/me`, `POST /auth/logout` | Account and session lifecycle. |
| AI status | `GET /ai/status` | Configured providers, model, capabilities, health. |
| Companies | `GET/POST /companies`, `GET/PUT/DELETE /companies/{id}`, `GET /companies/{id}/stats` | Company CRUD and counts. |
| Profiles and objectives | `/companies/{id}/profile`, `/companies/{id}/growth-objectives` | Business context and goals. |
| Research | `POST /companies/{id}/research`, `GET .../research/runs`, `GET .../runs/{run_id}`, `GET .../runs/{run_id}/pages`, `POST .../runs/{run_id}/resume`, `POST .../pages/{page_id}/retry` | Start, inspect, resume and retry research. |
| Evidence | `GET /companies/{id}/evidence`, `GET .../evidence/{evidence_id}` | Cited source records. |
| Intelligence | `GET /companies/{id}/intelligence`, `POST .../intelligence/generate`, `GET .../reports` | Structured understanding and reports. |
| Diagnostics | `POST /companies/{id}/diagnostics/generate`, `GET .../diagnostic-runs`, `GET .../diagnostic-runs/{run_id}/findings`, `GET .../diagnostic-findings` | Diagnosis runs and findings. |
| Opportunities | `/companies/{id}/opportunities` CRUD, `POST .../opportunities/generate`, `PUT .../{id}/status`, `POST .../{id}/experiments`, `POST .../{id}/evidence` | Prioritisation and handoff. |
| Experiments | `/companies/{id}/experiments` CRUD, `POST .../{id}/status`, `/experiments/{id}/results`, `/experiments/{id}/tasks`, `/experiments/{id}/learnings` | Experiment lifecycle. |
| Strategies | `/companies/{id}/strategies` CRUD, `POST .../strategies/generate`, `GET .../{id}/versions` | Strategy generation and versioning. |
| Workflow audits | `POST/GET /companies/{id}/workflow-audits`, `GET .../{audit_id}` and nested workflows/findings/improvements | Operating-model audit. |
| Execution | `/companies/{id}/execution-tasks`, `POST .../execution-tasks/from-source`, status/progress/complete/dependencies, `/execution-actions` | Work management. |
| Metrics and analytics | `/companies/{id}/metrics`, `/metrics/{id}/observations`, `/analytics/dashboard`, `/analytics/experiments`, `/analytics/insights`, `/analytics/workflow-improvements` | Measurement and review. |
| Product analytics and feedback | `POST /product-events`, `POST/GET /feedback`, `GET /admin/analytics`, `GET /admin/feedback`, `PATCH /admin/feedback/{id}/status` | First-party events, feedback, admin views. |
| Activity | `GET /companies/{id}/activity` | Company audit trail. |

API docs (`/docs`, `/openapi.json`) are disabled in production by default.

---

## 12. Deployment architecture

```mermaid
flowchart TB
    U[User browser] -->|HTTPS| V[Vercel Hobby: Next.js frontend]
    V -->|NEXT_PUBLIC_API_BASE_URL| R[Render Free: FastAPI backend]
    R -->|psycopg with sslmode| S[(Supabase Free PostgreSQL)]
    R -->|optional AI calls| G[Gemini / Groq / Cloudflare]
    R -->|research fetches| W[Public websites and RSS feeds]
    GH[GitHub master] -->|auto deploy| R
    GH -->|auto deploy| V
```

| Component | Service | Notes |
| --- | --- | --- |
| Frontend | Vercel Hobby | `frontend/`, Next.js. Pushes to `master` produced READY deployments at the same commit in this deployment; `vercel.json` holds the project configuration. |
| Backend | Render Free web service | `render.yaml`, root `backend/`, start command `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`. Auto-deploys from `master`. |
| Database | Supabase Free PostgreSQL | Pooled connection string in `DATABASE_URL` with `sslmode=require`. |

### Environment variables

| Variable | Where | Required | Purpose |
| --- | --- | --- | --- |
| `DATABASE_URL` | Backend | Yes | SQLAlchemy URL (`postgresql+psycopg://...` in production). |
| `CORS_ORIGINS` | Backend | Yes in production | Exact HTTPS frontend origin(s), comma-separated. |
| `ENVIRONMENT` | Backend | Recommended | `production` enables HTTPS CORS checks, hides docs and skips `create_all`. |
| `LOG_LEVEL` | Backend | No | Default `INFO`. |
| `SESSION_TTL_HOURS` | Backend | No | Default 168 (7 days), allowed 1–720. |
| `ALLOW_REGISTRATION` | Backend | No | Default `true`; `false` closes signups. |
| `ENABLE_API_DOCS` | Backend | No | Default `false` in production. |
| `RESEARCH_RUNS_PER_WORKSPACE_PER_DAY`, `RESEARCH_RUNS_PER_USER_PER_DAY`, `AI_REQUESTS_PER_WORKSPACE_PER_DAY`, `MAX_CONCURRENT_RESEARCH` | Backend | No | Rolling 24-hour limits. |
| `<PROVIDER>_API_KEY`, `<PROVIDER>_MODEL`, `AI_PROVIDER`, `AI_FALLBACK_ORDER`, `AI_DISABLED_PROVIDERS` | Backend | No | AI provider chain. |
| `NEXT_PUBLIC_API_BASE_URL` | Frontend | Yes | Backend origin (no `/api/v1` suffix), e.g. `https://growthos-api-l2v8.onrender.com`. |

Never commit `.env` files, tokens, connection strings or provider keys. `.env.example` files contain names and placeholders only.

### Health checks and readiness

- `GET /api/v1/health` → `{"status":"ok","commit":"<git commit>"}`.
- `GET /api/v1/health/ready` → `{"status":"ready","migration":"<alembic revision>","commit":"<git commit>"}` when the database and migrated schema are usable.

### Migrations

Alembic is the production source of truth. Apply with `alembic upgrade head` from `backend/`. The Render start command does this on every deploy. Migrations are forward-only and guarded for databases repaired by hand.

### Free-tier constraints

- **Render** sleeps after 15 minutes idle (about a minute to wake), has an ephemeral filesystem and 750 instance-hours/month.
- **Supabase** free projects are 500 MB and can be paused after inactivity.
- **Vercel Hobby** is non-commercial, with transfer and deployment limits.
- **AI providers** impose their own quotas and rate windows; fallback and honest 503s are part of the design, not a guarantee.

---

## 13. Local development

### Prerequisites

- Node.js **>= 20.9** (the Next.js engines requirement).
- Python **3.11+**.
- PostgreSQL 16+ (or SQLite for development and tests).
- Chromium for Playwright (`npm run e2e:install`).

### Clone

```bash
git clone https://github.com/jaideeprajdutta/growthos.git
cd growthos
```

### Backend

```powershell
cd backend
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt
Copy-Item .env.example .env   # then set DATABASE_URL
```

On macOS/Linux use `.venv/bin/pip`.

### Frontend

```powershell
cd frontend
npm install
Copy-Item .env.example .env.local   # NEXT_PUBLIC_API_BASE_URL=http://localhost:8300
```

### Database

```powershell
# From the repository root (PostgreSQL 16 via Docker)
docker compose up db

cd backend
.venv/Scripts/alembic upgrade head
```

SQLite also works for local development: set `DATABASE_URL=sqlite:///growthos_dev.db`.

### Run

```powershell
# Terminal 1 - backend on :8300
cd backend
.venv/Scripts/uvicorn app.main:app --reload --host 127.0.0.1 --port 8300

# Terminal 2 - frontend on :3000
cd frontend
npm run dev
```

Open <http://localhost:3000>, register an account, and create a company from `/companies/onboarding`.

### Tests

```powershell
cd backend
.venv/Scripts/python.exe -m pytest tests/ -q

cd ../frontend
npm run typecheck
npx eslint app components lib hooks types
npm run e2e        # isolated backend/e2e.db on ports 8301/3101
```

---

## 14. Testing and quality

| Layer | Tooling | What it covers |
| --- | --- | --- |
| Backend unit and API | pytest + FastAPI TestClient | Auth, workspace isolation, companies, research, evidence, intelligence, diagnostics, opportunities, strategies, workflow audits, execution, metrics, analytics, AI grounding/fallback, limits, migrations. |
| PostgreSQL integration | pytest (`TEST_POSTGRES_URL`) | Database-specific behavior when a disposable PostgreSQL database is provided. |
| Frontend static checks | `tsc --noEmit`, ESLint, `next build` | Types, lint and production build. |
| Browser workflows | Playwright (`frontend/tests/e2e/`) | Auth, shell, onboarding, research panel, diagnosis, opportunities, strategies, workflow audit, execution tasks, analytics, feedback, admin, cross-company isolation, mobile layout, reliability, backend-unavailable handling. |

Last verified in this repository at commit `07a1ada` (2026-12-12): the SQLite backend suite reported **641 passed, 11 skipped** (the skips are PostgreSQL-only tests). Test counts change as the suite evolves; run the commands above for the current result. Playwright runs against an isolated `backend/e2e.db` and dedicated ports, never production data.

---

## 15. Reliability, security and limitations

### Security

- Passwords use PBKDF2-HMAC-SHA256 with a random salt; session tokens are random and stored only as SHA-256 hashes; logout revokes immediately.
- Every company-scoped route resolves the authenticated user's workspace and calls `require_company` before data access.
- Production CORS requires explicit HTTPS origins; `*` is rejected. Security headers include `nosniff`, `DENY` framing, referrer policy, permissions policy, `no-store` for API data and HSTS in production.
- Research fetches are SSRF-validated (public hosts only), redirects are validated hop by hop, and robots.txt is respected. The crawler does not bypass access restrictions.
- Platform admin access requires an active UUID grant in `platform_admins`; the last administrator cannot be revoked.
- Product event metadata is allowlisted to IDs and workflow states; emails, form contents, URLs and credentials are rejected.

### Reliability and recovery

- Research runs use a database lease, heartbeat and ownership checks; interrupted runs are recovered as failed at startup and can be resumed or retried.
- Duplicate active runs are rejected; limits are enforced through database-backed rolling windows.
- AI failures are classified, retried with bounded backoff, may fall back to another provider, and open temporary circuit breakers.
- Reports are persisted as partial when only some content is unsupported; the audit is attached to the report.
- One failed external provider or page never discards the rest of a run.

### Known limitations

- **Independent customer voice is hard to obtain.** Google News publisher redirects cannot be resolved by HTTP alone; G2/Trustpilot often return 403; Reddit blocks unauthenticated automation. Customer Voice may therefore collect only company-published customer stories, explicitly labelled `selfPublished: true` and `sourceClass: company`.
- **Namesake filtering is heuristic.** A same-name company on a review site could still pass the title-based filter.
- **Report generation can fail as a whole.** The failure reason and sanitized claim scopes are exposed in the API; the full exception message stays in server logs.
- **Research jobs are in-process**, not a durable queue. A redeploy interrupts running research.
- **Integrations are manual records.** No OAuth or live sync; no outbound execution, spend or email.
- **Analytics is only as good as recorded data.** No external analytics provider is connected; missing periods stay missing; experiment classification is a deterministic target check, not a statistical test.
- **Strategy and workflow-audit outputs are AI-assisted analyses**, grounded where possible but still subject to model error; their scores are deterministic, not their prose.
- **Free-tier availability is not guaranteed.** Render cold starts, Supabase pauses and provider quotas can interrupt service.
- **No email verification, password reset, OAuth or MFA** is implemented.
- **No custom domain** on the free Vercel tier.
- **Charts are minimal**: a dependency-free SVG trend chart; other analytics are tables.

### Not implemented

Live third-party integrations, durable research workers, autonomous execution, statistical experiment analysis, external analytics connectors, team invitations/multi-user workspaces beyond the owner, billing, email flows and enterprise identity.

---

## 16. Product validation and roadmap

**Sherpa real-company validation (workflow validation, not a customer claim).** Sherpa (`https://www.withsherpa.ai/`) was used as a real-company workspace to exercise the product end to end. Research produced evidence and a partial intelligence report; the diagnosis produced evidence-linked findings; the opportunity engine produced one evidence-backed opportunity; and the workflow successfully connected opportunities → experiments → metrics → execution tasks. No actual business growth, revenue impact or experiment outcome has been demonstrated yet, and Sherpa is not claimed as a customer. Independent customer-review evidence for Sherpa was not available through free public sources.

**Current capabilities:** the full research-to-analytics loop described above, AI-assisted generation with grounding, first-party product analytics, feedback and admin operations.

**Roadmap candidates (not implemented):** durable research worker queue, resolvable Google News decoding or alternative review sources, richer live integrations, statistical experiment analysis, external analytics import, multi-user workspaces and team permissions, email verification/password reset, and deeper workflow automation with explicit human approval.

---

## 17. Project structure

```text
growthos/
├── backend/
│   ├── app/
│   │   ├── main.py                 # FastAPI entry point, middleware, error handlers
│   │   ├── api/v1/                 # Versioned route modules (auth, companies, research, ...)
│   │   ├── ai/                    # Provider abstraction, registry/fallback, grounding, structured output
│   │   ├── analytics/             # Dashboard, experiment outcomes, insights
│   │   ├── core/                  # Settings, security primitives, exceptions
│   │   ├── db/                    # SQLAlchemy engine and session factory
│   │   ├── diagnostics/           # Diagnostic frameworks and run generation
│   │   ├── intelligence/          # Business-intelligence report generation
│   │   ├── models/                # SQLAlchemy ORM models
│   │   ├── opportunities/         # Opportunity generation and deterministic scoring
│   │   ├── repositories/          # Tenant-scoped data access
│   │   ├── research/              # Crawler, robots, sitemap, discovery, agents, reports, jobs
│   │   ├── schemas/               # Pydantic request/response contracts
│   │   ├── services/              # Auth, company, analytics, limits, stats
│   │   ├── strategies/            # Strategy generation, calibration, scoring
│   │   └── workflows/             # Workflow-audit mapping, calibration, scoring
│   ├── alembic/                   # 20 forward-only migrations
│   ├── scripts/                   # platform_admin.py operator CLI
│   ├── tests/                     # pytest suite incl. PostgreSQL integration
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── app/                       # App Router pages (17 routes)
│   ├── components/                # layout, shared, ui, analytics, auth, execution, growth, feedback
│   ├── hooks/                     # useApi, useActiveCompany, useMediaQuery, usePresence
│   ├── lib/                       # api.ts client, analytics, auth-token, validation, utils
│   ├── tests/e2e/                 # Playwright suite and seed helpers
│   ├── types/index.ts             # API-mirrored TypeScript types
│   ├── package.json
│   └── .env.example
├── docs/                          # Architecture, API, database, deployment, stages, design
├── docker-compose.yml             # Local PostgreSQL
├── render.yaml                    # Render backend blueprint
├── vercel.json                    # Vercel project configuration
├── AGENTS.md                      # Agent-facing repository guidance
└── README.md
```

---

## 18. License and contribution

**License:** no `LICENSE` file is present in this repository. Absent an explicit license, the code is not open source and all rights are reserved by the author; do not copy, redistribute or reuse it without permission. If a license is added later, it will be the authoritative statement.

**Contribution:** this is a private product repository. There is no published contribution process, code of conduct or CLA. If you have repository access, keep changes scoped, run the backend suite plus frontend typecheck/lint/build/E2E before proposing them, never commit secrets or `.env` files, and preserve the honest-data and grounding constraints described above. Open an issue or discuss with the repository owner before larger changes.
