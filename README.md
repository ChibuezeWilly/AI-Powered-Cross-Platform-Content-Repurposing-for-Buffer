# Content Radar

## **1. Project introduction**

Content Radar helps people turn timely, verifiable research into useful social content. A user creates a brand profile, researches topics relevant to that brand, reviews source-backed content opportunities, and then edits or repurposes drafts for platforms connected through Buffer.

It is for founders, creators, and small marketing teams who want a clearer path from research to a post they can review and schedule.

Reddit was planned as a research source, but its integration is paused because of Reddit's access and API restrictions. Reddit content is not currently collected by this project.

## **2. Video demonstration**

A 1-2 minute screen recording showing the product working will be added here:

[Add the demo recording link here](<PASTE-VIDEO-URL-HERE>)

## **3. Screenshots**

The gallery follows the product from account setup through brand configuration, research, Buffer setup, and content repurposing.

### Account and workspace

Sign in to return to a workspace, or create an account to start configuring a brand and researching content.

![Login screen for returning Content Radar users](<docs/screenshots/Screenshot 2026-12-04 130002.png>)

![Registration screen for creating a Content Radar account](<docs/screenshots/Screenshot 2026-12-04 130040.png>)

The workspace is the starting point after sign-in. It organizes brands and shows recent research activity.

![Workspace overview showing brand setup and recent research](<docs/screenshots/Screenshot 2026-12-04 130104.png>)

### Brand profile

The brand profile captures the information used to tailor research and content: business and product details, audience needs, and the problems the brand helps solve.

![Brand profile form for describing the business, product, and audience](<docs/screenshots/Screenshot 2026-12-04 130127.png>)

The profile also records audience questions and content pillars, giving research and draft generation themes to follow.

![Brand profile fields for audience questions and content pillars](<docs/screenshots/Screenshot 2026-12-04 130137.png>)

Users can choose preferred platforms and tones, and provide voice and topic guidance for the brand.

![Brand preferences for platforms, tones, and writing voice](<docs/screenshots/Screenshot 2026-12-04 130303.png>)

The remaining profile settings include posting cadence and RSS feeds that can be included as research sources.

![Brand settings for cadence and RSS research feeds](<docs/screenshots/Screenshot 2026-12-04 130401.png>)

### Research and ideas

Start a research run for a selected brand and follow its progress as the system gathers and evaluates relevant material.

![Research page for starting and tracking a brand research run](<docs/screenshots/Screenshot 2026-12-04 130732.png>)

Qualified findings become ideas and draft posts that can be reviewed before approval.

![Post Ideas and Drafts page for reviewing research-backed content](<docs/screenshots/Screenshot 2026-12-04 130752.png>)

### Buffer and repurposing

The repurpose workflow lets users choose an approved idea, a Buffer post, or manual text as a source. The writing voice panel describes learned style and accepts writing samples to improve platform drafts.

![Repurpose Content screen with source choices and the Writing Voice Profile](<docs/screenshots/Screenshot 2026-12-04 130850.png>)

Connect Buffer and choose whether approved content should be saved as a draft or added to the queue.

![Buffer connection and approved content submission controls](<docs/screenshots/Screenshot 2026-12-04 130916.png>)

After choosing a source and destination platforms, users can analyze the content, create editable versions, and review the writing voice used to guide them.

![Repurpose workflow showing source selection and voice guidance](<docs/screenshots/Screenshot 2026-12-04 131602.png>)

## **4. Key capabilities**

- **Brand profiles:** define the audience, product, content pillars, voice, preferred platforms, and research window. Create one manually, paste a structured brand brief for AI-assisted field mapping, or provide a public website for AI to review and suggest profile details. Imported values remain editable and require user review before saving.
- **Evidence-based research:** search configured web sources, inspect retrieved sources, and track research progress and provider limitations.
- **Readable ideas and drafts:** review numbered writing angles, ready-to-post copy, and source links before approving or deleting an idea.
- **Platform-specific repurposing:** analyze an approved draft, Buffer post, or pasted text, then create and edit versions for connected platforms.
- **Buffer workflow:** approve, save as a Buffer draft, or queue content through Buffer. The app leaves the final scheduling action under user control.

## **5. How it works**

```mermaid
flowchart LR
    A[Create a brand profile] --> B[Choose a brand and start research]
    B --> C[Search sources and review evidence]
    C --> D[Create and edit an idea]
    D --> E[Approve the post]
    E --> F[Repurpose for connected platforms]
    F --> G[Save as a Buffer draft or queue it]
```

## **6. Architecture**

The Next.js frontend calls the FastAPI backend. The backend stores workspaces, profiles, research, ideas, and repurpose sessions in PostgreSQL. Brand profile extraction and other language model tasks run through Groq; search providers are optional integrations. Redis and an ARQ worker can handle research jobs in the background. Buffer is used to read connected channels and save or queue approved content.

```mermaid
flowchart TB
    Browser[Browser]
    Web[Next.js frontend<br/>Vercel]
    API[FastAPI API<br/>Render Docker service]
    DB[(PostgreSQL)]
    Redis[(Redis)]
    Worker[ARQ research worker<br/>optional Render worker]
    Search[Web search providers<br/>Google, Tavily, Exa, DDG, Firecrawl]
    Groq[Groq chat API]
    Buffer[Buffer API]

    Browser --> Web
    Web -->|JSON API and auth token| API
    API --> DB
    API -->|enqueue research| Redis
    Redis --> Worker
    Worker --> DB
    Worker --> Search
    Worker --> Groq
    API --> Search
    API --> Groq
    API --> Buffer
```

## **7. Technology stack**

- **Frontend:** Next.js 15, React 19, TypeScript, Tailwind CSS 4.
- **Backend:** Python, FastAPI, Pydantic, SQLAlchemy, Alembic.
- **Storage and jobs:** PostgreSQL, Redis, ARQ.
- **AI and research:** Groq, LangChain integrations, and optional search-provider APIs.
- **Publishing workflow:** Buffer API.
- **Deployment:** Vercel for the frontend; Docker on Render for the backend.

## **8. Getting started**

### Requirements

- Python 3.11 or newer.
- Node.js 20 or newer and npm.
- PostgreSQL. Redis is optional for local development; inline research can be enabled instead.
- API credentials for Groq, search providers, or Buffer integrations you want to use.

### Configure the backend

Copy `.env.example` to `.env` in the repository root. Generate a random `SECRET_KEY` with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Generate a valid `TOKEN_ENCRYPTION_KEY` with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Set at least:

```dotenv
APP_ENV=development
SECRET_KEY=replace-with-a-long-random-secret
TOKEN_ENCRYPTION_KEY=replace-with-a-valid-encryption-key
DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/buffer_features
REDIS_URL=redis://localhost:6379/0
RESEARCH_INLINE=true
CORS_ORIGINS=http://localhost:3000
PUBLIC_APP_URL=http://localhost:3000
```

Keep `.env` out of source control. Add provider keys in the same file as needed. Groq reads its API key from `HF_TOKEN` and uses `GROQ_CHAT_MODEL`; put your Groq key in `HF_TOKEN`. Extractive heuristics are used if the API fails or returns an invalid result. Research results may be more limited without search-provider credentials.

Start local PostgreSQL and Redis with Docker Compose:

```bash
docker compose up -d postgres redis
```

Install and start the API:

```bash
cd backend
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

In a second terminal, configure and start the frontend:

```bash
cd frontend
npm install
```

Create `frontend/.env.local` with:

```dotenv
NEXT_PUBLIC_API_URL=http://localhost:8000
```

Then run:

```bash
npm run dev
```

Open `http://localhost:3000` and create an account.

### Render backend deployment

Use the repository root as the Docker build context and the root `Dockerfile`. The image applies Alembic migrations at startup and launches Uvicorn on `0.0.0.0:$PORT` (Render supplies `PORT`; the image falls back to `10000`). Set `DATABASE_URL`, `SECRET_KEY`, and `TOKEN_ENCRYPTION_KEY` in the Render service environment. Set `CORS_ORIGINS` to the deployed Vercel origin and `PUBLIC_APP_URL` to the frontend URL. For Buffer OAuth, set `BUFFER_REDIRECT_URI` to `https://<render-service>/api/v1/buffer/oauth/callback` and register that same callback with Buffer.

For background research, provide a Redis URL and run a Render worker from the same Docker image with start command `arq app.worker.WorkerSettings` and working directory `/app`. Without an active ARQ worker, the API falls back to inline research execution.

### Vercel frontend deployment

Import the repository in Vercel and set the project root directory to `frontend`. Set `NEXT_PUBLIC_API_URL` to the public Render backend URL. Ensure the Render `CORS_ORIGINS` value includes the Vercel production origin and any preview origin you intend to use.

## **9. Testing**

Run the backend tests from the `backend` directory:

```bash
pip install -r requirements.txt
pytest
```

The API tests cover account registration and login, research and idea creation, Buffer actions, token expiration, and research recovery. Repurpose tests cover the workflow, retry behavior, workspace isolation, and expired credentials. The tests use the test fixtures in `backend/tests` and do not require live provider credentials.

Check the frontend production build from the `frontend` directory:

```bash
npm install
npm run build
```

Check the backend container from the repository root:

```bash
docker build -t content-radar-backend .
```

## Deeper dive

### Research and evidence

Research runs use a brand's profile to form search queries and filter results by relevance and time window. Retrieved sources are stored with the run and shown separately from each idea's ready-to-post draft. The report does not treat an unsupported inference as a sourced fact. When sources cannot support an opportunity, the app can report that no opportunity qualified instead of filling the report with invented claims.

Search providers are optional and may have different API limits, date coverage, and quality. Configure one or more providers and review the limitations shown on each run. Google search grounding uses the configured Google/Gemini integration; Custom Search Engine credentials are a separate optional configuration.

### Ideas and approvals

Ideas are linked to research opportunities and their sources. Users can edit the post copy, approve or reject ideas, and remove ideas from the app. Approval records the user decision; Buffer submission is a separate action.

### Repurposing

Repurposing separates analysis from writing. The analysis summarizes a chosen source post; generating platform versions creates the editable drafts. Users select platforms available from their Buffer-connected channels, review character limits, edit versions, and approve them individually. Saving or queueing to Buffer is an explicit final step.

### Background work

Research can be queued through ARQ and Redis when a worker is available. Local and simpler deployments can use inline execution. Inline execution reduces setup but shares compute resources with API requests, so a worker is preferable for longer or concurrent research runs.

## Design decisions and trade-offs

- **Evidence before volume:** opportunities must meet relevance and evidence checks. This can produce fewer ideas, but helps avoid unsupported claims.
- **Provider flexibility:** search integrations can be configured independently from the local language model. This supports different environments while requiring users to manage search-provider credentials and tolerate provider-specific failures.
- **Approval before Buffer actions:** generation and approval do not publish content. Users explicitly save or queue posts through Buffer, adding a review step and reducing accidental publishing.
- **Buffer-connected platforms:** destination options follow the user's connected Buffer channels instead of a fixed global list. This keeps choices actionable but requires Buffer setup before platform repurposing.
- **Reddit remains paused:** Reddit was part of the source plan, but access restrictions made it unsuitable to ship as an active integration. Current research does not query Reddit.
- **Optional background worker:** inline mode is easier to run locally; a dedicated ARQ worker is more suitable for longer and concurrent research jobs.

## Current limitations

- Search results depend on the providers and credentials configured for the deployment.
- Platform availability and scheduling behavior depend on the connected Buffer account and Buffer API support.
- Reddit search is not implemented or enabled while access restrictions remain unresolved.
- The short product video will be linked after it is recorded.

## Product workflow in detail

### Workspaces, brands, and context

An account starts with a workspace. Workspace membership scopes the user’s brands, research runs, ideas, connected Buffer channels, and repurpose sessions. A brand profile captures the business and product, audience needs and questions, content pillars, voice, goals, topics to pursue or avoid, preferred platforms, and research time window. This context guides query planning and relevance checks throughout the pipeline.

### Research pipeline and evidence

A research run plans a small set of queries from the brand’s topics, industry, audience, and pillars. It can collect results from configured web search providers, Hacker News, RSS feeds, and YouTube when enabled. Results are normalized, deduplicated, checked against the brand’s time window, and scored for relevance. The staged pipeline stores progress and intermediate records in PostgreSQL so the UI can show status and the system can recover work after a restart. Providers are optional: an unavailable provider is recorded as a limitation, and the product can return fewer results or no qualified opportunity rather than fabricate evidence.

Opportunities summarize angles that passed the research checks. Ideas retain their source references, so a reviewer can inspect where a claim came from before using it. Generated wording still needs editorial judgment: sources provide evidence and context, not a guarantee that every drafted interpretation is correct or suitable for a brand.

### Human review and approval gates

Human review is part of the publishing workflow. A user can inspect sources, edit an idea, send it back for review, approve it, or archive it. The decision is stored with the user and timestamp/note where supported. Approval marks an idea as eligible for the Buffer action; it does not publish or queue the post by itself.

Repurposing has a separate approval gate for each generated platform variant. Users can edit versions, approve one at a time or approve all, then explicitly choose to save as a Buffer draft or queue the approved version. The API rejects Buffer submission for unapproved variants. Users must also confirm queueing, and can select the destination channel and scheduling details. The product therefore keeps research, drafting, approval, and Buffer submission as distinct steps. Buffer handles any later publishing according to the connected account’s settings.

### Redis and worker behavior

Redis is used as the ARQ queue for longer background research, with a separate worker process running `arq app.worker.WorkerSettings`. PostgreSQL remains the durable store for runs, stages, sources, opportunities, and job records; Redis is transport for queued work rather than the source of truth.

If `RESEARCH_INLINE=true`, new runs execute as FastAPI background tasks in the API process and do not require Redis. Otherwise, the API checks Redis for a live ARQ worker before enqueuing. If Redis cannot be reached, enqueueing fails, or no active worker is detected, the run falls back to inline execution and the event is logged. Inline execution keeps research available during a Redis outage, but uses API instance resources and is less suited to long or concurrent workloads. For production workloads, restore Redis and the worker to regain queue isolation and throughput.

When the API starts, it also checks PostgreSQL for queued, running, interrupted, and connection-related failed research runs. Eligible runs are reset to queued and resumed inline in background threads, which covers work interrupted by a restart or a transient database connection failure. Ordinary failed runs are not blindly retried. Check API logs for `research_enqueue_failed`, `no_active_arq_worker_falling_back_inline`, and recovery messages when diagnosing queue availability. The health endpoint reports API process health; it does not certify that Redis or an ARQ worker is reachable.

### Repurposing and Buffer

The repurpose workflow accepts an approved Content Radar idea, a post fetched from Buffer, or manually pasted text. It analyzes the source separately from generating new platform-specific drafts. Destination platforms come from the workspace’s connected Buffer channels. Users can edit generated text, see platform length constraints, and approve variants individually. Submission status and Buffer response identifiers are stored, and already-submitted variants are treated idempotently to avoid creating duplicate Buffer posts on a repeat request.

Buffer credentials are kept server-side and encrypted at rest when `TOKEN_ENCRYPTION_KEY` is configured. The integration supports connecting/syncing channels, loading Buffer posts for repurposing, saving approved versions as drafts, and adding approved versions to the queue. Provider and credential errors are surfaced as actionable failures; a Buffer connection is required for these actions, but not for brand setup or research.

### Data, security, and operational boundaries

PostgreSQL stores account/workspace data and the product’s durable workflow state. API routes scope records to the authenticated user’s workspace. The frontend calls the backend with an access token; secrets for the database, search providers, model downloads, and Buffer belong in environment configuration and must not be committed. Use separate credentials for development and deployment, and rotate credentials if they are exposed.

The API health route is `/api/v1/health`. Deployment uses the root Dockerfile for the backend and a separate Next.js frontend deployment. Alembic migrations are run by the container startup flow; for local work, run `alembic upgrade head` from `backend` after configuring `DATABASE_URL`. For background processing, deploy an ARQ worker against the same backend image and Redis instance. Keep API and worker environment settings aligned so they use the same database, Redis, and provider configuration.

### Configuration guide

- `DATABASE_URL`: PostgreSQL connection string used by SQLAlchemy and Alembic.
- `SECRET_KEY`: signs authentication tokens; use a long random value unique to each environment.
- `TOKEN_ENCRYPTION_KEY`: Fernet key used to encrypt stored integration tokens.
- `REDIS_URL`: ARQ queue connection. Redis is optional when using inline research.
- `RESEARCH_INLINE`: runs new research in the API background task path when true.
- `CORS_ORIGINS` and `PUBLIC_APP_URL`: deployed frontend origins and links used by the backend.
- `HF_TOKEN` (used as the Groq API key) and optional search-provider keys: enable Groq model analysis and source collection; configure only the integrations you intend to use.
- `BUFFER_CLIENT_ID`, `BUFFER_CLIENT_SECRET`, and `BUFFER_REDIRECT_URI`: enable OAuth connection; users can alternatively provide a personal Buffer API key in the app.

Configuration names in `.env.example` are the canonical starting point. Provider availability, quotas, result coverage, Buffer account permissions, and supported scheduling modes can vary by account and provider, so verify those settings in the target deployment.
